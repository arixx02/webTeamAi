"""Unit test: `opencode/<id>` models are routed through the Zen OpenAI-compatible
endpoint with the app's key (LiteLLM's opencode_go provider needs a session header).

Run: .venv\\Scripts\\python tests\\test_models.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, llm, opencode_local  # noqa: E402

captured: dict = {}
local_calls: dict = {}


async def fake_completion(**kwargs):
    captured.update(kwargs)
    msg = SimpleNamespace(content="PONG")
    choice = SimpleNamespace(message=msg)
    return SimpleNamespace(choices=[choice])


async def fake_chain(model: str) -> list[str]:
    return [model]


async def fake_mode() -> str:
    return "auto"


async def fake_notify(*args, **kwargs) -> None:
    pass


async def fake_local(prompt: str, model_id: str, timeout=None) -> str:
    local_calls.update({"prompt": prompt, "model_id": model_id})
    return "LOCAL-PONG"


async def main() -> None:
    # 1) Zen route
    config.settings.opencode_api_key = "oc_sk_TEST"
    with (
        patch.object(llm, "acompletion", fake_completion),
        patch.object(llm, "get_model_chain", fake_chain),
        patch.object(llm, "get_fallback_mode", fake_mode),
        patch.object(llm, "_notify", fake_notify),
    ):
        out = await llm.complete(
            "opencode/deepseek-test", [{"role": "user", "content": "hi"}]
        )

    assert out == "PONG"
    assert captured["model"] == "openai/deepseek-test", captured
    assert captured["api_base"] == "https://opencode.ai/zen/v1", captured
    assert captured["api_key"] == "oc_sk_TEST", captured

    # 2) local CLI route — through the LiteLLM custom provider
    with (
        patch.object(llm, "get_model_chain", fake_chain),
        patch.object(llm, "get_fallback_mode", fake_mode),
        patch.object(llm, "_notify", fake_notify),
        patch.object(opencode_local, "generate", fake_local),
    ):
        out2 = await llm.complete(
            "opencode-cli/free-test",
            [{"role": "system", "content": "Be brief"}, {"role": "user", "content": "hi"}],
        )

    assert out2 == "LOCAL-PONG", out2
    assert local_calls["model_id"] == "free-test", local_calls
    assert "[system] Be brief" in local_calls["prompt"], local_calls
    assert "[user] hi" in local_calls["prompt"], local_calls

    # 3) per-role chain/mode overrides reach the gateway (no DB settings needed)
    flaky = {"n": 0}

    async def flaky_completion(**kwargs):
        flaky["n"] += 1
        if flaky["n"] == 1:
            raise RuntimeError("boom")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="SECOND"))]
        )

    with (
        patch.object(llm, "acompletion", flaky_completion),
        patch.object(llm, "_notify", fake_notify),
    ):
        out3 = await llm.complete(
            "m1", [{"role": "user", "content": "hi"}],
            chain_override=["m1", "m2"], mode_override="auto",
        )
    assert out3 == "SECOND" and flaky["n"] == 2, (out3, flaky)

    flaky["n"] = 0
    with (
        patch.object(llm, "acompletion", flaky_completion),
        patch.object(llm, "_notify", fake_notify),
    ):
        try:
            await llm.complete(
                "m1", [{"role": "user", "content": "hi"}],
                chain_override=["m1", "m2"], mode_override="ask",
            )
            raise AssertionError("ask mode should pause for a fallback decision")
        except llm.FallbackNeeded as fn:
            assert fn.candidates == ["m2"], fn.candidates

    print("MODELS ROUTING TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())
