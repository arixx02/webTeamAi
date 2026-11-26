"""Configure the best *actually working* free model setup.

Ollama runs locally, is free/unlimited and is the only source that answered
reliably in testing (OpenRouter free and OpenCode Zen were rate-limited).
7b is used once for planning; the fast 1.5b handles routine work.

Run: .venv\\Scripts\\python tests\\configure_free.py   (backend must be running)
"""
from __future__ import annotations

import httpx

API = "http://127.0.0.1:8000"
SMART = "ollama/qwen2.5-coder:7b"     # better reasoning, slower (planning)
FAST = "ollama/qwen2.5-coder:1.5b"    # quick, good enough for files/reviews
OTHERS = ["openrouter/google/gemma-4-31b-it:free", "opencode-cli/big-pickle"]

SETTINGS = {
    "default_model": FAST,
    "supervisor_model": FAST,
    "fallback_mode": "auto",
    "fallback_chain": [SMART, *OTHERS],
    "agent_models": {r: FAST for r in ("tech_lead", "dev", "qa", "tester", "designer")},
    "agent_fallback_chains": {
        "supervisor": [SMART],
        "tech_lead": [SMART],
        "dev": [SMART],
        "qa": [SMART],
        "tester": [SMART],
        "designer": [SMART],
    },
}

with httpx.Client(timeout=30) as c:
    for key, value in SETTINGS.items():
        r = c.put(f"{API}/api/settings", json={"key": key, "value": value})
        r.raise_for_status()
        print(f"set {key}: OK")
    s = c.get(f"{API}/api/settings").json()
    print("models per role:", s.get("agent_models"))
    print("global chain:", s.get("fallback_chain"))
