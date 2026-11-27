"""Configure the best *actually working* free model setup.

Probed live (see docs/DEVELOPMENT.md): OpenRouter's free tier is back, so the
strong 550B Nemotron leads, with other free models and local Ollama behind it.
Ollama stays as the last-resort fallback: always available, unlimited, slower.

Run: .venv\\Scripts\\python tests\\configure_free.py   (backend must be running)
"""
from __future__ import annotations

import httpx

API = "http://127.0.0.1:8000"

# Best free cloud model that answered (550B)
ULTRA = "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free"
# Free alternates (probe-verified), then local Ollama as the reliable floor
FALLBACKS = [
    "openrouter/nvidia/nemotron-3.5-super-vl:free",
    "openrouter/baidu/ernie-5.5-flash-preview:free",
    "ollama/qwen2.5-coder:7b",
    "ollama/qwen2.5-coder:1.5b",
]
ROLES = ("tech_lead", "dev", "qa", "tester", "designer")

SETTINGS = {
    "default_model": ULTRA,
    "supervisor_model": ULTRA,
    "fallback_mode": "auto",
    "fallback_chain": FALLBACKS,
    "agent_models": {r: ULTRA for r in ROLES},
    "agent_fallback_chains": {},   # blank = use the global chain
    "agent_fallback_modes": {},
}

with httpx.Client(timeout=30) as c:
    for key, value in SETTINGS.items():
        r = c.put(f"{API}/api/settings", json={"key": key, "value": value})
        r.raise_for_status()
        print(f"set {key}: OK")
    s = c.get(f"{API}/api/settings").json()
    print("default:", s.get("default_model"))
    print("chain:  ", s.get("fallback_chain"))
