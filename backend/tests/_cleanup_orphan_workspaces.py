"""One-time: delete unreferenced workspaces/<hash> folders.

A folder is an orphan only if BOTH hold:
  - its name is a bare 12-hex project id (never a readable "<name>-<id>" folder)
  - no project row in the DB references it

Run: .venv\\Scripts\\python tests\\_cleanup_orphan_workspaces.py   (backend stopped or idle)
"""
from __future__ import annotations

import asyncio
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.db import db  # noqa: E402

HASH_RE = re.compile(r"^[0-9a-f]{12}$")


async def main() -> None:
    await db.connect()
    root = Path(settings.workspace_root)
    referenced = {Path(p["workspace_path"]).name for p in await db.list_projects()}
    await db.close()

    orphans = [
        d for d in sorted(root.iterdir())
        if d.is_dir() and HASH_RE.match(d.name) and d.name not in referenced
    ]
    if not orphans:
        print("no orphan folders found")
        return
    total = sum(f.stat().st_size for d in orphans for f in d.rglob("*") if f.is_file())
    print(f"{len(orphans)} orphan folder(s), {total // 1024} KB total:")
    for d in orphans:
        print(f"  {d.name}")
    for d in orphans:
        shutil.rmtree(d, ignore_errors=True)
    print("deleted.")


asyncio.run(main())
