"""Real end-to-end run against a live LLM (OpenRouter) — exercises the full
approval loop: plan -> approve -> execute -> file write approvals -> done.

Run:  .venv\\Scripts\\python tests\\test_real.py "your goal here"

With no argument it uses the built-in portfolio goal. Auto-approves every
approval so the full plan -> write -> QA loop runs unattended.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

API = "http://127.0.0.1:8000"
GOAL = (
    sys.argv[1] if len(sys.argv) > 1 else
    (
        "Create a single-page personal portfolio site for a photographer named Ana: "
        "hero section with her name and tagline, a 3-column gallery grid with "
        "placeholder images, and a contact section with an email link. "
        "Plain HTML/CSS only, dark theme."
    )
)

POLL = 2.0
MAX_WAIT = 2400.0  # local Ollama on CPU is slow: big file writes take minutes


def get(client: httpx.Client, path: str):
    r = client.get(f"{API}{path}")
    r.raise_for_status()
    return r.json()


def post(client: httpx.Client, path: str, body: dict):
    r = client.post(f"{API}{path}", json=body)
    r.raise_for_status()
    return r.json()


def main() -> None:
    with httpx.Client(timeout=30) as client:
        providers = get(client, "/api/providers")
        configured = [p["provider"] for p in providers if p["configured"]]
        print(f"providers configured: {configured}")
        assert "OpenRouter" in configured, "OPENROUTER_API_KEY not loaded"

        project = post(
            client, "/api/projects",
            {"name": "e2e-portfolio", "workspace_mode": "managed", "backend": "local"},
        )
        pid = project["id"]
        ws = Path(project["workspace_path"])
        print(f"project: {pid}  workspace: {ws}")

        run = post(client, f"/api/projects/{pid}/runs", {"goal": GOAL})
        run_id = run["id"]
        print(f"run: {run_id}")

        # ---- drive the approval loop until completion ----
        decided: set[str] = set()
        approvals_used = 0
        deadline = time.time() + MAX_WAIT
        status = "running"
        while time.time() < deadline:
            d = get(client, f"/api/runs/{run_id}")
            status = d["run"]["status"]

            for a in d.get("approvals", []):
                if a["status"] == "pending" and a["id"] not in decided:
                    decided.add(a["id"])
                    print(f"  approval [{a['type']}] {a.get('summary', '')[:90]}")
                    r = client.post(
                        f"{API}/api/approvals/{a['id']}/decide",
                        json={"action": "approve"},
                    )
                    r.raise_for_status()
                    approvals_used += 1
                    print(f"    -> approved ({approvals_used})")

            if status == "completed":
                break
            if status in {"error", "cancelled"}:
                raise SystemExit(f"run {status}: {d['run'].get('error')}")
            time.sleep(POLL)
        else:
            raise SystemExit(f"timeout before completion (status={status})")

        d = get(client, f"/api/runs/{run_id}")
        print(f"\nrun status: {d['run']['status']}  error: {d['run'].get('error')}")
        print(f"messages: {len(d['messages'])}  approvals decided: {approvals_used}")

        files = sorted(
            str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file()
        )
        print(f"files written: {files}")

        assert d["run"]["status"] == "completed", d["run"]
        assert approvals_used >= 1, "no approvals were exercised"
        assert any(f.endswith((".html", ".css")) for f in files), "no html/css written"
        # Guard against a model writing empty/stub files and still passing. A
        # 208-byte HTML skeleton + 30-byte CSS used to slip through the old guard.
        written = [ws / f.replace("\\", "/") for f in files]
        html = [p for p in written if p.suffix == ".html" and p.exists()]
        css = [p for p in written if p.suffix == ".css" and p.exists()]
        assert html and css, "missing an html or css file"
        html_file = max(html, key=lambda p: p.stat().st_size)
        css_file = max(css, key=lambda p: p.stat().st_size)
        assert html_file.stat().st_size >= 600, "html is a stub (empty sections)"
        assert css_file.stat().st_size >= 300, "css is a stub (no real styles)"
        html_text = html_file.read_text(encoding="utf-8", errors="ignore").lower()
        css_text = css_file.read_text(encoding="utf-8", errors="ignore").lower()
        assert "hero" in html_text and "gallery" in html_text and "about" in html_text, \
            "html missing required sections/content"
        if "animation" in GOAL.lower():
            assert "@keyframes" in css_text, "css missing the requested keyframe animations"
        notes = get(client, "/api/notifications")
        run_notes = [n for n in notes if (n.get("meta") or {}).get("run_id") == run_id]
        assert not any("QA gate: stopped after" in n.get("body", "") for n in run_notes), \
            "QA issues unresolved at finish (warning notification present)"

    print("\nREAL E2E TEST PASSED")


if __name__ == "__main__":
    main()
