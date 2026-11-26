"""OpenCode local-server LLM provider.

Uses OpenCode CLI's shared background service, whose URL and password are
written by the CLI itself to `~/.local/state/opencode/service.json`. No process
management here — the CLI owns its service. LiteLLM reaches it through a custom
provider registered in llm.py, so the gateway stays the only LLM entry point
and the CLI's own entitlements (including free models) apply.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import time
from pathlib import Path

import httpx

from .config import settings


def _state_file() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state"))
    return base / "opencode" / "service.json"


def _read_state() -> dict | None:
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        if data.get("url") and data.get("password"):
            return data
    except (OSError, ValueError):
        pass
    return None


def _headers(password: str) -> dict[str, str]:
    # OpenCode's local API uses HTTP Basic with username "opencode".
    pw = settings.opencode_server_password or password
    token = base64.b64encode(f"opencode:{pw}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


async def _alive(base: str, password: str) -> bool:
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            r = await client.get(f"{base}/api/info", headers=_headers(password))
        return r.status_code == 200
    except Exception:  # noqa: BLE001 — service not up yet
        return False


async def ensure_server() -> tuple[str, str]:
    """Return (base_url, password) for the CLI's shared service."""
    state = _read_state()
    if state and await _alive(state["url"], state["password"]):
        return state["url"], state["password"]

    # Ask the CLI to start/restart its own service (short-lived command).
    exe = shutil.which("opencode")
    if not exe:
        raise RuntimeError("opencode CLI not found on PATH")
    proc = await asyncio.create_subprocess_exec(
        exe, "service", "start",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.wait()

    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        state = _read_state()
        if state and await _alive(state["url"], state["password"]):
            return state["url"], state["password"]
        await asyncio.sleep(0.5)
    raise RuntimeError("OpenCode shared service did not become available within 30s")


async def generate(prompt: str, model_id: str, timeout: float | None = None) -> str:
    """One-shot generation via the CLI service (uses CLI auth/entitlement)."""
    base, password = await ensure_server()
    payload = {
        "prompt": prompt,
        "model": {"providerID": "opencode", "id": model_id},
    }
    try:
        async with httpx.AsyncClient(timeout=timeout or settings.llm_timeout) as client:
            last_error = ""
            # Endpoint name changed between OpenCode versions; try both.
            for path in ("/api/experimental/generate/text", "/api/experimental/generate"):
                r = await client.post(
                    f"{base}{path}",
                    headers=_headers(password),
                    json=payload,
                )
                if r.status_code == 404:
                    last_error = "endpoint not found"
                    continue
                if r.status_code != 200:
                    raise RuntimeError(
                        f"OpenCode local API {r.status_code}: {r.text[:300]}"
                    )
                return str(r.json()["data"]["text"])
            raise RuntimeError(f"OpenCode local API has no generate endpoint ({last_error})")
    except httpx.HTTPError as e:
        raise RuntimeError(f"OpenCode local API error: {e}") from e


async def stop() -> None:
    """No-op: the shared service belongs to the user's OpenCode CLI, not us."""
    return None
