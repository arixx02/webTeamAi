"""Configure the best *actually working* free model setup.

Free-tier limits rotate (OpenRouter daily, OpenCode periodically), so this
script probes each candidate with a tiny live call first and then applies the
strongest chain that answers right now. Local Ollama is the always-on floor:
unlimited, slower, weaker — but it keeps runs alive when quotas are gone.

Run: .venv\\Scripts\\python tests\\configure_free.py   (backend must be running)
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

import httpx  # noqa: E402
import litellm  # noqa: E402

litellm.suppress_debug_info = True

API = "http://127.0.0.1:8000"

# Strongest first — each is probed live before being applied.
CLOUD = [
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
# Always-on local floor (unlimited, slower)
LOCAL = [
    "ollama/qwen2.5-coder:7b",
    "ollama/qwen2.5-coder:1.5b",
]
ROLES = ("tech_lead", "dev", "qa", "tester", "designer")
PROMPT = [{"role": "user", "content": "Reply with exactly: PONG"}]


async def works(model: str) -> bool:
    try:
        r = await litellm.acompletion(
            model=model, messages=PROMPT, max_tokens=256, temperature=0, timeout=180,
        )
        return bool((r.choices[0].message.content or "").strip())
    except Exception as e:
        print(f"   FAIL {model} -> {str(e)[:100]}")
        return False


async def main() -> None:
    primary: str | None = None
    chain: list[str] = []
    for m in CLOUD + LOCAL:
        print(f"probe {m} ...", end=" ", flush=True)
        if await works(m):
            print("OK")
            if primary is None:
                primary = m
            else:
                chain.append(m)
        else:
            print("no")
    if primary is None:
        print("ERROR: no model answered — is Ollama running? (ollama serve)")
        raise SystemExit(1)
    if not chain:
        print("WARNING: only one model works — no fallback available")

    settings = {
        "default_model": primary,
        "supervisor_model": primary,
        "fallback_mode": "auto",
        "fallback_chain": chain,
        "agent_models": {r: primary for r in ROLES},
        "agent_fallback_chains": {},   # blank = use the global chain
        "agent_fallback_modes": {},
    }
    with httpx.Client(timeout=30) as c:
        for key, value in settings.items():
            r = c.put(f"{API}/api/settings", json={"key": key, "value": value})
            r.raise_for_status()
            print(f"set {key}: OK")
        s = c.get(f"{API}/api/settings").json()
    print("\napplied:")
    print("  primary:", s.get("default_model"))
    print("  chain:  ", s.get("fallback_chain"))


asyncio.run(main())
