"""Unit test: the OpenCode backend forwards the app's OPENCODE_API_KEY to the
`opencode run` subprocess (pydantic-settings reads .env but does not export it).

Run: .venv\\Scripts\\python tests\\test_execution.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import execution  # noqa: E402


class FakeProc:
    returncode = 0

    async def communicate(self):
        return b"ok", b""


async def main() -> None:
    backend = execution.OpenCodeBackend()
    backend._exe = "opencode"  # force "installed" for the test
    execution.settings.opencode_api_key = "oc_sk_TEST_KEY"

    captured: dict = {}

    async def fake_exec(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return FakeProc()

    with patch.object(asyncio, "create_subprocess_exec", fake_exec):
        result = await backend.run_command(Path("."), "echo hello")

    assert result.ok, result
    assert captured["args"][:2] == ("opencode", "run"), captured["args"]
    env = captured["kwargs"]["env"]
    assert env["OPENCODE_API_KEY"] == "oc_sk_TEST_KEY", "key must reach the CLI"
    assert env["OPENCODE_ZEN_API_KEY"] == "oc_sk_TEST_KEY", "Zen alias expected"
    assert "echo hello" in captured["args"][2], "the approved command is the prompt"
    print("EXECUTION BACKEND TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())
