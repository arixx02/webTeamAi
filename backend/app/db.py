"""SQLite persistence: projects, runs, messages, approvals, tasks, notifications,
settings. Uses aiosqlite with a single shared connection."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from .config import resolve_db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    workspace_path TEXT NOT NULL,
    workspace_mode TEXT NOT NULL DEFAULT 'managed', -- 'managed' | 'linked'
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    goal TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running', -- running | awaiting_approval | completed | error
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    agent TEXT NOT NULL,          -- user | supervisor | tech_lead | dev | qa | tester | designer | system
    kind TEXT NOT NULL DEFAULT 'message', -- message | plan | action | tool_result | error
    content TEXT NOT NULL,
    meta TEXT,                    -- JSON blob (actions, diffs, etc.)
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_run ON messages(run_id, id);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    type TEXT NOT NULL,           -- plan | file_write | file_delete | command | tool_grant | fallback | scope
    status TEXT NOT NULL DEFAULT 'pending', -- pending | approved | rejected | expired
    summary TEXT NOT NULL,
    payload TEXT NOT NULL,        -- JSON: full detail (diff, command, candidates...)
    decision TEXT,                -- JSON: what the user chose
    batch TEXT,                   -- approvals decided together share a batch
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_approvals_run ON approvals(run_id, status);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    title TEXT NOT NULL,
    assignee TEXT,
    status TEXT NOT NULL DEFAULT 'todo', -- todo | in_progress | done
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    level TEXT NOT NULL,          -- error | warning | info | success
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    meta TEXT,
    read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Database:
    def __init__(self) -> None:
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        if self._conn is not None:
            return
        path = resolve_db_path()
        self._conn = await aiosqlite.connect(path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected")
        return self._conn

    # ---- generic helpers -------------------------------------------------
    async def _one(self, sql: str, args: tuple = ()) -> dict | None:
        cur = await self.conn.execute(sql, args)
        row = await cur.fetchone()
        await cur.close()
        return dict(row) if row else None

    async def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        cur = await self.conn.execute(sql, args)
        rows = await cur.fetchall()
        await cur.close()
        return [dict(r) for r in rows]

    async def _run(self, sql: str, args: tuple = ()) -> None:
        await self.conn.execute(sql, args)
        await self.conn.commit()

    # ---- projects --------------------------------------------------------
    async def create_project(self, name: str, workspace_path: str, mode: str) -> dict:
        pid = new_id()
        await self._run(
            "INSERT INTO projects (id, name, workspace_path, workspace_mode, created_at) VALUES (?,?,?,?,?)",
            (pid, name, workspace_path, mode, now()),
        )
        return await self.get_project(pid)

    async def set_project_workspace(self, pid: str, path: str) -> None:
        await self._run("UPDATE projects SET workspace_path = ? WHERE id = ?", (path, pid))

    async def delete_project(self, pid: str) -> None:
        """Cascade-delete a project: messages/approvals/tasks -> runs -> project."""
        run_ids = [r["id"] for r in await self._all("SELECT id FROM runs WHERE project_id = ?", (pid,))]
        for rid in run_ids:
            await self._run("DELETE FROM messages WHERE run_id = ?", (rid,))
            await self._run("DELETE FROM approvals WHERE run_id = ?", (rid,))
            await self._run("DELETE FROM tasks WHERE run_id = ?", (rid,))
        await self._run("DELETE FROM runs WHERE project_id = ?", (pid,))
        await self._run("DELETE FROM projects WHERE id = ?", (pid,))
        for key in (f"backend:{pid}", f"warned:{pid}", f"grants:{pid}"):
            await self._run("DELETE FROM settings WHERE key = ?", (key,))

    async def get_project(self, pid: str) -> dict | None:
        return await self._one("SELECT * FROM projects WHERE id = ?", (pid,))

    async def list_projects(self) -> list[dict]:
        return await self._all("SELECT * FROM projects ORDER BY created_at DESC")

    # ---- runs ------------------------------------------------------------
    async def create_run(self, project_id: str, goal: str) -> dict:
        rid = new_id()
        ts = now()
        await self._run(
            "INSERT INTO runs (id, project_id, goal, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            (rid, project_id, goal, "running", ts, ts),
        )
        return await self.get_run(rid)

    async def get_run(self, rid: str) -> dict | None:
        return await self._one("SELECT * FROM runs WHERE id = ?", (rid,))

    async def list_runs(self, project_id: str) -> list[dict]:
        return await self._all(
            "SELECT * FROM runs WHERE project_id = ? ORDER BY created_at DESC", (project_id,)
        )

    async def update_run_status(self, rid: str, status: str, error: str | None = None) -> None:
        await self._run(
            "UPDATE runs SET status = ?, error = ?, updated_at = ? WHERE id = ?",
            (status, error, now(), rid),
        )

    # ---- messages --------------------------------------------------------
    async def add_message(
        self, run_id: str, agent: str, content: str,
        kind: str = "message", meta: dict | None = None,
    ) -> dict:
        ts = now()
        cur = await self.conn.execute(
            "INSERT INTO messages (run_id, agent, kind, content, meta, created_at) VALUES (?,?,?,?,?,?)",
            (run_id, agent, kind, content, json.dumps(meta) if meta else None, ts),
        )
        await self.conn.commit()
        row = await self._one("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,))
        await cur.close()
        return row  # type: ignore[return-value]

    async def list_messages(self, run_id: str) -> list[dict]:
        rows = await self._all(
            "SELECT * FROM messages WHERE run_id = ? ORDER BY id ASC", (run_id,)
        )
        for r in rows:
            r["meta"] = json.loads(r["meta"]) if r["meta"] else None
        return rows

    # ---- approvals -------------------------------------------------------
    async def create_approval(
        self, run_id: str, type_: str, summary: str, payload: dict,
        batch: str | None = None,
    ) -> dict:
        aid = new_id()
        await self._run(
            "INSERT INTO approvals (id, run_id, type, status, summary, payload, batch, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (aid, run_id, type_, "pending", summary, json.dumps(payload), batch, now()),
        )
        return await self.get_approval(aid)

    async def get_approval(self, aid: str) -> dict | None:
        row = await self._one("SELECT * FROM approvals WHERE id = ?", (aid,))
        if row:
            row["payload"] = json.loads(row["payload"])
            row["decision"] = json.loads(row["decision"]) if row["decision"] else None
        return row

    async def list_approvals(self, run_id: str | None = None, status: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM approvals WHERE 1=1", []
        if run_id:
            sql += " AND run_id = ?"
            args.append(run_id)
        if status:
            sql += " AND status = ?"
            args.append(status)
        sql += " ORDER BY created_at ASC"
        rows = await self._all(sql, tuple(args))
        for row in rows:
            row["payload"] = json.loads(row["payload"])
            row["decision"] = json.loads(row["decision"]) if row["decision"] else None
        return rows

    async def decide_approval(self, aid: str, status: str, decision: dict) -> None:
        await self._run(
            "UPDATE approvals SET status = ?, decision = ?, decided_at = ? WHERE id = ?",
            (status, json.dumps(decision), now(), aid),
        )

    # ---- tasks -----------------------------------------------------------
    async def create_task(self, run_id: str, title: str, assignee: str | None = None) -> dict:
        tid = new_id()
        await self._run(
            "INSERT INTO tasks (id, run_id, title, assignee, status, created_at) VALUES (?,?,?,?,?,?)",
            (tid, run_id, title, assignee, "todo", now()),
        )
        return await self._one("SELECT * FROM tasks WHERE id = ?", (tid,))  # type: ignore[return-value]

    async def list_tasks(self, run_id: str) -> list[dict]:
        return await self._all("SELECT * FROM tasks WHERE run_id = ? ORDER BY created_at ASC", (run_id,))

    async def set_task_status(self, tid: str, status: str) -> None:
        await self._run("UPDATE tasks SET status = ? WHERE id = ?", (status, tid))

    # ---- notifications ---------------------------------------------------
    async def add_notification(self, level: str, title: str, body: str = "", meta: dict | None = None) -> dict:
        cur = await self.conn.execute(
            "INSERT INTO notifications (level, title, body, meta, read, created_at) VALUES (?,?,?,?,0,?)",
            (level, title, body, json.dumps(meta) if meta else None, now()),
        )
        await self.conn.commit()
        row = await self._one("SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,))
        await cur.close()
        row["meta"] = json.loads(row["meta"]) if row and row["meta"] else None  # type: ignore[union-attr]
        return row  # type: ignore[return-value]

    async def list_notifications(self, unread_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM notifications"
        if unread_only:
            sql += " WHERE read = 0"
        sql += " ORDER BY id DESC LIMIT 100"
        rows = await self._all(sql)
        for r in rows:
            r["meta"] = json.loads(r["meta"]) if r["meta"] else None
        return rows

    async def mark_notifications_read(self, ids: list[int] | None = None) -> None:
        if ids:
            placeholders = ",".join("?" * len(ids))
            await self._run(f"UPDATE notifications SET read = 1 WHERE id IN ({placeholders})", tuple(ids))
        else:
            await self._run("UPDATE notifications SET read = 1")

    # ---- settings --------------------------------------------------------
    async def get_setting(self, key: str, default: Any = None) -> Any:
        row = await self._one("SELECT value FROM settings WHERE key = ?", (key,))
        if row is None:
            return default
        return json.loads(row["value"])

    async def set_setting(self, key: str, value: Any) -> None:
        await self._run(
            "INSERT INTO settings (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    async def all_settings(self) -> dict:
        rows = await self._all("SELECT key, value FROM settings")
        return {r["key"]: json.loads(r["value"]) for r in rows}


db = Database()
