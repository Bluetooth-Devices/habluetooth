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
  NEW       a company ID not seen before (event lines end in "unsettled"
            when the packet arrived after the states were read; such a line
            is not evidence either way)
  RETURN    a company ID seen earlier, not the previous one, with the same
            payload as then: the merged entry already holds it, which is the
            case merging gets wrong
  REVISIT   a company ID seen earlier with a different payload: an ordinary
            value change
  UPDATE    the same company ID with a new payload (humidity or battery)
  MISMATCH  the entity has disagreed with settled packets for over 15 s,
            even if the reading kept changing; it stays open until RESYNC
  RESYNC    the entity agrees again after a MISMATCH
  NOTFOUND  no scanner (or not SOURCE) has a packet for the device
  UNDECODED the packet has no manufacturer data in the expected layout
  UNPARSED  the scanner's diagnostics entry for the device holds no bytes
  UNSETTLED the packet changed during each of the last 6 polls or more, so
            the device has not been compared for 30 s; WATCHING again marks
            the return to compared samples
  NOENTITY  the _temperature or _humidity entity does not exist (check the
            ENTITY_PREFIX); the device is not compared
  STALE     the scanner's last packet for the device is over 60 s old (or has
            no age); the device is not compared until packets resume
  ERROR     a request failed; the watcher keeps going and repeats the line
            every 5 minutes while it keeps failing
  RECOVERED a poll succeeded after an ERROR

WATCHING, NOTFOUND, UNDECODED, UNPARSED, NOENTITY, STALE and UNSETTLED are
statuses: each prints when a device's status changes (and again after an
ERROR), so a quiet log means the devices are heard and agree. Packets are read
before and after the states, and a device whose packet changed in between is
not compared that time, so a packet arriving mid-poll cannot add up to a false
MISMATCH.

Without --source the watcher uses the first scanner diagnostics list and shows
in the WATCHING line when more than one hears a device; pass the proxy's source
(the address in the WATCHING line) to pin it.

The decoder is ThermoPro's (TP35x, TP359, TP393): temperature is the signed
little-endian int16 at bytes 1-2 of company ID + payload, in tenths of a
degree, and humidity is byte 3. ENTITY_PREFIX is e.g. sensor.tp393_xxxx, so
sensor.tp393_xxxx_temperature and _humidity are compared.
"""

from __future__ import annotations

import asyncio
import math
import sys
import time
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).parent))
from hacli import URL, HaError, Packet, _checked, scanner_packets

MISMATCH_SECONDS = 15
STALE_SECONDS = 60
UNSETTLED_POLLS = 6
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
        self.source = source.upper() if source else None
        self.last: dict[str, tuple[int, bytes]] = {}
        self.payloads: dict[str, dict[int, bytes]] = {a: {} for a in self.devices}
        # address -> (first settled disagreement, MISMATCH printed)
        self.behind: dict[str, tuple[float, bool]] = {}
        self.status: dict[str, str] = {}
        self.unsettled: dict[str, int] = {}

    def _status(self, now: str, address: str, status: str) -> None:
        """Print ``status`` for ``address`` only when it changes."""
        if self.status.get(address) != status:
            self.status[address] = status
            print(f"{now} {status}", flush=True)

    def _pick(self, packets: dict[str, list[Packet]], address: str) -> list[Packet]:
        """Return the device's packets, from SOURCE only if set, parsed ones first."""
        found = packets.get(address, [])
        if self.source:
            found = [p for p in found if p[0].upper() == self.source]
        # Parsed packets first, freshest first, so one scanner's stale entry
        # does not hide another that hears the device now.
        return sorted(found, key=lambda p: (p[1] is None, p[2]))

    def outage(self) -> None:
        """
        Forget per-poll state after a failed poll.

        Statuses print again once polls succeed, and timers for MISMATCHes not
        printed yet start over, so the gap does not count as disagreement.
        """
        self.status.clear()
        self.unsettled.clear()
        for address, (_, reported) in list(self.behind.items()):
            if not reported:
                del self.behind[address]

    def _skip(self, now: str, address: str, status: str) -> None:
        """
        Print ``status`` for a device that cannot be compared this poll.

        The grace period starts over when packets resume. A MISMATCH already
        printed stays pending, so its RESYNC still prints.
        """
        self._status(now, address, status)
        self.unsettled.pop(address, None)
        if address in self.behind and not self.behind[address][1]:
            del self.behind[address]

    async def poll(
        self, session: aiohttp.ClientSession, headers: dict[str, str]
    ) -> None:
        """
        Read packets, then states, then packets again, and print what changed.

        A device whose packet changed between the two reads is not compared
        this time: its entity may not have been updated yet when the states
        were read.
        """
        before = await scanner_packets(session, headers)
        async with session.get(f"{URL}/api/states") as resp:
            try:
                states = {s["entity_id"]: s["state"] for s in await _checked(resp)}
            except (KeyError, TypeError) as exc:
                err = f"unexpected /api/states reply: {exc!r}"
                raise HaError(err) from exc
        after = await scanner_packets(session, headers)
        now = time.strftime("%H:%M:%S")
        for address, prefix in self.devices.items():
            if not (found := self._pick(after, address)):
                where = f" from {self.source}" if self.source else ""
                self._skip(now, address, f"NOTFOUND {prefix} no packet{where}")
                continue
            source, raw, age = found[0]
            if raw is None:
                self._skip(now, address, f"UNPARSED {prefix} {source} holds no bytes")
                continue
            if not (decoded := decode(raw)):
                self._skip(now, address, f"UNDECODED {prefix} {raw.hex()}")
                continue
            if age > STALE_SECONDS:
                # A reception gap, not a merge bug: the entity may be unavailable.
                why = "for over 60 s" if math.isfinite(age) else "age unknown"
                self._skip(now, address, f"STALE {prefix} no packet {why}")
                continue
            missing = [
                f"{prefix}_{kind}"
                for kind in ("temperature", "humidity")
                if f"{prefix}_{kind}" not in states
            ]
            if missing:
                # A typo in the prefix, not a regression: never a MISMATCH.
                self._skip(now, address, f"NOENTITY {' '.join(missing)}")
                continue
            settled = any(p[:2] == (source, raw) for p in self._pick(before, address))
            self._event(now, address, prefix, decoded, states, settled)
            unsettled = 0 if settled else self.unsettled.get(address, 0) + 1
            self.unsettled[address] = unsettled
            if unsettled >= UNSETTLED_POLLS:
                # A status, so it shows again after an ERROR and WATCHING
                # marks the return to settled samples.
                self._status(
                    now,
                    address,
                    f"UNSETTLED {prefix} packet changed during every poll "
                    f"for {UNSETTLED_POLLS * POLL_SECONDS} s or more: not compared",
                )
            else:
                many = len(found) > 1 and not self.source
                others = f" (+{len(found) - 1})" if many else ""
                self._status(now, address, f"WATCHING {prefix} via {source}{others}")
            self._compare(now, address, prefix, decoded, states, settled)

    def _event(
        self,
        now: str,
        address: str,
        prefix: str,
        decoded: tuple[int, bytes, float, int],
        states: dict[str, str],
        settled: bool,
    ) -> None:
        company_id, payload, temp, humidity = decoded
        seen = self.payloads[address]
        previous = self.last.get(address)
        if previous is None or previous[0] != company_id:
            if company_id not in seen:
                kind = "NEW"
            elif seen[company_id] == payload:
                kind = "RETURN"
            else:
                kind = "REVISIT"
        elif previous[1] != payload:
            kind = "UPDATE"  # same company ID, new humidity or battery
        else:
            kind = None
        if settled:
            # An unsettled sample is not recorded, so the same packet gives
            # its event again, as evidence, once it settles.
            self.last[address] = (company_id, payload)
            seen[company_id] = payload
        if kind:
            print(
                f"{now} {kind} {prefix} id=0x{company_id:04x} "
                f"raw={temp} {humidity}% "
                f"entity={states.get(f'{prefix}_temperature')} "
                f"{states.get(f'{prefix}_humidity')}%"
                # The packet arrived after the states were read: not evidence.
                + ("" if settled else " (unsettled: entity read first)"),
                flush=True,
            )

    def _compare(
        self,
        now: str,
        address: str,
        prefix: str,
        decoded: tuple[int, bytes, float, int],
        states: dict[str, str],
        settled: bool,
    ) -> None:
        _, _, temp, humidity = decoded
        ent_t = states.get(f"{prefix}_temperature")
        ent_h = states.get(f"{prefix}_humidity")
        if not settled:
            # Not evidence either way: it neither resyncs nor starts a timer.
            return
        if _agrees(ent_t, ent_h, temp, humidity):
            if address in self.behind:
                if self.behind[address][1]:
                    print(f"{now} RESYNC {prefix} entity={ent_t} {ent_h}%", flush=True)
                del self.behind[address]
            return
        # Timed from the first disagreement on a settled sample, across new
        # readings, so an entity stuck while the reading keeps changing is
        # still caught; a printed MISMATCH stays open until RESYNC.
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
    last_error, last_printed = None, 0.0
    # A stalled Home Assistant becomes an ERROR line, not a silent hang.
    timeout = aiohttp.ClientTimeout(total=3 * POLL_SECONDS)
    async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
        while True:
            try:
                await watcher.poll(session, headers)
                if last_error:
                    print(f"{time.strftime('%H:%M:%S')} RECOVERED", flush=True)
                    last_error = None
            # Only request failures: a bug in the watcher's own logic stops it
            # with a traceback instead of passing for a Home Assistant outage.
            except (aiohttp.ClientError, HaError, TimeoutError) as err:
                # Each new error at once and a repeat every few minutes, so the
                # log is not flooded but a failing watcher never goes quiet.
                error = f"{type(err).__name__}: {err}"
                if error != last_error or time.monotonic() - last_printed > 300:
                    print(f"{time.strftime('%H:%M:%S')} ERROR {error}", flush=True)
                    last_error, last_printed = error, time.monotonic()
                watcher.outage()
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
    devices: dict[str, str] = {}
    for arg in argv[1:]:
        address, sep, prefix = arg.partition("=")
        if not sep or not prefix:
            sys.exit(f"expected ADDRESS=ENTITY_PREFIX, got {arg}")
        if (address := address.upper()) in devices:
            sys.exit(f"{address} given twice")
        devices[address] = prefix
    try:
        asyncio.run(main(Path(argv[0]), devices, source))
    except BaseException as err:
        # A background watcher that dies leaves a log that just stops.
        print(f"ERROR watcher stopped: {type(err).__name__}: {err}", flush=True)
        raise
