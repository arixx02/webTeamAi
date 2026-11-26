"""WebSocket bus contract test — verifies /ws hello + event delivery.

Run:  .venv\\Scripts\\python tests\\test_ws.py   (backend must be running on :8000)
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import websockets  # noqa: E402

WS_URL = "ws://127.0.0.1:8000/ws"
API = "http://127.0.0.1:8000"


async def main() -> None:
    async with websockets.connect(WS_URL) as ws:
        hello = json.loads(await ws.recv())
        assert hello["type"] == "hello" and hello["data"]["ok"] is True, hello
        print("hello OK")

        # PUT /api/settings publishes settings_changed on the bus
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.put(
                f"{API}/api/settings",
                json={"key": "ws_test_key", "value": "ws-test-value"},
            )
            assert r.status_code == 200, r.text

        event = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        assert event["type"] == "settings_changed", event
        assert event["data"]["key"] == "ws_test_key", event
        print("settings_changed event OK:", event["data"])

        # cleanup the test key
        async with httpx.AsyncClient(timeout=10) as client:
            await client.put(f"{API}/api/settings", json={"key": "ws_test_key", "value": None})

    print("WS TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())
