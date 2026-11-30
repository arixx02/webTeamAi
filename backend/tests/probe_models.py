"""Probe which free models actually answer right now.

Free-tier limits rotate (OpenRouter resets daily/hourly, OpenCode periodically),
so re-run this before trusting a chain: `configure_free.py` then applies the
best probe-verified setup. OpenRouter + Ollama are probed raw; OpenCode aliases
go through the app's own gateway (needs `app.db` connected).

Run: .venv\\Scripts\\python tests\\probe_models.py
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

env = Path(__file__).resolve().parent.parent / ".env"
for line in env.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k, v)

import litellm  # noqa: E402

litellm.suppress_debug_info = True

OPENROUTER = [
    "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
    "openrouter/baidu/ernie-5.5-flash-preview:free",
    "openrouter/particle-ai/particle-1:free",
    "openrouter/google/gemma-4-31b-it:free",
    "openrouter/google/gemma-4-26b-a4b-it:free",
    "openrouter/nvidia/nemotron-3.5-super-vl:free",
    "openrouter/cohere/north-mini-code:free",
    "openrouter/recursive/flint-v1.0:free",
    "openrouter/qwen/qwen3-coder:free",
    "openrouter/xingchen-agi/xing4.0-29b-a4b:free",
    "openrouter/dots-studio/dots-3-note-preview:free",
    "openrouter/nvidia/nemotron-3.5-lightning:free",
    "openrouter/liquid/lfm-3-1.7b:free",
    "openrouter/free",  # auto-router across every free model
]
LOCAL = ["ollama/qwen2.5-coder:7b", "ollama/qwen2.5-coder:1.5b"]
GATEWAY = ["opencode/big-pickle", "opencode-cli/big-pickle"]
PROMPT = [{"role": "user", "content": "Reply with exactly: PONG"}]


async def raw(model: str) -> None:
    try:
        r = await litellm.acompletion(model=model, messages=PROMPT, max_tokens=40, timeout=90)
        out = (r.choices[0].message.content or "").strip()
        print("OK  ", model, "->", repr(out[:60]) if out else "(empty — needs more tokens)")
    except Exception as e:
        print("FAIL", model, "->", str(e)[:140])


async def via_gateway(model: str) -> None:
    from app.db import db
    from app.llm import complete

    await db.connect()
    try:
        out = await complete(model, PROMPT, max_tokens=40, chain_override=[model])
        print("OK  ", model, "->", repr(out.strip()[:60]))
    except Exception as e:
        print("FAIL", model, "->", str(e)[:140])
    finally:
        await db.close()


async def main() -> None:
    for m in OPENROUTER + LOCAL:
        await raw(m)
    for m in GATEWAY:
        await via_gateway(m)


asyncio.run(main())
