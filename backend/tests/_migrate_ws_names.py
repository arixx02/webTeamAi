"""One-time: rename legacy workspaces/<hash> folders to <name>-<hash>.

New projects get readable folder names automatically (see main._slug); this
brings existing rows in line. Safe to re-run: already-renamed rows are skipped.

Run: .venv\\Scripts\\python tests\\_migrate_ws_names.py   (backend stopped)
"""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.db import db  # noqa: E402


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:40] or "project"


async def main() -> None:
    await db.connect()
    root = Path(settings.workspace_root)
    changed = 0
    for p in await db.list_projects():
        if p["workspace_mode"] != "managed":
            continue
        current = Path(p["workspace_path"]) if p.get("workspace_path") else None
        if current is None:
            # no stored path yet — point it at the readable target
            await db.set_project_workspace(p["id"], str(root / f"{slug(p['name'])}-{p['id']}"))
            changed += 1
            continue
        if current.name != p["id"]:
            continue  # already readable (or user-renamed) — leave it alone
        target = root / f"{slug(p['name'])}-{p['id']}"
        if current.exists() and not target.exists():
            current.rename(target)
            print(f"renamed: {current.name} -> {target.name}")
        if target.exists() or not current.exists():
            await db.set_project_workspace(p["id"], str(target))
            changed += 1
        else:
            print(f"skipped (target exists): {current}")
    await db.close()
    print(f"done: {changed} project(s) updated")


asyncio.run(main())
