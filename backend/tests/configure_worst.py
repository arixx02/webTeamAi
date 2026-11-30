"""Apply the WORST free-model setup (for a quality comparison run).

Primary: qwen2.5-coder:1.5b (smallest local model)
Chain:   lightning (3B active) -> qwen2.5-coder:7b
Run after tests/configure_free.py to restore the best setup.

Run: .venv\\Scripts\\python tests\\configure_worst.py   (backend must be running)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

API = "http://127.0.0.1:8000"
ROLES = ("tech_lead", "dev", "qa", "tester", "designer")

PRIMARY = "ollama/qwen2.5-coder:1.5b"
CHAIN = [
    "openrouter/nvidia/nemotron-3.5-lightning:free",
    "ollama/qwen2.5-coder:7b",
]

settings = {
    "default_model": PRIMARY,
    "supervisor_model": PRIMARY,
    "fallback_mode": "auto",
    "fallback_chain": CHAIN,
    "agent_models": {r: PRIMARY for r in ROLES},
    "agent_fallback_chains": {},
    "agent_fallback_modes": {},
}

with httpx.Client(timeout=30) as c:
    for key, value in settings.items():
        r = c.put(f"{API}/api/settings", json={"key": key, "value": value})
        r.raise_for_status()
        print(f"set {key}: OK")
    s = c.get(f"{API}/api/settings").json()

print("\napplied (WORST):")
print("  primary:", s.get("default_model"))
print("  chain:  ", s.get("fallback_chain"))
