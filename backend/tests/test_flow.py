"""End-to-end test with a mocked LLM: verifies plan approval interrupt,
resume, supervisor routing, file-write approval, the QA finish gate
(QA must review written files before the run may complete), and the QA round
cap (a stuck QA loop finishes with a warning instead of running forever).

Run: .venv/Scripts/python -m pytest tests/ -v   (or python tests/test_flow.py)
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app import graph as g  # noqa: E402
from app.db import db  # noqa: E402

# Scripted LLM routed by role (system prompt), not by call order: the review
# gate can insert/remove QA rounds without breaking the script.
PLAN_JSON = (
    '{"plan": "1. Create index.html", '
    '"tasks": [{"title": "Create index.html", "assignee": "dev"}, '
    '{"title": "Review index.html", "assignee": "qa"}]}'
)
# supervisor picks dev, dev again, then tries to FINISH twice:
# 1st FINISH is blocked by the QA gate (file unreviewed) -> forced QA pass
# 2nd FINISH succeeds (review_state clean).
SUP_SCRIPT = ["dev", "dev", "FINISH", "FINISH"]
DEV_SCRIPT = [
    '{"message": "Creating the page", "actions": [{"type": "write_file", "path": "index.html", "content": "<h1>Hi</h1>"}]}',
    '{"message": "Done, file written", "actions": []}',
]
QA_SCRIPT = [
    # turn 1: gather evidence (no verdict yet — the finish gate must stay closed)
    '{"message": "Reading index.html for review", "actions": [{"type": "read_file", "path": "index.html"}]}',
    # turn 2: file contents are in the transcript now — real verdict
    '{"message": "Reviewed index.html by reading it — no defects.", '
    '"actions": [], "verdict": "pass", "issues": []}',
]
calls = {"n": 0, "sup": 0, "dev": 0, "qa": 0}
mode = {"value": "happy"}

# Second scenario: QA always reports the same (possibly spurious) issue.
# The gate must force fix/review rounds, then STOP at the cap with a warning
# instead of looping forever on a weak model.
SUP_LOOP = ["dev"] + ["FINISH"] * 12
DEV_LOOP = [
    '{"message": "Creating the page", "actions": [{"type": "write_file", "path": "index.html", "content": "<h1>Hi</h1>"}]}',
    '{"message": "No further change needed", "actions": []}',
]
QA_ISSUE = (
    '{"message": "Found issue: email link incomplete", "actions": [], '
    '"verdict": "issues", "issues": ["index.html: fake stuck issue"]}'
)


async def fake_complete(model, messages, **kwargs):
    calls["n"] += 1
    system = next((m.get("content", "") for m in messages if m.get("role") == "system"), "")
    if "implementation plan" in system:
        return PLAN_JSON
    if "supervisor routing" in system:
        script = SUP_LOOP if mode["value"] == "loopy" else SUP_SCRIPT
        nxt = script[min(calls["sup"], len(script) - 1)]
        calls["sup"] += 1
        return f'{{"next": "{nxt}", "reason": "scripted"}}'
    if "QA Engineer" in system:
        if mode["value"] == "loopy":
            return QA_ISSUE
        out = QA_SCRIPT[min(calls["qa"], len(QA_SCRIPT) - 1)]
        calls["qa"] += 1
        return out
    if "the Developer" in system:
        script = DEV_LOOP if mode["value"] == "loopy" else DEV_SCRIPT
        out = script[min(calls["dev"], len(script) - 1)]
        calls["dev"] += 1
        return out
    raise AssertionError(f"unexpected LLM caller: {system[:120]!r}")


async def decide_when_pending(run_id: str, max_wait: float = 30.0) -> None:
    """Poll approvals and approve everything as the user would, until the run ends."""
    import time
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        r = await db.get_run(run_id)
        if r["status"] in ("completed", "error"):
            return
        approvals = await db.list_approvals(run_id, status="pending")
        if approvals:
            for a in approvals:
                action = {"action": "approve"}
                if a["type"] == "question":
                    action = {"action": "answer", "answer": "yes"}
                await db.decide_approval(a["id"], "approved", action)
            await g.maybe_resume(run_id)
        await asyncio.sleep(0.1)


async def main() -> None:
    import app.llm as llm_mod
    llm_mod.complete = fake_complete
    g.complete = fake_complete  # graph imported the name directly

    # fresh db file for the test
    db_path = Path(__file__).parent / "_test.db"
    if db_path.exists():
        db_path.unlink()
    import app.config as cfg
    cfg.settings.db_path = str(db_path)

    await db.connect()
    await g.init_graph()

    try:
        project = await db.create_project("test", "", "managed")
        ws = Path(cfg.settings.workspace_root) / project["id"]
        ws.mkdir(parents=True, exist_ok=True)
        await db.set_project_workspace(project["id"], str(ws))
        run = await db.create_run(project["id"], "make a hello page")

        decider = asyncio.create_task(decide_when_pending(run["id"]))
        await g.spawn_run(run["id"], "make a hello page")

        # let it run; decider approves each pause
        for _ in range(100):
            await asyncio.sleep(0.2)
            r = await db.get_run(run["id"])
            if r["status"] in ("completed", "error"):
                break
        await decider

        r = await db.get_run(run["id"])
        msgs = await db.list_messages(run["id"])
        approvals = await db.list_approvals(run["id"])

        print(f"\nstatus: {r['status']}  error: {r['error']}")
        print(f"messages: {len(msgs)}  approvals: {len(approvals)}  llm calls: {calls['n']}")
        for m in msgs:
            print(f"  [{m['agent']}] {m['kind']}: {m['content'][:80]}".encode("utf-8", "replace").decode("utf-8"))
        for a in approvals:
            print(f"  approval {a['type']}: {a['status']} — {a['summary']}")

        written = ws / "index.html"
        print(f"file written: {written.exists()}")

        assert r["status"] == "completed", f"run should complete, got {r['status']}"
        assert written.exists() and written.read_text() == "<h1>Hi</h1>"
        plan_ap = [a for a in approvals if a["type"] == "plan"]
        file_ap = [a for a in approvals if a["type"] == "file_write"]
        assert plan_ap and plan_ap[0]["status"] == "approved"
        assert file_ap and file_ap[0]["status"] == "approved"

        # QA gate: the run must not complete before QA reviewed the written file.
        qa_msgs = [m for m in msgs if m["agent"] == "qa"]
        assert qa_msgs, "QA must review before the run can complete"
        write_idx = next(
            i for i, m in enumerate(msgs)
            if m["kind"] == "tool_result" and "write_file OK" in m["content"]
        )
        qa_idx = next(i for i, m in enumerate(msgs) if m["agent"] == "qa")
        assert qa_idx > write_idx, "QA review must happen after the write"
        gate_msgs = [m for m in msgs if "QA gate" in m["content"]]
        assert gate_msgs, "the QA gate must have blocked the first FINISH"

        # ---- scenario 2: QA never passes — the round cap must stop the loop ----
        mode["value"] = "loopy"
        for k in calls:
            calls[k] = 0
        project2 = await db.create_project("loop-test", "", "managed")
        ws2 = Path(cfg.settings.workspace_root) / project2["id"]
        ws2.mkdir(parents=True, exist_ok=True)
        await db.set_project_workspace(project2["id"], str(ws2))
        run2 = await db.create_run(project2["id"], "loop test")
        decider2 = asyncio.create_task(decide_when_pending(run2["id"]))
        await g.spawn_run(run2["id"], "loop test")
        for _ in range(150):
            await asyncio.sleep(0.2)
            r2 = await db.get_run(run2["id"])
            if r2["status"] in ("completed", "error"):
                break
        await decider2

        r2 = await db.get_run(run2["id"])
        msgs2 = await db.list_messages(run2["id"])
        notes2 = await db.list_notifications()
        qa_rounds = len([m for m in msgs2 if m["agent"] == "qa"])
        writes2 = len([
            m for m in msgs2
            if m["kind"] == "tool_result" and "write_file OK" in m["content"]
        ])
        gate_msgs2 = [m for m in msgs2 if "🔒 QA gate" in m["content"]]
        print(f"\nloopy: status={r2['status']} qa_rounds={qa_rounds} "
              f"gate_forces={len(gate_msgs2)} writes={writes2}")
        assert r2["status"] == "completed", f"loopy run should finish, got {r2['status']}"
        assert qa_rounds <= g.MAX_QA_ROUNDS, "QA rounds must be bounded"
        assert len(gate_msgs2) <= g.MAX_QA_ROUNDS, "fix/review loop must be bounded"
        assert writes2 == 1, f"loop should not rewrite forever, wrote {writes2} times"
        assert any(n["title"] == "Finished with unresolved QA issues" for n in notes2), \
            "the cap must surface a warning notification"
        assert any("stopped after" in m["content"] for m in msgs2), \
            "the feed must show the review loop was capped"
        print("\nALL ASSERTIONS PASSED")
    finally:
        await g.close_graph()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
