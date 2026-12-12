"""
Compare company-ID readings in raw packets with Home Assistant entities.

Usage (run with the Home Assistant venv's python):
  watch_company_id.py SCRATCH ADDRESS=ENTITY_PREFIX [ADDRESS=ENTITY_PREFIX ...]

For devices that put their reading in the 16-bit company ID (ThermoPro,
Inkbird, SensorPush), a reading that returns to an earlier value is the case
merging gets wrong. Every 5 s this reads each scanner's last raw packet from
the Bluetooth diagnostics (updated on every packet, even one the manager
drops) and the entity states, and prints one line per event:

  NEW       a company ID not seen before
  RETURN    a company ID seen earlier, not the previous one, with the same
            payload as then: the merged entry already holds it, which is the
            case merging gets wrong
  REVISIT   a company ID seen earlier with a different payload: an ordinary
            value change
  MISMATCH  the entity has disagreed with the packet for over 15 s
  RESYNC    the entity agrees again after a MISMATCH

The decoder is ThermoPro's (TP35x, TP359, TP393): temperature is the signed
little-endian int16 at bytes 1-2 of company ID + payload, in tenths of a
degree, and humidity is byte 3. ENTITY_PREFIX is e.g. sensor.tp393_9376, so
sensor.tp393_9376_temperature and _humidity are compared.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).parent))
from hacli import URL, scanner_raw

MISMATCH_SECONDS = 15


def decode(raw: bytes) -> tuple[int, bytes, float, int] | None:
    """Return company ID, payload, temperature and humidity of a ThermoPro packet."""
    i = 0
    while i < len(raw) and raw[i]:
        length, ad_type = raw[i], raw[i + 1]
        data = raw[i + 2 : i + 1 + length]
        if ad_type == 0xFF and len(data) >= 4:
            company_id = int.from_bytes(data[:2], "little")
            temp = int.from_bytes(data[1:3], "little", signed=True) / 10
            return company_id, bytes(data[2:]), temp, data[3]
        i += 1 + length
    return None


async def main(scratch: Path, devices: dict[str, str]) -> None:
    headers = {"Authorization": f"Bearer {(scratch / 'token').read_text().strip()}"}
    last: dict[str, int] = {}
    payloads: dict[str, dict[int, bytes]] = {address: {} for address in devices}
    behind: dict[str, tuple[float, bool]] = {}
    async with aiohttp.ClientSession(headers=headers) as session:
        while True:
            try:
                async with session.get(f"{URL}/api/states") as resp:
                    states = {s["entity_id"]: s["state"] for s in await resp.json()}
                now = time.strftime("%H:%M:%S")
                for address, prefix in devices.items():
                    raws = await scanner_raw(session, headers, address)
                    if not raws or not (decoded := decode(raws[0][1])):
                        continue
                    company_id, payload, temp, humidity = decoded
                    ent_t = states.get(f"{prefix}_temperature")
                    ent_h = states.get(f"{prefix}_humidity")
                    seen = payloads[address]
                    if last.get(address) != company_id:
                        if company_id not in seen:
                            kind = "NEW"
                        elif seen[company_id] == payload:
                            kind = "RETURN"
                        else:
                            kind = "REVISIT"
                        last[address] = company_id
                        print(
                            f"{now} {kind} {prefix} id=0x{company_id:04x} "
                            f"raw={temp} {humidity}% entity={ent_t} {ent_h}%",
                            flush=True,
                        )
                    seen[company_id] = payload
                    try:
                        agrees = (
                            ent_t is not None
                            and abs(float(ent_t) - temp) < 0.05
                            and ent_h == str(humidity)
                        )
                    except ValueError:  # unavailable or unknown
                        agrees = False
                    if agrees:
                        if address in behind:
                            print(
                                f"{now} RESYNC {prefix} entity={ent_t} {ent_h}%",
                                flush=True,
                            )
                        behind.pop(address, None)
                        continue
                    since, reported = behind.setdefault(
                        address, (time.monotonic(), False)
                    )
                    if not reported and time.monotonic() - since > MISMATCH_SECONDS:
                        behind[address] = (since, True)
                        print(
                            f"{now} MISMATCH {prefix} raw={temp} {humidity}% "
                            f"entity={ent_t} {ent_h}%",
                            flush=True,
                        )
            except (aiohttp.ClientError, KeyError, ValueError) as err:
                print(f"ERROR {type(err).__name__}: {err}", flush=True)
            await asyncio.sleep(5)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    asyncio.run(
        main(Path(sys.argv[1]), dict(arg.split("=", 1) for arg in sys.argv[2:]))
    )
