"""FastAPI app: REST API + WebSocket event stream."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from . import execution, graph, opencode_local
from .config import settings
from .db import db
from .events import bus

# ---------------------------------------------------------------- lifespan


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    await graph.init_graph()
    yield
    await graph.close_graph()
    await opencode_local.stop()
    await db.close()


app = FastAPI(title="Agent Team", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- models


class ProjectIn(BaseModel):
    name: str
    workspace_mode: str = "managed"  # managed | linked
    workspace_path: str | None = None  # required for linked
    backend: str = "local"


class RunIn(BaseModel):
    goal: str


class DecisionIn(BaseModel):
    action: str  # approve | reject | approve_always | answer | use_model | retry | abort
    answer: str | None = None
    model: str | None = None
    reason: str | None = None
    feedback: str | None = None


class MessageIn(BaseModel):
    content: str


class SettingsIn(BaseModel):
    key: str
    value: object


# ---------------------------------------------------------------- helpers


def _ws_url() -> str:
    return f"ws://{settings.host}:{settings.port}/ws"


def _slug(name: str) -> str:
    """Readable folder prefix: 'Ana Portfolio' -> 'ana-portfolio'."""
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:40] or "project"


async def _resolve_workspace(project: dict) -> str:
    if project["workspace_mode"] == "linked":
        path = Path(project["workspace_path"])
        if not path.exists():
            raise HTTPException(400, f"workspace path does not exist: {path}")
        return str(path.resolve())
    # Prefer the stored path (readable "<name>-<id>" folders); legacy rows
    # created before that still fall back to the raw id folder.
    stored = project.get("workspace_path") or ""
    root = Path(stored) if stored else Path(settings.workspace_root) / project["id"]
    root.mkdir(parents=True, exist_ok=True)
    return str(root)


# ---------------------------------------------------------------- projects


@app.get("/api/projects")
async def list_projects():
    projects = await db.list_projects()
    for p in projects:
        runs = await db.list_runs(p["id"])
        p["run_count"] = len(runs)
        p["latest_status"] = runs[0]["status"] if runs else None
    return projects


@app.post("/api/projects", status_code=201)
async def create_project(body: ProjectIn):
    if body.workspace_mode == "linked":
        if not body.workspace_path:
            raise HTTPException(400, "workspace_path required for linked mode")
        if not Path(body.workspace_path).exists():
            raise HTTPException(400, f"path does not exist: {body.workspace_path}")
        ws = str(Path(body.workspace_path).resolve())
    else:
        ws = ""  # filled in below once the project id exists
    project = await db.create_project(body.name, ws, body.workspace_mode)
    if body.workspace_mode == "managed":
        # Readable folder name so workspaces/ isn't a wall of hashes:
        # "Ana Portfolio" -> workspaces/ana-portfolio-<id>
        ws = str(Path(settings.workspace_root) / f"{_slug(body.name)}-{project['id']}")
        Path(ws).mkdir(parents=True, exist_ok=True)
        await db.set_project_workspace(project["id"], ws)
        project["workspace_path"] = ws
    # store backend choice on the row via settings (schema keeps projects lean)
    await db.set_setting(f"backend:{project['id']}", body.backend)
    project["backend"] = body.backend
    return project


@app.get("/api/projects/{pid}")
async def get_project(pid: str):
    project = await db.get_project(pid)
    if not project:
        raise HTTPException(404, "project not found")
    project["backend"] = await db.get_setting(f"backend:{pid}", "local")
    project["runs"] = await db.list_runs(pid)
    return project


@app.delete("/api/projects/{pid}")
async def delete_project(pid: str, delete_workspace: bool = False):
    project = await db.get_project(pid)
    if not project:
        raise HTTPException(404, "project not found")
    # block while a run is live (cancel it first from the UI)
    for r in await db.list_runs(pid):
        if r["status"] in ("running", "awaiting_approval"):
            raise HTTPException(409, "project has an active run — cancel it first")
    removed_files = False
    if delete_workspace and project["workspace_mode"] == "managed":
        path = Path(project["workspace_path"]) if project.get("workspace_path") else Path("") / pid
        # safety: only ever delete inside the managed workspace root
        root = Path(settings.workspace_root).resolve()
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved.parent == root:  # direct child of workspaces/ only
            if resolved.exists():
                shutil.rmtree(resolved, ignore_errors=True)
                removed_files = True
    await db.delete_project(pid)
    await db.add_notification(
        "info", "Project deleted",
        f"“{project['name']}” was removed"
        + (" including its workspace files." if removed_files else ". Workspace files were kept."),
        meta={"project_id": pid},
    )
    return {"deleted": pid, "workspace_removed": removed_files}


@app.post("/api/projects/{pid}/open-folder")
async def open_folder(pid: str):
    project = await db.get_project(pid)
    if not project:
        raise HTTPException(404, "project not found")
    path = await _resolve_workspace(project)
    try:
        if os.name == "nt":
            os.startfile(path)  # type: ignore[attr-defined]
        elif os.name == "posix":
            subprocess.Popen(["xdg-open", path])
    except OSError as e:
        raise HTTPException(400, f"could not open folder: {e}")
    return {"opened": path}


# ---------------------------------------------------------------- runs


@app.post("/api/projects/{pid}/runs", status_code=201)
async def start_run(pid: str, body: RunIn):
    project = await db.get_project(pid)
    if not project:
        raise HTTPException(404, "project not found")
    if not body.goal.strip():
        raise HTTPException(400, "goal is empty")
    # block concurrent runs on the same project
    for r in await db.list_runs(pid):
        if r["status"] in ("running", "awaiting_approval"):
            raise HTTPException(409, "project already has an active run")
    if project["workspace_mode"] == "managed":
        await _resolve_workspace(project)
    run = await db.create_run(pid, body.goal)
    await db.add_message(run["id"], "user", body.goal, kind="message")
    await graph.spawn_run(run["id"], body.goal)
    return run


@app.get("/api/runs/{rid}")
async def get_run(rid: str):
    run = await db.get_run(rid)
    if not run:
        raise HTTPException(404, "run not found")
    return {
        "run": run,
        "messages": await db.list_messages(rid),
        "approvals": await db.list_approvals(rid),
        "tasks": await db.list_tasks(rid),
    }


@app.post("/api/runs/{rid}/messages")
async def user_message(rid: str, body: MessageIn):
    run = await db.get_run(rid)
    if not run:
        raise HTTPException(404, "run not found")
    if run["status"] not in ("running", "awaiting_approval", "completed"):
        raise HTTPException(409, f"run is {run['status']}")
    row = await db.add_message(rid, "user", body.content)
    bus.publish("message", {**row, "color": "#e2e8f0"})
    return row


@app.post("/api/runs/{rid}/cancel")
async def cancel_run(rid: str):
    run = await db.get_run(rid)
    if not run:
        raise HTTPException(404, "run not found")
    await graph.cancel_run(rid)
    return {"ok": True}


# ---------------------------------------------------------------- approvals


@app.get("/api/approvals")
async def list_approvals(run_id: str | None = None, status: str | None = None):
    return await db.list_approvals(run_id, status)


@app.post("/api/approvals/{aid}/decide")
async def decide_approval(aid: str, body: DecisionIn):
    approval = await db.get_approval(aid)
    if not approval:
        raise HTTPException(404, "approval not found")
    if approval["status"] != "pending":
        raise HTTPException(409, f"approval already {approval['status']}")

    decision = {"action": body.action}
    if body.answer is not None:
        decision["answer"] = body.answer
    if body.model is not None:
        decision["model"] = body.model
    if body.reason is not None:
        decision["reason"] = body.reason
    if body.feedback is not None:
        decision["feedback"] = body.feedback

    # Fallback approvals are decided directly here (the graph reads them via
    # interrupt resume); action/plan approvals are decided by the gate node on
    # resume — but we record the intent immediately so the UI is instant.
    if approval["type"] == "fallback":
        await db.decide_approval(aid, "approved", decision)
        bus.publish("approval_resolved", {"run_id": approval["run_id"]})
        await graph.maybe_resume(approval["run_id"])
        return {"ok": True, "resumed": True}

    status = "approved" if body.action in ("approve", "approve_always", "answer") else "rejected"
    await db.decide_approval(aid, status, decision)
    bus.publish("approval_updated", {"approval": await db.get_approval(aid)})

    # resume when the whole batch is decided
    approvals = await db.list_approvals(approval["run_id"])
    latest_batch = approval.get("batch") or approval["id"]
    batch_rows = [a for a in approvals if (a.get("batch") or a["id"]) == latest_batch]
    if all(a["status"] != "pending" for a in batch_rows):
        await graph.maybe_resume(approval["run_id"])
        return {"ok": True, "resumed": True}
    return {"ok": True, "resumed": False}


# ---------------------------------------------------------------- tasks


@app.get("/api/runs/{rid}/tasks")
async def list_tasks(rid: str):
    return await db.list_tasks(rid)


@app.post("/api/tasks/{tid}/status")
async def set_task_status(tid: str, status: str):
    if status not in ("todo", "in_progress", "done"):
        raise HTTPException(400, "invalid status")
    await db.set_task_status(tid, status)
    return {"ok": True}


# ---------------------------------------------------------------- notifications


@app.get("/api/notifications")
async def notifications(unread: bool = False):
    return await db.list_notifications(unread_only=unread)


@app.post("/api/notifications/read")
async def mark_read(ids: list[int] | None = None):
    await db.mark_notifications_read(ids)
    return {"ok": True}


# ---------------------------------------------------------------- settings


@app.get("/api/settings")
async def get_settings():
    s = await db.all_settings()
    # never leak full API keys if they were ever stored
    # Env-only DEFAULT_MODEL is the effective value until overridden in SQLite.
    s.setdefault("default_model", settings.default_model)
    return s


@app.put("/api/settings")
async def put_settings(body: SettingsIn):
    await db.set_setting(body.key, body.value)
    bus.publish("settings_changed", {"key": body.key})
    return {"ok": True}


@app.get("/api/backends")
async def backends():
    return [b.__dict__ for b in await execution.detect_backends()]


PROVIDER_KEYS = [
    ("OpenAI", "OPENAI_API_KEY"),
    ("Anthropic", "ANTHROPIC_API_KEY"),
    ("OpenRouter", "OPENROUTER_API_KEY"),
    ("OpenCode (Zen/Go)", "OPENCODE_API_KEY"),
    ("Groq", "GROQ_API_KEY"),
    ("Together", "TOGETHERAI_API_KEY"),
    ("Mistral", "MISTRAL_API_KEY"),
    ("DeepSeek", "DEEPSEEK_API_KEY"),
    ("Gemini", "GEMINI_API_KEY"),
]

STATIC_MODEL_HINTS = [
    "openrouter/auto",
    "openai/gpt-4o-mini",
    "anthropic/claude-sonnet-4.5",
    "gemini/gemini-2.5-flash",
    "ollama/llama3.1",
    "opencode/big-pickle",
]

# Catalog requests are cached briefly — the Settings panel fetches on mount.
_MODEL_CACHE: dict = {"at": 0.0, "data": None}


@app.get("/api/models")
async def available_models():
    """Model ids this machine can actually use, for Settings suggestions.

    OpenRouter's catalog is public; OpenCode's Zen/Go catalog needs the key.
    Failures are reported in `warnings` and never break the endpoint — the
    static hints are always included so the picker stays usable offline.
    """
    import os
    import time

    import httpx

    now = time.monotonic()
    if _MODEL_CACHE["data"] and now - _MODEL_CACHE["at"] < 600:
        return _MODEL_CACHE["data"]

    out: list[dict] = [
        {"provider": "Suggested", "model": m} for m in STATIC_MODEL_HINTS
    ]
    warnings: list[str] = []

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get("https://openrouter.ai/api/v1/models")
            r.raise_for_status()
            for m in r.json().get("data", []):
                mid = m.get("id")
                if mid:
                    out.append({"provider": "OpenRouter", "model": f"openrouter/{mid}"})
    except Exception as e:  # noqa: BLE001
        warnings.append(f"OpenRouter catalog unavailable: {type(e).__name__}")

    key = os.environ.get("OPENCODE_API_KEY") or settings.opencode_api_key
    if key:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(
                    "https://opencode.ai/zen/v1/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
                r.raise_for_status()
                for m in r.json().get("data", []):
                    mid = m.get("id")
                    if mid:
                        out.append({"provider": "OpenCode", "model": f"opencode/{mid}"})
                        out.append(
                            {"provider": "OpenCode CLI", "model": f"opencode-cli/{mid}"}
                        )
        except Exception as e:  # noqa: BLE001
            warnings.append(f"OpenCode catalog unavailable: {type(e).__name__}")
    else:
        warnings.append("OpenCode catalog skipped: OPENCODE_API_KEY not set")

    # de-dupe, preserving order
    seen: set[str] = set()
    unique = [m for m in out if not (m["model"] in seen or seen.add(m["model"]))]
    data = {"models": unique, "warnings": warnings}
    _MODEL_CACHE["data"] = data
    _MODEL_CACHE["at"] = now
    return data


@app.get("/api/providers")
async def providers():
    import os
    return [
        {"provider": name, "env": env, "configured": bool(os.environ.get(env))}
        for name, env in PROVIDER_KEYS
    ]


@app.get("/api/agents")
async def agents():
    from .prompts import ROLE_PROMPTS
    return [{"role": r, "prompt": p} for r, p in ROLE_PROMPTS.items()]


# ---------------------------------------------------------------- websocket


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    queue = bus.subscribe()
    try:
        await ws.send_text(json.dumps({"type": "hello", "data": {"ok": True}}))
        while True:
            event = await queue.get()
            await ws.send_text(event)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 — client gone or send failed
        pass
    finally:
        bus.unsubscribe(queue)


@app.get("/api/health")
async def health():
    return {"ok": True, "ws": _ws_url()}
