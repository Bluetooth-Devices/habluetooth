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
  hacli.py SCRATCH raw ADDRESS               each scanner's last raw packet and its age

The server is http://127.0.0.1:8123 unless HA_URL is set. A failed request, a
flow that does not create an entry, or a lookup that matches nothing exits
non-zero.
"""

from __future__ import annotations

import ast
import asyncio
import math
import os
import secrets
import sys
from pathlib import Path
from typing import Any

import aiohttp

URL = os.environ.get("HA_URL", "http://127.0.0.1:8123")
# A stalled Home Assistant becomes an error exit, not a silent hang.
TIMEOUT_SECONDS = 30


class HaError(RuntimeError):
    """A request to Home Assistant failed."""


async def _checked(resp: aiohttp.ClientResponse) -> Any:
    """Return the JSON body of ``resp``, or raise with Home Assistant's message."""
    if resp.status >= 300:
        body = (await resp.text())[:200]
        err = f"{resp.method} {resp.url.path}: {resp.status} {body}"
        raise HaError(err)
    try:
        return await resp.json()
    except ValueError as exc:  # includes JSONDecodeError
        err = f"{resp.method} {resp.url.path}: not JSON: {exc}"
        raise HaError(err) from exc


async def _onboard(session: aiohttp.ClientSession, scratch: Path) -> None:
    client_id = f"{URL}/"
    async with session.post(
        f"{URL}/api/onboarding/users",
        json={
            "client_id": client_id,
            "name": "test",
            "username": "test",
            "password": secrets.token_hex(12),
            "language": "en",
        },
    ) as resp:
        code = (await _checked(resp))["auth_code"]
    async with session.post(
        f"{URL}/auth/token",
        data={"grant_type": "authorization_code", "code": code, "client_id": client_id},
    ) as resp:
        token = (await _checked(resp))["access_token"]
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
    if not isinstance(long_lived, str) or not long_lived:
        err = f"no long-lived token: {long_lived!r}"
        raise HaError(err)
    token_file = scratch / "token"
    token_file.touch(mode=0o600)
    token_file.chmod(0o600)
    token_file.write_text(long_lived)
    for step, body in (
        ("core_config", {}),
        ("analytics", {}),
        ("integration", {"client_id": client_id, "redirect_uri": f"{client_id}?x=1"}),
    ):
        async with session.post(
            f"{URL}/api/onboarding/{step}", headers=headers, json=body
        ) as resp:
            await _checked(resp)
    print("onboarded; token in", scratch / "token")


async def _ws(session: aiohttp.ClientSession, token: str, msg: dict[str, Any]) -> Any:
    """Send one websocket command and return its result, or raise on failure."""
    async with session.ws_connect(
        f"{URL}/api/websocket", receive_timeout=TIMEOUT_SECONDS
    ) as ws:
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": token})
        if (auth := await ws.receive_json()).get("type") != "auth_ok":
            err = f"websocket auth failed: {auth.get('message')}"
            raise HaError(err)
        await ws.send_json({"id": 1, **msg})
        while True:
            reply = await ws.receive_json()
            if reply.get("id") == 1:
                if not reply.get("success"):
                    err = f"{msg['type']} failed: {reply.get('error')}"
                    raise HaError(err)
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
        result: dict[str, Any] = await _checked(resp)
    return result


# Scanner source, raw bytes (None when the entry holds no bytes), age in seconds.
Packet = tuple[str, bytes | None, float]


def _age(value: Any) -> float:
    """Return a packet age in seconds; a missing or odd one counts as stale."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return math.inf


async def scanner_packets(
    session: aiohttp.ClientSession, headers: dict[str, str]
) -> dict[str, list[Packet]]:
    """
    Return each scanner's last raw packet and its age, by address, from diagnostics.

    Raises ``HaError`` when there is no Bluetooth entry or diagnostics have no
    raw packets at all, so a missing address means no scanner heard the device.
    An entry that holds no bytes is kept with ``None`` as its packet, so it
    shows up for its scanner instead of looking unheard. One diagnostics
    request covers every device.
    """
    async with session.get(
        f"{URL}/api/config/config_entries/entry", headers=headers
    ) as resp:
        entries = [
            e["entry_id"] for e in await _checked(resp) if e["domain"] == "bluetooth"
        ]
    if not entries:
        err = "no bluetooth config entry: add a proxy first"
        raise HaError(err)
    # Every Bluetooth entry's diagnostics list all scanners; one is enough.
    async with session.get(
        f"{URL}/api/diagnostics/config_entry/{entries[0]}", headers=headers
    ) as resp:
        diag = await _checked(resp)
    try:
        scanners = diag["data"]["manager"]["scanners"]
    except (KeyError, TypeError) as exc:
        err = f"diagnostics have no data.manager.scanners: {exc!r}"
        raise HaError(err) from exc
    if not any("raw_advertisement_data" in scanner for scanner in scanners):
        err = "diagnostics have no raw_advertisement_data for any scanner"
        raise HaError(err)
    if not any("time_since_last_device_detection" in s for s in scanners):
        # Without it every packet would look stale, pointing at the radio.
        err = "diagnostics have no time_since_last_device_detection for any scanner"
        raise HaError(err)
    packets: dict[str, list[Packet]] = {}
    skipped = 0
    for scanner in scanners:
        ages = scanner.get("time_since_last_device_detection", {})
        for address, raw in scanner.get("raw_advertisement_data", {}).items():
            try:
                packet = (
                    ast.literal_eval(raw["repr"]) if isinstance(raw, dict) else None
                )
            except (KeyError, SyntaxError, ValueError):
                packet = None
            if not isinstance(packet, bytes):
                skipped += 1
                packet = None
            packets.setdefault(address.upper(), []).append(
                (
                    scanner.get("source", "?"),
                    packet,
                    # No age is treated as stale, never as fresh.
                    _age(ages.get(address)),
                )
            )
    if skipped and all(p[1] is None for found in packets.values() for p in found):
        err = f"none of {skipped} raw_advertisement_data entries hold bytes"
        raise HaError(err)
    return packets


async def main(argv: list[str]) -> None:
    scratch, cmd, args = Path(argv[1]), argv[2], argv[3:]
    timeout = aiohttp.ClientTimeout(total=TIMEOUT_SECONDS)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        if cmd == "onboard":
            await _onboard(session, scratch)
            return
        token = (scratch / "token").read_text().strip()
        headers = {"Authorization": f"Bearer {token}"}
        if cmd == "entries":
            async with session.get(
                f"{URL}/api/config/config_entries/entry", headers=headers
            ) as resp:
                for entry in await _checked(resp):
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
            if not args:
                sys.exit("confirm needs at least one FLOW_ID (see flows)")
            failed = []
            for flow_id in args:
                result = await _flow(session, headers, flow_id, {})
                print(flow_id, result.get("type"), result.get("title"))
                if result.get("type") != "create_entry":
                    failed.append(flow_id)
                    print("  not created:", result.get("errors") or result)
            if failed:
                sys.exit(f"not created: {' '.join(failed)}")
        elif cmd == "esphome":
            async with session.post(
                f"{URL}/api/config/config_entries/flow",
                headers=headers,
                json={"handler": "esphome"},
            ) as resp:
                flow_id = (await _checked(resp))["flow_id"]
            result = await _flow(
                session, headers, flow_id, {"host": args[0], "port": 6053}
            )
            if result.get("step_id") == "encryption_key":
                if len(args) < 2:
                    sys.exit("the device is encrypted: pass its API key")
                result = await _flow(session, headers, flow_id, {"noise_psk": args[1]})
            if result.get("type") != "create_entry":
                # A bad key, cannot_connect or already_configured is an HTTP 200.
                sys.exit(
                    f"not added: {result.get('step_id') or result.get('reason')} "
                    f"{result.get('errors') or ''}"
                )
            print("added", result.get("title"))
        elif cmd == "delete":
            async with session.delete(
                f"{URL}/api/config/config_entries/entry/{args[0]}", headers=headers
            ) as resp:
                print(await _checked(resp))
        elif cmd == "states":
            async with session.get(f"{URL}/api/states", headers=headers) as resp:
                matches = [
                    s
                    for s in await _checked(resp)
                    if s["entity_id"].startswith(args[0])
                ]
            if not matches:
                sys.exit(f"no entity starts with {args[0]}")
            for state in matches:
                print(state["entity_id"], state["state"], state["last_updated"])
        elif cmd == "raw":
            packets = await scanner_packets(session, headers)
            address = args[0].upper()
            if not (found := packets.get(address)):
                sys.exit(f"no scanner has a packet for {address}")
            for source, raw, age in found:
                when = f"{age:.0f}s ago" if math.isfinite(age) else "age unknown"
                print(source, when, raw.hex() if raw is not None else "not bytes")
            if all(raw is None for _, raw, _ in found):
                sys.exit(f"no scanner holds packet bytes for {address}")
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        asyncio.run(main(sys.argv))
    except (HaError, aiohttp.ClientError, TimeoutError) as err:
        sys.exit(f"error: {err}")
