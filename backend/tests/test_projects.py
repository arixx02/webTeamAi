"""Project lifecycle via the API: readable folder names + delete semantics.

Run: .venv\\Scripts\\python tests\\test_projects.py   (backend running on :8000)
"""
from __future__ import annotations

import pathlib
import tempfile

import httpx

API = "http://127.0.0.1:8000"

with httpx.Client(timeout=30) as c:
    # 1. create -> folder must be <slug>-<id>, not a bare hash
    p = c.post(f"{API}/api/projects", json={
        "name": "Delete Me Test", "workspace_mode": "managed", "backend": "local",
    }).json()
    pid, ws = p["id"], p["workspace_path"]
    name = ws.replace("\\", "/").rsplit("/", 1)[-1]
    assert name == f"delete-me-test-{pid}", f"bad folder name: {name}"
    print(f"OK  readable folder: {name}")

    # 2. delete WITHOUT workspace files -> folder stays
    r = c.delete(f"{API}/api/projects/{pid}")
    assert r.status_code == 200, r.text
    assert pathlib.Path(ws).exists(), "folder should be kept"
    assert c.get(f"{API}/api/projects/{pid}").status_code == 404
    print("OK  delete keeps files")
    pathlib.Path(ws).rmdir()  # test artifact; clean up what we created

    # 3. delete WITH workspace files -> folder gone
    p2 = c.post(f"{API}/api/projects", json={
        "name": "Delete Me Too", "workspace_mode": "managed", "backend": "local",
    }).json()
    r = c.delete(f"{API}/api/projects/{p2['id']}?delete_workspace=true")
    assert r.status_code == 200, r.text
    assert r.json()["workspace_removed"] is True
    assert not pathlib.Path(p2["workspace_path"]).exists(), "folder should be gone"
    print("OK  delete removes files")

    # 4. linked project: delete never touches the linked folder
    linked = tempfile.mkdtemp(prefix="linked_ws_")
    p3 = c.post(f"{API}/api/projects", json={
        "name": "Linked Test", "workspace_mode": "linked",
        "workspace_path": linked, "backend": "local",
    }).json()
    r = c.delete(f"{API}/api/projects/{p3['id']}?delete_workspace=true")
    assert r.status_code == 200, r.text
    assert r.json()["workspace_removed"] is False
    assert pathlib.Path(linked).exists(), "linked folder must never be deleted"
    print("OK  linked folder untouched")

    # 5. missing project -> 404
    assert c.delete(f"{API}/api/projects/nope").status_code == 404

print("PROJECT DELETE TEST PASSED")
