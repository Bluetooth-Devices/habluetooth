"""
Drive a throwaway Home Assistant for habluetooth tests.

Usage (run with the Home Assistant venv's python):
  hacli.py SCRATCH onboard                   create the user, save SCRATCH/token
  hacli.py SCRATCH entries                   list config entries
  hacli.py SCRATCH flows                     list discovered config flows
  hacli.py SCRATCH confirm FLOW_ID...        confirm discovery flows (no form fields)
  hacli.py SCRATCH esphome HOST [KEY]        add an ESPHome proxy, KEY if encrypted
  hacli.py SCRATCH delete ENTRY_ID           remove a config entry
  hacli.py SCRATCH states PREFIX             entity states whose id starts with PREFIX
  hacli.py SCRATCH raw ADDRESS               each scanner's last raw packet for ADDRESS

The server is http://127.0.0.1:8123 unless HA_URL is set.
"""

from __future__ import annotations

import ast
import asyncio
import os
import secrets
import sys
from pathlib import Path
from typing import Any

import aiohttp

URL = os.environ.get("HA_URL", "http://127.0.0.1:8123")


async def _onboard(session: aiohttp.ClientSession, scratch: Path) -> None:
    client_id = f"{URL}/"
    password = secrets.token_hex(12)
    async with session.post(
        f"{URL}/api/onboarding/users",
        json={
            "client_id": client_id,
            "name": "test",
            "username": "test",
            "password": password,
            "language": "en",
        },
    ) as resp:
        code = (await resp.json())["auth_code"]
    async with session.post(
        f"{URL}/auth/token",
        data={"grant_type": "authorization_code", "code": code, "client_id": client_id},
    ) as resp:
        token = (await resp.json())["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    # The access token above expires after 30 minutes; a watcher outlives it.
    long_lived = await _ws(
        session,
        token,
        {
            "type": "auth/long_lived_access_token",
            "client_name": "ha-test",
            "lifespan": 30,
        },
    )
    (scratch / "token").write_text(str(long_lived))
    for step in ("core_config", "analytics"):
        await session.post(f"{URL}/api/onboarding/{step}", headers=headers, json={})
    await session.post(
        f"{URL}/api/onboarding/integration",
        headers=headers,
        json={"client_id": client_id, "redirect_uri": f"{client_id}?auth_callback=1"},
    )
    print("onboarded; token in", scratch / "token")


async def _ws(session: aiohttp.ClientSession, token: str, msg: dict[str, Any]) -> Any:
    async with session.ws_connect(f"{URL}/api/websocket") as ws:
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": token})
        await ws.receive_json()
        await ws.send_json({"id": 1, **msg})
        while True:
            reply = await ws.receive_json()
            if reply.get("id") == 1:
                return reply.get("result")


async def _flow(
    session: aiohttp.ClientSession,
    headers: dict[str, str],
    flow_id: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    async with session.post(
        f"{URL}/api/config/config_entries/flow/{flow_id}", headers=headers, json=data
    ) as resp:
        return await resp.json()


async def main(argv: list[str]) -> None:
    scratch, cmd, args = Path(argv[1]), argv[2], argv[3:]
    async with aiohttp.ClientSession() as session:
        if cmd == "onboard":
            await _onboard(session, scratch)
            return
        token = (scratch / "token").read_text().strip()
        headers = {"Authorization": f"Bearer {token}"}
        if cmd == "entries":
            async with session.get(
                f"{URL}/api/config/config_entries/entry", headers=headers
            ) as resp:
                for entry in await resp.json():
                    print(
                        entry["entry_id"],
                        entry["domain"],
                        entry["title"],
                        entry["state"],
                    )
        elif cmd == "flows":
            for flow in await _ws(
                session, token, {"type": "config_entries/flow/progress"}
            ):
                ctx = flow["context"]
                print(flow["flow_id"], flow["handler"], ctx.get("title_placeholders"))
        elif cmd == "confirm":
            for flow_id in args:
                result = await _flow(session, headers, flow_id, {})
                print(
                    flow_id,
                    result.get("type"),
                    result.get("title"),
                    result.get("errors"),
                )
        elif cmd == "esphome":
            async with session.post(
                f"{URL}/api/config/config_entries/flow",
                headers=headers,
                json={"handler": "esphome"},
            ) as resp:
                flow_id = (await resp.json())["flow_id"]
            result = await _flow(
                session, headers, flow_id, {"host": args[0], "port": 6053}
            )
            if result.get("step_id") == "encryption_key":
                if len(args) < 2:
                    sys.exit("the device is encrypted: pass its API key")
                result = await _flow(session, headers, flow_id, {"noise_psk": args[1]})
            print(result.get("type"), result.get("title"), result.get("errors"))
        elif cmd == "delete":
            async with session.delete(
                f"{URL}/api/config/config_entries/entry/{args[0]}", headers=headers
            ) as resp:
                print(await resp.text())
        elif cmd == "states":
            async with session.get(f"{URL}/api/states", headers=headers) as resp:
                for state in await resp.json():
                    if state["entity_id"].startswith(args[0]):
                        print(state["entity_id"], state["state"], state["last_updated"])
        elif cmd == "raw":
            for scanner, raw in await scanner_raw(session, headers, args[0]):
                print(scanner, raw.hex())
        else:
            sys.exit(__doc__)


async def scanner_raw(
    session: aiohttp.ClientSession, headers: dict[str, str], address: str
) -> list[tuple[str, bytes]]:
    """Return each scanner's last raw packet for ``address``, from diagnostics."""
    async with session.get(
        f"{URL}/api/config/config_entries/entry", headers=headers
    ) as resp:
        entries = [
            e["entry_id"] for e in await resp.json() if e["domain"] == "bluetooth"
        ]
    found = []
    for entry_id in entries[:1]:
        async with session.get(
            f"{URL}/api/diagnostics/config_entry/{entry_id}", headers=headers
        ) as resp:
            diag = await resp.json()
        for scanner in diag["data"]["manager"]["scanners"]:
            raw = scanner.get("raw_advertisement_data", {}).get(address)
            if isinstance(raw, dict):
                found.append(
                    (scanner.get("source", "?"), ast.literal_eval(raw["repr"]))
                )
    return found


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv))
