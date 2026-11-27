"""LangGraph team orchestration.

Pattern (important for correct resume behaviour):
  propose node  — calls the LLM, writes messages/approvals to SQLite,
                  completes normally so state commits
  gate node     — calls interrupt() FIRST (no side effects before it), so
                  re-execution after resume is safe and never re-calls the LLM

Every interrupt in the graph is an approval the user can see in the UI.
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import re
import sys
import traceback
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import execution, prompts
from .config import BACKEND_ROOT, settings
from .db import db, new_id
from .events import bus
from .llm import FallbackNeeded, LLMError, complete

CHECKPOINT_PATH = BACKEND_ROOT / "data" / "checkpoints.db"

AGENTS = ["tech_lead", "dev", "qa", "tester", "designer"]
MAX_QA_ROUNDS = 3  # stop fix/review loops; surface unresolved issues as a warning
AGENT_COLORS = {
    "supervisor": "#94a3b8", "user": "#e2e8f0", "system": "#64748b",
    "tech_lead": "#a78bfa", "dev": "#60a5fa", "qa": "#34d399",
    "tester": "#fbbf24", "designer": "#f472b6",
}


class TeamState(TypedDict, total=False):
    run_id: str
    goal: str
    plan: str
    plan_feedback: str
    plan_tasks: list
    next: str
    iteration: int
    proposal: dict            # {agent, approval_ids, batch}
    fallback_pending: dict    # {return_to, failed_model, error, candidates, approval_id}
    fallback_choice: str
    review_state: str         # clean | unreviewed | changes_requested (QA gate)
    qa_rounds: int            # QA reviews this run (loop guard)
    forced_fixes: int         # forced dev fix rounds (loop guard)
    qa_issues: list[str]      # last QA issue list, surfaced when the cap hits
    error: str


# ---------------------------------------------------------------- helpers

def _strip_json(text: str) -> dict | None:
    """Pull the first JSON object out of a model response (handles fences).

    Uses a balanced-brace scan so prose or extra fragments around the object
    (common with small local models) cannot break the parse.
    """
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.MULTILINE)
    start = t.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            ch = t[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(t[start : i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except json.JSONDecodeError:
                        break  # unbalanced junk — try the next '{'
        start = t.find("{", start + 1)
    return None


# Common wording small models give to the supervisor's routing field.
_NEXT_ALIASES = {
    "tech lead": "tech_lead", "techlead": "tech_lead", "lead": "tech_lead",
    "developer": "dev", "programmer": "dev", "engineer": "dev",
    "quality assurance": "qa", "reviewer": "qa",
    "test": "tester", "tests": "tester", "testing": "tester",
    "ui designer": "designer", "ux": "designer", "design": "designer",
    "done": "FINISH", "end": "FINISH", "stop": "FINISH",
    "complete": "FINISH", "completed": "FINISH", "finished": "FINISH",
}


def _extract_field(text: str, field: str) -> str | None:
    """Last-resort field extraction when a small model emits broken JSON."""
    m = re.search(rf"['\"]{field}['\"]\s*:\s*['\"]([^'\"]+)", text or "")
    return m.group(1).strip() if m else None


def _normalize_next(raw: object) -> str:
    """Map a supervisor `next` value onto AGENTS/FINISH, or "" if unusable."""
    v = str(raw or "").strip()
    if not v:
        return ""
    if v.upper() == "FINISH":
        return "FINISH"
    key = re.sub(r"[\s\-]+", "_", v.lower())
    key = re.sub(r"_(propose|gate|node)$", "", key)
    if key in AGENTS:
        return key
    return _NEXT_ALIASES.get(v.lower(), "")


def _supervisor_next(content: str) -> tuple[str, str]:
    """Parse `next`/`reason`, salvaging fields from malformed model output."""
    parsed = _strip_json(content)
    nxt = _normalize_next((parsed or {}).get("next"))
    reason = str((parsed or {}).get("reason", "")).strip()
    if not nxt:
        nxt = _normalize_next(_extract_field(content, "next"))
    if not nxt:
        # fully prose: "next should be dev" — pick the first target name after
        # the word "next" (or anywhere, if the model omitted the field name)
        tail = re.split(r"\bnext\b", content or "", maxsplit=1, flags=re.I)
        scope = tail[-1] if len(tail) > 1 else content
        m = re.search(r"\b(tech[ _-]?lead|designer|developer|tester|qa|dev|finish|done)\b",
                      scope, flags=re.I)
        if m:
            nxt = _normalize_next(m.group(1))
    if not reason:
        reason = _extract_field(content, "reason") or ""
    return nxt, reason


async def _transcript(run_id: str) -> str:
    msgs = await db.list_messages(run_id)
    if not msgs:
        return "(no conversation yet)"
    window = msgs[-settings.feed_message_window :]
    return "\n".join(f"[{m['agent']}] ({m['kind']}): {m['content']}" for m in window)


async def _user_context(state: TeamState) -> str:
    tasks = await db.list_tasks(state["run_id"])
    if tasks:
        task_lines = "\n".join(
            f"- {t['id']}: {t['title']} [{t['status']}] ({t['assignee'] or 'unassigned'})"
            for t in tasks
        )
    else:
        task_lines = "- none yet"
    return (
        f"Goal: {state['goal']}\n\n"
        f"Tasks:\n{task_lines}\n\n"
        f"Team conversation:\n{await _transcript(state['run_id'])}"
    )


async def _agent_model(role: str) -> str:
    models: dict = await db.get_setting("agent_models", {}) or {}
    return models.get(role) or await db.get_setting("default_model", settings.default_model)


async def _agent_fallback(role: str) -> tuple[list[str], str]:
    """Per-role fallback chain + mode; falls back to the global settings."""
    chains: dict = await db.get_setting("agent_fallback_chains", {}) or {}
    modes: dict = await db.get_setting("agent_fallback_modes", {}) or {}
    chain = [str(m) for m in (chains.get(role) or []) if isinstance(m, str)]
    mode = modes.get(role) or await db.get_setting("fallback_mode", "auto")
    if mode not in ("auto", "ask", "fail"):
        mode = "auto"
    return chain, mode


async def _granted_tools(project_id: str) -> list[str]:
    return await db.get_setting(f"grants:{project_id}", [])


async def _allowlist() -> list[dict]:
    return await db.get_setting("allowlist", [])


def _allowlisted(action: dict, rules: list[dict]) -> bool:
    kind = action.get("type")
    target = action.get("path") or action.get("command") or ""
    for r in rules:
        if kind == "write_file" and r.get("type") == "file_write":
            if fnmatch.fnmatch(target, r.get("pattern", "")):
                return True
        if kind == "run_command" and r.get("type") == "command":
            pat = r.get("pattern", "")
            if target.startswith(pat) or fnmatch.fnmatch(target, pat):
                return True
    return False


APPROVAL_TYPE = {
    "write_file": "file_write",
    "delete_file": "file_delete",
    "run_command": "command",
    "ask_user": "question",
    "request_tool": "tool_grant",
    "request_scope": "scope",
}


async def execute_action(run_id: str, action: dict) -> str:
    """Run an approved (or read-only) action. Returns feed text."""
    run = await db.get_run(run_id)
    assert run is not None
    project = await db.get_project(run["project_id"])
    assert project is not None
    ws = Path(project["workspace_path"])
    backend = execution.get_backend(project.get("backend", "local"))
    kind = action.get("type")

    if kind == "read_file":
        r = await backend.read_file(ws, action["path"])
    elif kind == "write_file":
        r = await backend.write_file(ws, action["path"], action.get("content", ""))
    elif kind == "delete_file":
        r = await backend.delete_file(ws, action["path"])
    elif kind == "run_command":
        r = await backend.run_command(ws, action["command"])
    else:
        return f"unknown action type: {kind}"

    if r.ok:
        out = (r.stdout or "").strip()
        return f"{kind} OK: {action.get('path') or action.get('command')}\n{out[:2000]}"
    err = r.error or r.stderr.strip() or f"exit {r.exit_code}"
    return f"{kind} FAILED: {err}\n{(r.stdout or '')[:1000]}"


def _summary(action: dict) -> str:
    kind = action.get("type")
    if kind == "write_file":
        return f"Write file {action['path']}"
    if kind == "delete_file":
        return f"Delete file {action['path']}"
    if kind == "run_command":
        return f"Run command: {action['command']}"
    if kind == "ask_user":
        return action.get("question", "Question for you")
    if kind == "request_tool":
        return f"Grant tool: {action.get('tool')}"
    if kind == "request_scope":
        return f"Scope change: {action.get('what')}"
    return kind or "action"


async def _post(run_id: str, agent: str, content: str,
                kind: str = "message", meta: dict | None = None) -> None:
    row = await db.add_message(run_id, agent, content, kind=kind, meta=meta)
    bus.publish("message", {**row, "color": AGENT_COLORS.get(agent, "#94a3b8")})


# ------------------------------------------------------- shared LLM helper

async def _llm_with_fallback(
    state: TeamState, *, model: str, system: str, user: str, return_to: str,
    role: str, temperature: float | None = None,
) -> tuple[str | None, dict]:
    """Returns (content, extra_state). content is None when we entered the
    fallback-ask path (extra_state.fallback_pending) or hit a hard error."""
    run_id = state["run_id"]
    chain, mode = await _agent_fallback(role)
    extra_kwargs: dict = {}
    if temperature is not None:
        extra_kwargs["temperature"] = temperature

    # A decided fallback from a previous pass — use it directly.
    if state.get("fallback_choice"):
        model = state["fallback_choice"]
        try:
            content = await complete(
                model,
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                chain_override=chain, mode_override=mode, **extra_kwargs,
            )
            return content, {"fallback_choice": None, "fallback_pending": None}
        except LLMError as e:
            await _post(run_id, "system", f"Chosen fallback model failed: {e}", kind="error")
            return None, {"error": str(e), "fallback_choice": None, "fallback_pending": None}

    try:
        content = await complete(
            model,
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            chain_override=chain, mode_override=mode, **extra_kwargs,
        )
        return content, {"fallback_choice": None, "fallback_pending": None}
    except FallbackNeeded as fn:
        approval = await db.create_approval(
            run_id, "fallback",
            f"Model {fn.failed_model} failed — pick a fallback",
            {"failed_model": fn.failed_model, "error": fn.error,
             "candidates": fn.candidates, "return_to": return_to},
            batch=new_id(),
        )
        bus.publish("approval_requested", {"run_id": run_id, "approval": approval})
        return None, {
            "fallback_pending": {
                "return_to": return_to,
                "failed_model": fn.failed_model,
                "approval_id": approval["id"],
            }
        }
    except LLMError as e:
        await _post(run_id, "system", f"LLM failure: {e}", kind="error")
        return None, {"error": str(e)}


# ------------------------------------------------------------- node makers

def make_propose_node(role: str):
    async def propose(state: TeamState) -> TeamState:
        run_id = state["run_id"]
        bus.publish("node", {"run_id": run_id, "node": f"{role}_propose", "agent": role})
        project = await db.get_project((await db.get_run(run_id))["project_id"])  # type: ignore[index]
        system = prompts.agent_system_prompt(
            role, state.get("plan", ""), await _granted_tools(project["id"])  # type: ignore[index]
        )
        rules = await _allowlist()
        wrote_any = False
        parsed: dict = {}
        approval_ids: list[str] = []

        # QA works in evidence turns: it must read the actual files first, then
        # get another turn with the contents in context to give its verdict.
        turns = 0
        while True:
            qa_reads = False  # reads in THIS turn only
            user = await _user_context(state)
            content, extra = await _llm_with_fallback(
                state, model=await _agent_model(role), system=system, user=user,
                return_to=f"{role}_propose", role=role,
            )
            if content is None:
                return extra

            parsed = _strip_json(content) or {}
            message = str(parsed.get("message") or content).strip()
            actions = parsed.get("actions") or []
            if not isinstance(actions, list):
                actions = []

            if message:
                await _post(run_id, role, message)

            auto, needs_approval = [], []
            for a in actions:
                if not isinstance(a, dict):
                    continue
                if a.get("type") in ("read_file", "task_status") or _allowlisted(a, rules):
                    auto.append(a)
                elif a.get("type") in APPROVAL_TYPE:
                    needs_approval.append(a)

            for a in auto:
                if a.get("type") == "task_status":
                    await db.set_task_status(a["task_id"], a.get("status", "in_progress"))
                    await _post(run_id, "system",
                                f"Task {a['task_id']} → {a.get('status')}")
                else:
                    result = await execute_action(run_id, a)
                    await _post(run_id, "system", result, kind="tool_result",
                                meta={"action": a})
                    if a.get("type") in ("write_file", "delete_file"):
                        wrote_any = True
                    if a.get("type") == "read_file" and role == "qa":
                        qa_reads = True

            if needs_approval:
                batch = new_id()
                backend = execution.get_backend(project.get("backend", "local"))
                ws = Path(project["workspace_path"])
                # First write into a user-linked folder must carry a warning banner.
                linked_warning = (
                    project.get("workspace_mode") == "linked"
                    and not await db.get_setting(f"warned:{project['id']}", False)
                )
                for a in needs_approval:
                    payload = dict(a)
                    if a.get("type") in ("write_file", "delete_file") and linked_warning:
                        payload["linked_warning"] = True
                    if a.get("type") == "write_file" and await _file_exists(project, a["path"]):
                        existing = await backend.read_file(ws, a["path"])
                        payload["existing"] = existing.stdout if existing.ok else None
                    ap = await db.create_approval(
                        run_id, APPROVAL_TYPE[a["type"]], _summary(a), payload, batch=batch,
                    )
                    approval_ids.append(ap["id"])
                bus.publish("approval_requested",
                            {"run_id": run_id, "approval_ids": approval_ids, "batch": batch})

            turns += 1
            # QA keeps going while it is still gathering evidence (reads) and
            # has turns left; anything else returns to the supervisor/gate.
            if approval_ids or not (role == "qa" and qa_reads and turns < 3):
                break

        out: TeamState = {
            "proposal": {"agent": role, "approval_ids": approval_ids},
            "fallback_pending": None, "fallback_choice": None,
        }
        if role == "qa":
            out["qa_rounds"] = (state.get("qa_rounds") or 0) + 1
            raw_issues = parsed.get("issues")
            out["qa_issues"] = (
                [str(x) for x in raw_issues[:5]]  # type: ignore[index]
                if isinstance(raw_issues, list) else []
            )
        if role == "qa" and not wrote_any:
            # Machine-readable review verdict drives the finish gate.
            verdict = str(parsed.get("verdict") or "").strip().lower()
            issues = parsed.get("issues")
            has_issues = isinstance(issues, list) and len(issues) > 0
            if has_issues or verdict in ("issues", "fail", "failed", "blocked"):
                out["review_state"] = "changes_requested"
            elif verdict in ("pass", "ok", "approved", "clean"):
                out["review_state"] = "clean"
            else:
                # No verdict yet — the gate sends QA back with the file
                # contents now in the transcript.
                out["review_state"] = "unreviewed"
        if wrote_any:
            out["review_state"] = "unreviewed"
        return out

    return propose


async def _file_exists(project: dict, rel: str) -> bool:
    try:
        target = (Path(project["workspace_path"]) / rel).resolve()
        ws = Path(project["workspace_path"]).resolve()
        return target.exists() and (target == ws or ws in target.parents)
    except Exception:  # noqa: BLE001
        return False


def make_gate_node(role: str):
    async def gate(state: TeamState) -> TeamState:
        run_id = state["run_id"]
        proposal = state.get("proposal") or {}
        ids: list[str] = proposal.get("approval_ids") or []
        if not ids:
            return {}
        bus.publish("node", {"run_id": run_id, "node": f"{role}_gate", "agent": role})

        decisions: dict = interrupt({"gate": "actions", "approval_ids": ids}) or {}
        plan_extra: dict | None = None
        wrote_any = False

        for aid in ids:
            approval = await db.get_approval(aid)
            if approval is None:
                continue
            # Status may already be 'approved' here: the API records the user's
            # decision immediately for instant UI feedback, then resumes the
            # graph. The resume value is the source of truth for what to run.
            d = decisions.get(aid) or {"action": "reject", "reason": "no decision"}
            action = approval["payload"]
            act = d.get("action", "reject")

            if act in ("approve", "approve_always"):
                if action.get("linked_warning"):
                    # User acknowledged writing into their own linked folder.
                    run_row = await db.get_run(run_id)
                    await db.set_setting(f"warned:{run_row['project_id']}", True)  # type: ignore[index]
                if act == "approve_always":
                    rules = await _allowlist()
                    rules.append({
                        "type": "file_write" if action["type"] == "write_file" else "command",
                        "pattern": action.get("path") or action.get("command", ""),
                    })
                    await db.set_setting("allowlist", rules)
                if action["type"] == "request_tool":
                    project = await db.get_project((await db.get_run(run_id))["project_id"])  # type: ignore[index]
                    grants = await _granted_tools(project["id"])  # type: ignore[index]
                    if action.get("tool") and action["tool"] not in grants:
                        grants.append(action["tool"])
                        await db.set_setting(f"grants:{project['id']}", grants)  # type: ignore[index]
                    await _post(run_id, "system", f"User granted tool: {action.get('tool')}")
                elif action["type"] == "request_scope":
                    await _post(run_id, "system",
                                f"User approved scope change: {action.get('what')}\nWhy: {action.get('why', '')}",
                                kind="message")
                    plan_extra = {"plan": (state.get("plan") or "") + f"\n- Scope addition: {action.get('what')}"}
                    await db.decide_approval(aid, "approved", d)
                elif action["type"] == "ask_user":
                    await _post(run_id, "user", str(d.get("answer", "")), kind="message")
                else:
                    result = await execute_action(run_id, action)
                    await _post(run_id, "system", result, kind="tool_result",
                                meta={"action": action, "approval_id": aid})
                    if action.get("type") in ("write_file", "delete_file"):
                        wrote_any = True
                await db.decide_approval(aid, "approved", d)
            elif act == "answer":
                await db.decide_approval(aid, "approved", d)
                await _post(run_id, "user", str(d.get("answer", "(no answer)")))
            else:
                reason = d.get("reason") or d.get("feedback") or "rejected"
                await db.decide_approval(aid, "rejected", d)
                await _post(run_id, "user",
                            f"✗ Rejected {_summary(action)} — {reason}")

        bus.publish("approval_resolved", {"run_id": run_id})
        out: TeamState = {"proposal": None}
        if wrote_any:
            out["review_state"] = "unreviewed"
        if plan_extra:
            out["plan"] = plan_extra["plan"]
        return out

    return gate


async def plan_propose(state: TeamState) -> TeamState:
    run_id = state["run_id"]
    bus.publish("node", {"run_id": run_id, "node": "plan_propose", "agent": "tech_lead"})
    system = prompts.PLAN_PROMPT
    user = await _user_context(state)
    if state.get("plan_feedback"):
        user = (f"The user rejected your previous plan. Their feedback: "
                f"{state['plan_feedback']}\n\n{user}")

    content, extra = await _llm_with_fallback(
        state, model=await _agent_model("tech_lead"), system=system, user=user,
        return_to="plan_propose", role="tech_lead",
    )
    if content is None:
        return extra

    parsed = _strip_json(content) or {}
    plan = str(parsed.get("plan") or content).strip()
    tasks = parsed.get("tasks") or []
    if not isinstance(tasks, list):
        tasks = []
    tasks = [t for t in tasks if isinstance(t, dict) and t.get("title")][:20]
    for t in tasks:
        if t.get("assignee") not in AGENTS:
            t["assignee"] = "tech_lead"

    batch = new_id()
    ap = await db.create_approval(
        run_id, "plan", "Review the implementation plan",
        {"plan": plan, "tasks": tasks}, batch=batch,
    )
    bus.publish("approval_requested", {"run_id": run_id, "approval_ids": [ap["id"]], "batch": batch})
    return {"plan": plan, "plan_tasks": tasks, "proposal": {"approval_ids": [ap["id"]]},
            "fallback_pending": None, "fallback_choice": None, "plan_feedback": None}


async def plan_gate(state: TeamState) -> TeamState:
    run_id = state["run_id"]
    bus.publish("node", {"run_id": run_id, "node": "plan_gate", "agent": "tech_lead"})
    ids = (state.get("proposal") or {}).get("approval_ids") or []
    if not ids:
        return {}
    decisions: dict = interrupt({"gate": "plan", "approval_ids": ids}) or {}
    d = decisions.get(ids[0]) or {"action": "reject", "feedback": "no decision"}

    if d.get("action") == "approve":
        await db.decide_approval(ids[0], "approved", d)
        await _post(run_id, "tech_lead", f"📋 Plan approved:\n\n{state.get('plan', '')}",
                    kind="plan", meta={"tasks": state.get("plan_tasks")})
        for t in state.get("plan_tasks") or []:
            await db.create_task(run_id, t["title"], t.get("assignee"))
        bus.publish("approval_resolved", {"run_id": run_id})
        bus.publish("tasks_changed", {"run_id": run_id})
        return {"proposal": None}

    feedback = str(d.get("feedback") or "rejected")
    await db.decide_approval(ids[0], "rejected", d)
    await _post(run_id, "user", f"✗ Plan rejected — {feedback}")
    bus.publish("approval_resolved", {"run_id": run_id})
    return {"proposal": None, "plan_feedback": feedback, "plan": ""}


async def fallback_gate(state: TeamState) -> TeamState:
    run_id = state["run_id"]
    pending = state.get("fallback_pending") or {}
    approval_id = pending.get("approval_id")
    bus.publish("node", {"run_id": run_id, "node": "fallback_gate", "agent": "system"})
    if not approval_id:
        return {"fallback_pending": None}

    decisions: dict = interrupt({"gate": "fallback", "approval_ids": [approval_id]}) or {}
    d = decisions.get(approval_id) or {"action": "abort"}
    approval = await db.get_approval(approval_id)
    if approval and approval["status"] == "pending":
        await db.decide_approval(approval_id, "approved", d)
    bus.publish("approval_resolved", {"run_id": run_id})

    act = d.get("action")
    if act == "use_model":
        await _post(run_id, "user", f"Fallback chosen: {d.get('model')}")
        return {"fallback_choice": d.get("model"), "fallback_pending": None}
    if act == "retry":
        await _post(run_id, "user", f"Retry requested on {pending.get('failed_model')}")
        return {"fallback_choice": pending.get("failed_model"), "fallback_pending": None}
    # abort
    await _post(run_id, "user", "User declined the fallback — run stopped.", kind="error")
    return {"error": "Fallback declined by user", "fallback_pending": None}


async def supervisor(state: TeamState) -> TeamState:
    run_id = state["run_id"]
    bus.publish("node", {"run_id": run_id, "node": "supervisor", "agent": "supervisor"})
    iteration = state.get("iteration", 0)
    if iteration >= settings.max_supervisor_iterations:
        await _post(run_id, "system",
                    "Reached max iterations — supervisor is wrapping up.", kind="error")
        return {"next": "FINISH", "error": "Max supervisor iterations reached"}

    system = prompts.SUPERVISOR_PROMPT
    user = await _user_context(state)
    sup_model = await db.get_setting("supervisor_model", None) or await db.get_setting("default_model", settings.default_model)
    content, extra = await _llm_with_fallback(
        state, model=sup_model, system=system, user=user, return_to="supervisor",
        role="supervisor",
    )
    if content is None:
        return {**extra, "next": "FINISH"}

    nxt, reason = _supervisor_next(content)
    if not nxt:
        # one retry with a nudge — deterministic (temperature 0) and explicit
        # about the allowed destinations (small models guess the vocabulary)
        targets = ", ".join([*AGENTS, "FINISH"])
        content2, extra2 = await _llm_with_fallback(
            {**state, "fallback_choice": None},
            model=sup_model,
            system=system,
            user=user + (
                "\nYour last reply was invalid: "
                f"{content[:300]!r}\n"
                "Reply with JSON only, exactly this shape: "
                '{"next": "<one of: ' + targets + '>", "reason": "..."}'
            ),
            return_to="supervisor",
            role="supervisor",
            temperature=0.0,
        )
        if content2 is None:
            return {**extra2, "next": "FINISH"}
        nxt, reason = _supervisor_next(content2)
        if not nxt:
            await _post(run_id, "system",
                        "Supervisor output malformed twice — finishing run. "
                        f"Raw replies: {content[:160]!r} / {content2[:160]!r}",
                        kind="error")
            return {
                "next": "FINISH", "iteration": iteration + 1,
                "error": "Supervisor output malformed twice",
            }

    if nxt.upper() == "FINISH":
        # QA gate: a run may not finish while its own output is unreviewed or
        # QA issues are open. The supervisor's FINISH is overridden — the team
        # cannot skip review by deciding it is done. A round cap stops weak
        # models from looping forever, and surfaces the unresolved state.
        review = state.get("review_state") or "clean"
        rounds = state.get("qa_rounds") or 0
        forced = state.get("forced_fixes") or 0
        if review == "unreviewed" and rounds < MAX_QA_ROUNDS:
            await _post(run_id, "system",
                        "🔒 QA gate: no QA sign-off yet (files written since the last "
                        "review, or QA has not given a verdict) — sending to QA before "
                        "finishing.")
            return {"next": "qa", "iteration": iteration + 1, "fallback_choice": None}
        if review == "changes_requested" and rounds + forced < MAX_QA_ROUNDS:
            await _post(run_id, "system",
                        "🔒 QA gate: open QA issues must be fixed before finishing — "
                        "sending to dev.")
            return {"next": "dev", "iteration": iteration + 1,
                    "fallback_choice": None, "forced_fixes": forced + 1}
        if review != "clean":
            issues = state.get("qa_issues") or []
            detail = "; ".join(issues[:3]) if issues else "QA never signed off"
            text = (
                f"⚠️ QA gate: stopped after {rounds + forced} review/fix rounds with "
                f"unresolved issues — finishing with warning. {detail}"
            )
            await _post(run_id, "system", text, kind="message")
            note = await db.add_notification(
                "warning", "Finished with unresolved QA issues", text,
                {"run_id": run_id, "issues": issues},
            )
            bus.publish("notification", note)
        await _post(run_id, "supervisor",
                    f"✅ Done — {reason or 'goal addressed'}", kind="message")
        return {"next": "FINISH", "iteration": iteration + 1}

    if nxt in AGENTS:
        # Loop breaker: a weak local model can re-task the same role forever
        # ("refine the CSS...") after it already reported completion. If the
        # target's last message says done and no tool action followed, verify
        # with QA instead of spending more iterations on the same instruction.
        msgs = await db.list_messages(run_id)
        idx = next((i for i in range(len(msgs) - 1, -1, -1)
                    if msgs[i]["agent"] == nxt and msgs[i]["kind"] == "message"), None)
        if idx is not None:
            after = msgs[idx + 1:]
            said_done = bool(re.search(
                r"\b(completed?|done|finished?|ready|all set|no further)\b",
                msgs[idx]["content"], re.I))
            did_work = any(
                m["kind"] == "action" or
                (m["kind"] == "tool_result" and "write_file OK" in m["content"])
                for m in after
            )
            if said_done and not did_work and len(after) <= 2:
                await _post(run_id, "system",
                            f"Loop breaker: {nxt} already reported completion with no "
                            "new actions — routing to QA instead of repeating the task.")
                nxt, reason = "qa", "verify the completed work before finishing"

        # Repeated routing to the same role (e.g. "QA needs to review" x5 with
        # no verdict, or "refine the CSS" x5) is a loop, not progress.
        recent = [m["content"] for m in reversed(msgs)
                  if m["agent"] == "supervisor" and m["kind"] == "message"
                  and m["content"].startswith("→ ")]
        streak = 0
        for c in recent:
            if c.startswith(f"→ {nxt}:"):
                streak += 1
            else:
                break
        if streak >= 2:
            override = "FINISH" if nxt == "qa" else "qa"
            await _post(run_id, "system",
                        f"Loop breaker: supervisor routed to {nxt} {streak + 1} times "
                        f"in a row — routing to {override} to break the loop.")
            nxt, reason = override, "repeated routing stopped; verifying current work"

    await _post(run_id, "supervisor", f"→ {nxt}: {reason}")
    return {"next": nxt, "iteration": iteration + 1, "fallback_choice": None}


# ---------------------------------------------------------------- graph

def build_graph(checkpointer: AsyncSqliteSaver):
    g: StateGraph = StateGraph(TeamState)
    g.add_node("plan_propose", plan_propose)
    g.add_node("plan_gate", plan_gate)
    g.add_node("supervisor", supervisor)
    g.add_node("fallback_gate", fallback_gate)
    for role in AGENTS:
        g.add_node(f"{role}_propose", make_propose_node(role))
        g.add_node(f"{role}_gate", make_gate_node(role))

    g.add_edge(START, "plan_propose")
    g.add_edge("plan_propose", "plan_gate")

    def route_after_plan(s: TeamState) -> str:
        if s.get("error"):
            return END
        if s.get("fallback_pending"):
            return "fallback_gate"
        return "supervisor"

    g.add_conditional_edges("plan_gate", route_after_plan,
                            {"supervisor": "supervisor", "fallback_gate": "fallback_gate",
                             END: END})

    def route_supervisor(s: TeamState) -> str:
        if s.get("error"):
            return END
        if s.get("fallback_pending"):
            return "fallback_gate"
        nxt = s.get("next", "FINISH")
        return nxt if nxt in AGENTS else END

    g.add_conditional_edges("supervisor", route_supervisor,
                            {**{a: f"{a}_propose" for a in AGENTS},
                             "fallback_gate": "fallback_gate", END: END})

    for role in AGENTS:
        def route_after_propose(s: TeamState, _role: str = role) -> str:
            if s.get("error"):
                return END
            if s.get("fallback_pending"):
                return "fallback_gate"
            proposal = s.get("proposal") or {}
            if proposal.get("approval_ids"):
                return f"{_role}_gate"
            return "supervisor"

        g.add_conditional_edges(
            f"{role}_propose", route_after_propose,
            {f"{role}_gate": f"{role}_gate", "supervisor": "supervisor",
             "fallback_gate": "fallback_gate", END: END},
        )
        g.add_edge(f"{role}_gate", "supervisor")

    def route_fallback(s: TeamState) -> str:
        if s.get("error"):
            return END
        return (s.get("fallback_pending") or {}).get("return_to", "supervisor")

    g.add_conditional_edges(
        "fallback_gate", route_fallback,
        {"plan_propose": "plan_propose", "supervisor": "supervisor",
         **{a: f"{a}_propose" for a in AGENTS}, END: END},
    )

    return g.compile(checkpointer=checkpointer)


# ------------------------------------------------------- run lifecycle

_graph = None
_saver: AsyncSqliteSaver | None = None
_saver_cm = None  # async CM that owns the saver's aiosqlite connection
_locks: dict[str, asyncio.Lock] = {}
_active: set[str] = set()


async def init_graph() -> None:
    global _graph, _saver, _saver_cm
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    _saver_cm = AsyncSqliteSaver.from_conn_string(str(CHECKPOINT_PATH))
    _saver = await _saver_cm.__aenter__()
    _graph = build_graph(_saver)


async def close_graph() -> None:
    global _graph, _saver, _saver_cm
    _graph = None
    _saver = None
    if _saver_cm is not None:
        await _saver_cm.__aexit__(None, None, None)
        _saver_cm = None


def _lock(run_id: str) -> asyncio.Lock:
    if run_id not in _locks:
        _locks[run_id] = asyncio.Lock()
    return _locks[run_id]


def _config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}, "recursion_limit": 200}


async def _was_cancelled(run_id: str) -> bool:
    run = await db.get_run(run_id)
    return bool(run and run.get("error") == "cancelled by user")


async def _invoke(run_id: str, payload) -> None:
    assert _graph is not None
    paused = False
    try:
        result = await _graph.ainvoke(payload, _config(run_id))
        if isinstance(result, dict) and "__interrupt__" in result:
            await db.update_run_status(run_id, "awaiting_approval")
            bus.publish("run_status", {"run_id": run_id, "status": "awaiting_approval"})
            paused = True
        else:
            err = (result or {}).get("error") if isinstance(result, dict) else None
            if await _was_cancelled(run_id):
                pass  # user cancelled while the graph was finishing — leave status
            elif err:
                await db.update_run_status(run_id, "error", error=str(err))
                await db.add_notification("error", "Run failed", str(err), {"run_id": run_id})
                bus.publish("run_status", {"run_id": run_id, "status": "error", "error": str(err)})
            else:
                await db.update_run_status(run_id, "completed")
                await _post(run_id, "system", "Run completed.", kind="message")
                bus.publish("run_status", {"run_id": run_id, "status": "completed"})
    except Exception as e:  # noqa: BLE001
        # Always surface the full traceback — a bare str(e) hides the cause.
        tb = traceback.format_exc()
        print(f"[run {run_id}] graph crashed:\n{tb}", file=sys.stderr, flush=True)
        if not await _was_cancelled(run_id):
            await db.update_run_status(run_id, "error", error=str(e))
            await db.add_notification(
                "error", "Run crashed", str(e),
                {"run_id": run_id, "traceback": tb[-4000:]},
            )
            bus.publish("run_status", {"run_id": run_id, "status": "error", "error": str(e)})
    finally:
        _active.discard(run_id)

    # Resume only after releasing _active, otherwise maybe_resume would see the
    # run as still active and bail — approvals decided mid-run would be lost.
    if paused:
        await maybe_resume(run_id)


async def spawn_run(run_id: str, goal: str) -> None:
    """Start a fresh run (fresh thread — one run per thread_id)."""
    async with _lock(run_id):
        _active.add(run_id)
        await db.update_run_status(run_id, "running")
        bus.publish("run_status", {"run_id": run_id, "status": "running"})
        asyncio.create_task(_invoke(run_id, {
            "run_id": run_id, "goal": goal, "iteration": 0, "plan": "",
            "review_state": "clean", "qa_rounds": 0, "forced_fixes": 0, "qa_issues": [],
        }))


async def maybe_resume(run_id: str) -> None:
    """Resume a paused run once every approval in the latest batch is decided."""
    if run_id in _active:
        return
    async with _lock(run_id):
        if run_id in _active:
            return
        run = await db.get_run(run_id)
        if not run or run["status"] != "awaiting_approval":
            return
        approvals = await db.list_approvals(run_id)
        if not approvals:
            return
        latest_batch = approvals[-1].get("batch") or approvals[-1]["id"]
        batch_rows = [a for a in approvals if (a.get("batch") or a["id"]) == latest_batch]
        if any(a["status"] == "pending" for a in batch_rows):
            return
        decisions = {a["id"]: a["decision"] or {"action": "reject"}
                     for a in batch_rows}
        _active.add(run_id)
        await db.update_run_status(run_id, "running")
        bus.publish("run_status", {"run_id": run_id, "status": "running"})
        asyncio.create_task(_invoke(run_id, Command(resume=decisions)))


async def cancel_run(run_id: str) -> None:
    async with _lock(run_id):
        approvals = await db.list_approvals(run_id, status="pending")
        for a in approvals:
            await db.decide_approval(a["id"], "expired", {"action": "cancel"})
        await db.update_run_status(run_id, "error", error="cancelled by user")
        bus.publish("run_status", {"run_id": run_id, "status": "error", "error": "cancelled"})
        _active.discard(run_id)
