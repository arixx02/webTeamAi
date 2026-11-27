"""Resume/attach to an existing run: auto-approve until it reaches a terminal
state, then run the same assertions as test_real.py against its workspace.

Used when the test_real client dies (e.g. machine thrash) while the run keeps
going on the backend.

Run: .venv\\Scripts\\python tests\\_resume_run.py <run_id> <workspace_path>
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

API = "http://127.0.0.1:8000"
POLL = 3.0
MAX_WAIT = 3600.0  # CPU inference is slow; give it a full hour


def get(client: httpx.Client, path: str):
    last: Exception | None = None
    for _ in range(3):
        try:
            r = client.get(f"{API}{path}")
            r.raise_for_status()
            return r.json()
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            last = e
            time.sleep(2)
    raise last  # type: ignore[misc]


def main() -> None:
    run_id = sys.argv[1]
    ws = Path(sys.argv[2])
    decided: set[str] = set()
    approvals_used = 0
    deadline = time.time() + MAX_WAIT
    status = "running"
    with httpx.Client(timeout=30) as client:
        while time.time() < deadline:
            d = get(client, f"/api/runs/{run_id}")
            status = d["run"]["status"]

            for a in d.get("approvals", []):
                if a["status"] == "pending" and a["id"] not in decided:
                    decided.add(a["id"])
                    print(f"  approval [{a['type']}] {a.get('summary', '')[:90]}")
                    try:
                        r = client.post(
                            f"{API}/api/approvals/{a['id']}/decide",
                            json={"action": "approve"},
                        )
                        r.raise_for_status()
                        approvals_used += 1
                        print(f"    -> approved ({approvals_used})")
                    except httpx.TransportError as e:
                        decided.discard(a["id"])  # retry next poll
                        print(f"    -> transport error ({e.__class__.__name__}), retrying")

            if status == "completed":
                break
            if status in {"error", "cancelled"}:
                raise SystemExit(f"run {status}: {d['run'].get('error')}")
            print(f"  ... status={status} msgs={len(d['messages'])} "
                  f"approvals={approvals_used}")
            time.sleep(POLL)
        else:
            raise SystemExit(f"timeout before completion (status={status})")

        d = get(client, f"/api/runs/{run_id}")
        print(f"\nrun status: {d['run']['status']}  error: {d['run'].get('error')}")
        print(f"messages: {len(d['messages'])}  approvals decided: {approvals_used}")
        notes = get(client, "/api/notifications")
        run_notes = [n for n in notes if (n.get("meta") or {}).get("run_id") == run_id]

    files = sorted(str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file())
    print(f"files written: {files}")

    assert d["run"]["status"] == "completed", d["run"]
    assert approvals_used + sum(1 for a in d["approvals"] if a["status"] == "approved") >= 1, \
        "no approvals were exercised"
    assert any(f.endswith((".html", ".css")) for f in files), "no html/css written"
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
    assert "@keyframes" in css_text, "css missing the requested keyframe animations"
    assert not any("QA gate: stopped after" in n.get("body", "") for n in run_notes), \
        "QA issues unresolved at finish (warning notification present)"

    print("\nREAL E2E TEST PASSED (resumed)")


if __name__ == "__main__":
    main()
