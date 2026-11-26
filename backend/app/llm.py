"""LLM gateway: provider-agnostic via LiteLLM with fallback chains.

Fallback modes (stored in settings key 'fallback_mode'):
  auto - silently walk the chain, notify after switching
  ask  - pause via LangGraph interrupt, let the user pick a model
  fail - stop on first error and notify

Every error produces a notification — never fail silently.
"""

from __future__ import annotations

import os

import litellm
from litellm import CustomLLM, acompletion
from litellm.types.utils import Choices, Message

from . import opencode_local
from .config import settings
from .db import db
from .events import bus

# Suppress litellm's own noisy logging; we surface errors ourselves.
litellm.suppress_debug_info = True


class OpenCodeLocalProvider(CustomLLM):
    """LiteLLM provider backed by OpenCode's own CLI service.

    Gives the team access to the models the CLI can use (including free ones),
    without bypassing the LiteLLM gateway.
    """

    async def acompletion(self, *args, **kwargs):
        model = str(kwargs.get("model") or "")
        model_id = model.split("/", 1)[1] if "/" in model else model
        messages = kwargs.get("messages") or []
        prompt = "\n\n".join(
            f"[{m.get('role', 'user')}] {m.get('content', '')}"
            for m in messages
            if isinstance(m, dict)
        )
        text = await opencode_local.generate(
            prompt, model_id, timeout=kwargs.get("timeout")
        )
        response = kwargs["model_response"]
        response.choices = [
            Choices(
                index=0,
                message=Message(role="assistant", content=text),
                finish_reason="stop",
            )
        ]
        response.model = model
        return response


if not any(p["provider"] == "opencode_cli" for p in litellm.custom_provider_map):
    litellm.custom_provider_map.append(
        {"provider": "opencode_cli", "custom_handler": OpenCodeLocalProvider()}
    )

FALLBACK_MODES = ("auto", "ask", "fail")


class LLMError(Exception):
    """All models in the chain failed (or mode=fail on first error)."""


class FallbackNeeded(Exception):
    """Raised in 'ask' mode so the graph can interrupt for a user decision."""

    def __init__(self, failed_model: str, error: str, candidates: list[str]):
        self.failed_model = failed_model
        self.error = error
        self.candidates = candidates
        super().__init__(f"{failed_model}: {error}")


async def get_fallback_mode() -> str:
    mode = await db.get_setting("fallback_mode", "auto") or "auto"
    return mode if mode in FALLBACK_MODES else "auto"


async def get_model_chain(model: str) -> list[str]:
    """Primary model + configured fallback chain (deduped, primary first)."""
    chain: list[str] = await db.get_setting("fallback_chain", []) or []
    ordered = [model] + [m for m in chain if m != model]
    return ordered


async def _notify(level: str, title: str, body: str, meta: dict | None = None) -> None:
    note = await db.add_notification(level, title, body, meta)
    bus.publish("notification", note)


async def complete(
    model: str,
    messages: list[dict],
    *,
    temperature: float = 0.4,
    max_tokens: int | None = None,
    json_mode: bool = False,
    on_fallback=None,
    chain_override: list[str] | None = None,
    mode_override: str | None = None,
) -> str:
    """Chat completion with the configured fallback chain.

    on_fallback(failed_model, chosen_model) is awaited on each switch (used
    by the graph to post a message into the feed).
    Raises FallbackNeeded in 'ask' mode, LLMError when the chain is exhausted.
    """
    # A per-role chain lists FALLBACKS only — the primary is always tried first.
    # An empty override means "use the global chain" (blank = global in the UI).
    chain = (
        [model] + [m for m in chain_override if m != model]
        if chain_override
        else await get_model_chain(model)
    )
    mode = mode_override if mode_override in FALLBACK_MODES else await get_fallback_mode()
    errors: list[tuple[str, str]] = []

    for i, candidate in enumerate(chain):
        try:
            # OpenCode Zen is OpenAI-compatible, but LiteLLM's `opencode_go`
            # provider now requires a session header we don't have. Route our
            # `opencode/<id>` alias through the generic OpenAI adapter instead.
            call_model = candidate
            extra_kwargs: dict = {}
            if candidate.startswith("opencode-cli/"):
                # Local CLI service via LiteLLM custom provider (CLI entitlements).
                call_model = "opencode_cli/" + candidate.split("/", 1)[1]
            elif candidate.startswith("opencode/"):
                zen_key = settings.opencode_api_key or os.environ.get("OPENCODE_API_KEY")
                if not zen_key:
                    raise LLMError("OPENCODE_API_KEY not configured")
                call_model = "openai/" + candidate.split("/", 1)[1]
                extra_kwargs = {
                    "api_base": "https://opencode.ai/zen/v1",
                    "api_key": zen_key,
                }
            kwargs: dict = dict(
                model=call_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens or settings.llm_max_tokens,
                timeout=settings.llm_timeout,
                **extra_kwargs,
            )
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            resp = await acompletion(**kwargs)
            content = resp.choices[0].message.content or ""
            if i > 0:
                await _notify(
                    "warning",
                    "Fallback used",
                    f"Switched to {candidate} after {errors[-1][0]} failed.",
                    {"from": errors[-1][0], "to": candidate},
                )
                if on_fallback:
                    await on_fallback(errors[-1][0], candidate)
            return content
        except FallbackNeeded:
            raise
        except Exception as e:  # noqa: BLE001 — every provider fails differently
            err = _short_error(e)
            errors.append((candidate, err))
            await _notify(
                "error",
                f"Model {candidate} failed",
                err,
                {"model": candidate, "error": err},
            )
            remaining = chain[i + 1 :]
            if mode == "ask" and remaining:
                raise FallbackNeeded(candidate, err, remaining) from e
            if mode == "fail":
                break
            # auto: keep walking the chain

    detail = "; ".join(f"{m}: {e}" for m, e in errors)
    raise LLMError(f"All models failed — {detail}")


def _short_error(e: Exception) -> str:
    text = str(e)
    return text if len(text) <= 300 else text[:300] + "…"


def validate_model(model: str) -> bool:
    """LiteLLM model strings look like 'provider/model' or a bare name."""
    return bool(model) and " " not in model
