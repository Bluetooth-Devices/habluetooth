"""
Compare company-ID readings in raw packets with Home Assistant entities.

Usage (run with the Home Assistant venv's python):
  watch_company_id.py SCRATCH [--source SOURCE] ADDRESS=ENTITY_PREFIX ...

For devices that put their reading in the 16-bit company ID (ThermoPro,
Inkbird, SensorPush), a reading that returns to an earlier value is the case
merging gets wrong. Every 5 s this reads the scanner's last raw packet from the
Bluetooth diagnostics (updated on every packet, even one the manager drops)
and the entity states, and prints one line per event:

  WATCHING  the first packet decoded for a device, with the scanner it came from
  NEW       a company ID not seen before
  RETURN    a company ID seen earlier, not the previous one, with the same
            payload as then: the merged entry already holds it, which is the
            case merging gets wrong
  REVISIT   a company ID seen earlier with a different payload: an ordinary
            value change
  MISMATCH  the entity has disagreed with the packet for over 15 s
  RESYNC    the entity agrees again after a MISMATCH
  NOTFOUND  no scanner (or not SOURCE) has a packet for the device
  UNDECODED the packet has no manufacturer data in the expected layout
  ERROR     a request failed; the watcher keeps going

NOTFOUND, UNDECODED and multi-scanner warnings print when they change, so a
quiet log means the devices are heard and agree. Without --source the watcher
uses the first scanner diagnostics list and warns when more than one hears a
device; pass the proxy's source (the address in the WATCHING line) to pin it.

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
from hacli import URL, HaError, _checked, scanner_raw

MISMATCH_SECONDS = 15
POLL_SECONDS = 5


def decode(raw: bytes) -> tuple[int, bytes, float, int] | None:
    """Return company ID, payload, temperature and humidity of a ThermoPro packet."""
    i = 0
    while i + 1 < len(raw) and raw[i]:
        length, ad_type = raw[i], raw[i + 1]
        data = raw[i + 2 : i + 1 + length]
        if ad_type == 0xFF and len(data) >= 4:
            company_id = int.from_bytes(data[:2], "little")
            temp = int.from_bytes(data[1:3], "little", signed=True) / 10
            return company_id, bytes(data[2:]), temp, data[3]
        i += 1 + length
    return None


def _agrees(ent_t: str | None, ent_h: str | None, temp: float, humidity: int) -> bool:
    """Return whether the entity states match the packet."""
    try:
        return (
            ent_t is not None
            and ent_h is not None
            and abs(float(ent_t) - temp) < 0.05
            and abs(float(ent_h) - humidity) < 0.5
        )
    except ValueError:  # unavailable or unknown
        return False


class Watcher:
    """Track each device's company IDs and how its entities follow them."""

    def __init__(self, devices: dict[str, str], source: str | None) -> None:
        self.devices = {address.upper(): prefix for address, prefix in devices.items()}
        self.source = source
        self.last: dict[str, int] = {}
        self.payloads: dict[str, dict[int, bytes]] = {a: {} for a in self.devices}
        self.behind: dict[str, tuple[float, bool]] = {}
        self.status: dict[str, str] = {}

    def _status(self, now: str, address: str, status: str) -> None:
        """Print ``status`` for ``address`` only when it changes."""
        if self.status.get(address) != status:
            self.status[address] = status
            print(f"{now} {status}", flush=True)

    async def poll(
        self, session: aiohttp.ClientSession, headers: dict[str, str]
    ) -> None:
        """Read the states and each device's packet once, and print what changed."""
        async with session.get(f"{URL}/api/states") as resp:
            states = {s["entity_id"]: s["state"] for s in await _checked(resp)}
        now = time.strftime("%H:%M:%S")
        for address, prefix in self.devices.items():
            raws = await scanner_raw(session, headers, address)
            if self.source:
                raws = [r for r in raws if r[0].upper() == self.source.upper()]
            if not raws:
                where = f" from {self.source}" if self.source else ""
                self._status(now, address, f"NOTFOUND {prefix} no packet{where}")
                continue
            source, raw = raws[0]
            if not (decoded := decode(raw)):
                self._status(now, address, f"UNDECODED {prefix} {raw.hex()}")
                continue
            others = "" if len(raws) == 1 or self.source else f" (+{len(raws) - 1})"
            self._status(now, address, f"WATCHING {prefix} via {source}{others}")
            self._compare(now, address, prefix, decoded, states)

    def _compare(
        self,
        now: str,
        address: str,
        prefix: str,
        decoded: tuple[int, bytes, float, int],
        states: dict[str, str],
    ) -> None:
        company_id, payload, temp, humidity = decoded
        ent_t = states.get(f"{prefix}_temperature")
        ent_h = states.get(f"{prefix}_humidity")
        seen = self.payloads[address]
        if self.last.get(address) != company_id:
            if company_id not in seen:
                kind = "NEW"
            elif seen[company_id] == payload:
                kind = "RETURN"
            else:
                kind = "REVISIT"
            self.last[address] = company_id
            print(
                f"{now} {kind} {prefix} id=0x{company_id:04x} "
                f"raw={temp} {humidity}% entity={ent_t} {ent_h}%",
                flush=True,
            )
        seen[company_id] = payload
        if _agrees(ent_t, ent_h, temp, humidity):
            if address in self.behind:
                print(f"{now} RESYNC {prefix} entity={ent_t} {ent_h}%", flush=True)
            self.behind.pop(address, None)
            return
        since, reported = self.behind.setdefault(address, (time.monotonic(), False))
        if not reported and time.monotonic() - since > MISMATCH_SECONDS:
            self.behind[address] = (since, True)
            print(
                f"{now} MISMATCH {prefix} raw={temp} {humidity}% "
                f"entity={ent_t} {ent_h}%",
                flush=True,
            )


async def main(scratch: Path, devices: dict[str, str], source: str | None) -> None:
    headers = {"Authorization": f"Bearer {(scratch / 'token').read_text().strip()}"}
    watcher = Watcher(devices, source)
    last_error = None
    async with aiohttp.ClientSession(headers=headers) as session:
        while True:
            try:
                await watcher.poll(session, headers)
                last_error = None
            except (aiohttp.ClientError, HaError, KeyError, ValueError) as err:
                # Once per distinct error, so a monitor on the log is not flooded.
                if (error := f"{type(err).__name__}: {err}") != last_error:
                    print(f"ERROR {error}", flush=True)
                    last_error = error
            await asyncio.sleep(POLL_SECONDS)


if __name__ == "__main__":
    argv = sys.argv[1:]
    source = None
    if "--source" in argv:
        i = argv.index("--source")
        source = argv[i + 1]
        del argv[i : i + 2]
    if len(argv) < 2:
        sys.exit(__doc__)
    try:
        asyncio.run(
            main(Path(argv[0]), dict(a.split("=", 1) for a in argv[1:]), source)
        )
    except BaseException as err:
        # A background watcher that dies leaves a log that just stops.
        print(f"ERROR watcher stopped: {type(err).__name__}: {err}", flush=True)
        raise
