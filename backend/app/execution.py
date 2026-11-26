"""Pluggable execution backends.

The graph only ever talks to ExecutionBackend; 'local' and 'opencode' are
interchangeable. Capability detection runs at startup so the UI can show
what's available on this machine (see GET /api/backends).
"""

from __future__ import annotations

import abc
import asyncio
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .config import settings


@dataclass
class ExecResult:
    ok: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    error: str | None = None


@dataclass
class BackendInfo:
    name: str
    label: str
    available: bool
    detail: str = ""
    capabilities: list[str] = field(default_factory=list)


class ExecutionBackend(abc.ABC):
    name: str = "base"
    label: str = "Base"

    @abc.abstractmethod
    async def capabilities(self) -> BackendInfo: ...

    @abc.abstractmethod
    async def write_file(self, workspace: Path, rel_path: str, content: str) -> ExecResult: ...

    @abc.abstractmethod
    async def read_file(self, workspace: Path, rel_path: str) -> ExecResult: ...

    @abc.abstractmethod
    async def delete_file(self, workspace: Path, rel_path: str) -> ExecResult: ...

    @abc.abstractmethod
    async def run_command(self, workspace: Path, command: str) -> ExecResult: ...

    # ---- shared helpers --------------------------------------------------
    @staticmethod
    def safe_path(workspace: Path, rel_path: str) -> Path:
        """Resolve rel_path inside workspace; reject escapes."""
        ws = workspace.resolve()
        target = (ws / rel_path).resolve()
        if target != ws and ws not in target.parents:
            raise ValueError(f"Path escapes workspace: {rel_path}")
        return target


class LocalBackend(ExecutionBackend):
    name = "local"
    label = "Local (direct)"

    async def capabilities(self) -> BackendInfo:
        return BackendInfo(
            name=self.name,
            label=self.label,
            available=True,
            detail=f"Runs in this machine's shell, cwd = workspace",
            capabilities=["write_file", "read_file", "delete_file", "run_command"],
        )

    async def write_file(self, workspace: Path, rel_path: str, content: str) -> ExecResult:
        try:
            target = self.safe_path(workspace, rel_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return ExecResult(ok=True, stdout=f"wrote {rel_path}")
        except Exception as e:  # noqa: BLE001
            return ExecResult(ok=False, error=str(e))

    async def read_file(self, workspace: Path, rel_path: str) -> ExecResult:
        try:
            target = self.safe_path(workspace, rel_path)
            if not target.exists():
                return ExecResult(ok=False, error=f"not found: {rel_path}")
            return ExecResult(ok=True, stdout=target.read_text(encoding="utf-8", errors="replace"))
        except Exception as e:  # noqa: BLE001
            return ExecResult(ok=False, error=str(e))

    async def delete_file(self, workspace: Path, rel_path: str) -> ExecResult:
        try:
            target = self.safe_path(workspace, rel_path)
            if not target.exists():
                return ExecResult(ok=False, error=f"not found: {rel_path}")
            target.unlink()
            return ExecResult(ok=True, stdout=f"deleted {rel_path}")
        except Exception as e:  # noqa: BLE001
            return ExecResult(ok=False, error=str(e))

    async def run_command(self, workspace: Path, command: str) -> ExecResult:
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                cwd=str(workspace),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                out, err = await asyncio.wait_for(
                    proc.communicate(), timeout=settings.command_timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                return ExecResult(ok=False, error=f"timed out after {settings.command_timeout}s")
            stdout = out.decode("utf-8", errors="replace")[: settings.command_output_cap]
            stderr = err.decode("utf-8", errors="replace")[: settings.command_output_cap]
            return ExecResult(
                ok=proc.returncode == 0,
                stdout=stdout,
                stderr=stderr,
                exit_code=proc.returncode,
            )
        except Exception as e:  # noqa: BLE001
            return ExecResult(ok=False, error=str(e))


class OpenCodeBackend(ExecutionBackend):
    """Runs approved commands through the OpenCode CLI (`opencode run`).

    File operations are plain local I/O (same workspace filesystem). Commands
    are executed by an OpenCode agent instead of a raw shell when the CLI is
    on PATH — OpenCode owns its own session, model and tool execution. The app
    never connects to OpenCode's HTTP API and never uses OpenCode's model for
    its own team orchestration (that goes through LiteLLM).
    """

    name = "opencode"
    label = "OpenCode (session)"

    def __init__(self) -> None:
        self._exe = shutil.which("opencode")

    async def capabilities(self) -> BackendInfo:
        if self._exe:
            return BackendInfo(
                name=self.name,
                label=self.label,
                available=True,
                detail=f"found at {self._exe}",
                capabilities=["write_file", "read_file", "delete_file", "run_command"],
            )
        return BackendInfo(
            name=self.name,
            label=self.label,
            available=False,
            detail="opencode CLI not found on PATH",
            capabilities=[],
        )

    async def write_file(self, workspace: Path, rel_path: str, content: str) -> ExecResult:
        return await LocalBackend().write_file(workspace, rel_path, content)

    async def read_file(self, workspace: Path, rel_path: str) -> ExecResult:
        return await LocalBackend().read_file(workspace, rel_path)

    async def delete_file(self, workspace: Path, rel_path: str) -> ExecResult:
        return await LocalBackend().delete_file(workspace, rel_path)

    async def run_command(self, workspace: Path, command: str) -> ExecResult:
        if not self._exe:
            return ExecResult(ok=False, error="opencode CLI not available")
        # Route through an OpenCode session so the work is attributable & logged
        prompt = f"Run this shell command in the project directory and report the output: {command}"
        try:
            # `.env` is read by pydantic-settings but not exported to the
            # process environment — pass the key explicitly to the CLI.
            env = dict(os.environ)
            key = settings.opencode_api_key
            if key:
                env["OPENCODE_API_KEY"] = key
                env.setdefault("OPENCODE_ZEN_API_KEY", key)
            proc = await asyncio.create_subprocess_exec(
                self._exe, "run", prompt,
                cwd=str(workspace),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                out, err = await asyncio.wait_for(
                    proc.communicate(), timeout=settings.command_timeout
                )
            except asyncio.TimeoutError:
                proc.kill()
                return ExecResult(ok=False, error=f"timed out after {settings.command_timeout}s")
            stdout = out.decode("utf-8", errors="replace")[: settings.command_output_cap]
            stderr = err.decode("utf-8", errors="replace")[: settings.command_output_cap]
            return ExecResult(
                ok=proc.returncode == 0, stdout=stdout, stderr=stderr, exit_code=proc.returncode
            )
        except Exception as e:  # noqa: BLE001
            return ExecResult(ok=False, error=str(e))


BACKENDS: dict[str, ExecutionBackend] = {
    "local": LocalBackend(),
    "opencode": OpenCodeBackend(),
}


def get_backend(name: str) -> ExecutionBackend:
    if name not in BACKENDS:
        raise KeyError(f"unknown backend: {name}")
    return BACKENDS[name]


async def detect_backends() -> list[BackendInfo]:
    return [await b.capabilities() for b in BACKENDS.values()]
