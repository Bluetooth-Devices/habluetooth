"""
Local scanner driven entirely by the BlueZ management socket.

EXPERIMENTAL: this module and its public names (``HaScannerMgmt`` and
``create_local_scanner``) are a work in progress. The API is not stable and is
likely to change or be renamed; nothing in Home Assistant selects this scanner
yet, so do not depend on it.

``HaScannerMgmt`` is the DBus-free counterpart to :class:`HaScanner`: it drives
discovery through the kernel management socket (active discovery or a passive
advertisement monitor) and routes connections through :class:`HaMgmtClient`
over a raw L2CAP ATT channel. Advertisements arrive via the shared mgmt side
channel, which the manager points at this scanner once it is registered (keyed
by ``adapter_idx``), so the hot advert path is inherited unchanged from
:class:`BaseHaScanner`.

Connection slots are tracked here rather than in ``BleakSlotManager``: that
manager counts connections by BlueZ DBus path, which an L2CAP connection never
creates, so it cannot see mgmt connections. This scanner keeps its own set of
live peer addresses and gates ``can_connect`` against the configured slot count
(read from the slot manager purely as the limit).

``create_local_scanner`` is the factory Home Assistant will call instead of
constructing a scanner directly; it returns this scanner when mgmt discovery is
available and falls back to the bleak-backed :class:`HaScanner` otherwise. Home
Assistant is not wired to the factory yet, so nothing selects this scanner in
production.
"""

from __future__ import annotations

import asyncio
import logging
from functools import partial
from typing import TYPE_CHECKING, cast

from bleak_retry_connector import Allocations
from bluetooth_adapters import DEFAULT_ADDRESS

from .base_scanner import BaseHaScanner
from .central_manager import get_manager
from .channels.l2cap import can_use_l2cap
from .client_mgmt import HaMgmtClient, MgmtClientData
from .models import BluetoothScanningMode, HaBluetoothConnector
from .scanner_bleak import IS_LINUX, HaScanner, ScannerStartError, _resolve_radio_mode

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Iterable
    from typing import Any

    from bleak.backends.client import BaseBleakClient
    from bleak.backends.device import BLEDevice
    from bleak.backends.scanner import AdvertisementData

    from .channels.bluez import LongTermKey, MGMTBluetoothCtl
    from .const import CALLBACK_TYPE

_LOGGER = logging.getLogger(__name__)


class _MgmtClientFactory(partial):  # type: ignore[type-arg]
    """A functools.partial that binds per-connection data into HaMgmtClient."""


# The connect path derives the backend id from
# ``type(scanner.connector.client).__name__`` (wrappers.py); a bare partial
# reads as the generic "partial", so name this factory after the client it
# builds for clear connect diagnostics.
_MgmtClientFactory.__name__ = "HaMgmtClient"
_MgmtClientFactory.__qualname__ = "HaMgmtClient"


class HaScannerMgmt(BaseHaScanner):
    """A local scanner that discovers and connects over the BlueZ mgmt socket."""

    def __init__(self, mode: BluetoothScanningMode, adapter: str, address: str) -> None:
        """Set up the scanner and wire connections to the mgmt GATT client."""
        if address == DEFAULT_ADDRESS:
            # The L2CAP connect path binds to this address to pin connections to
            # the discovering adapter; without a real BD_ADDR it would bind to
            # BDADDR_ANY and route through the wrong radio. Fail fast rather than
            # mis-route (the factory already guards against this).
            msg = "HaScannerMgmt requires a real adapter address, not DEFAULT_ADDRESS"
            raise ValueError(msg)
        self.mac_address = address
        source = address
        # Per-adapter bond store; survives the per-connection client instances so
        # a reconnect can restore captured keys. Keyed by (address, central, ediv)
        # so a peer can hold more than one LTK without later events clobbering it.
        self._long_term_keys: dict[tuple[str, bool, int], LongTermKey] = {}
        suffix = adapter.removeprefix("hci")
        adapter_idx = (
            int(suffix) if adapter.startswith("hci") and suffix.isdigit() else None
        )
        connector = HaBluetoothConnector(
            # partial-bind the per-connection data; the wrapper calls
            # connector.client(device, ...) like any backend class.
            client=cast(
                "type[BaseBleakClient]",
                _MgmtClientFactory(
                    HaMgmtClient,
                    client_data=MgmtClientData(
                        adapter_address=address,
                        scanner=self,
                        register_connection=self._register_connection,
                        unregister_connection=self._unregister_connection,
                        adapter_idx=adapter_idx,
                        mgmt=get_manager().get_bluez_mgmt_ctl(),
                        get_long_term_keys=self.export_long_term_keys,
                        add_long_term_key=self._store_long_term_key,
                        forget_long_term_keys=self._forget_long_term_keys,
                    ),
                ),
            ),
            source=source,
            can_connect=self._can_connect,
        )
        super().__init__(source, adapter, connector=connector, requested_mode=mode)
        self.connectable = True
        self.scanning = False
        self._start_stop_lock = asyncio.Lock()
        # Whether discovery is meant to be running. A watchdog restart can be
        # queued on the start/stop lock just before a stop takes it; without this
        # the restart would run after the stop and resurrect discovery, so the
        # restart consults it before re-issuing the command.
        self._started = False
        # Set when the kernel ends a discovery window while the start/stop
        # lock is held, so a start in flight can open the next window.
        self._discovery_window_ended = False
        self._monitor_handle: int | None = None
        self._connections: set[str] = set()
        self._background_tasks: set[asyncio.Task[Any]] = set()
        # Fired when the bond store changes so the owner can persist it; the
        # store itself is in memory (this scanner is a library object and does
        # no disk I/O).
        self._long_term_keys_changed: Callable[[], None] | None = None

    # -- lifecycle ---------------------------------------------------------
    def async_setup(self) -> CALLBACK_TYPE:
        """Set up the scanner and return the teardown callback."""
        super().async_setup()
        return self._unsetup

    def _unsetup(self) -> None:
        """Tear down the expiry timer and the watchdog."""
        super()._unsetup()
        self._started = False
        self._async_stop_scanner_watchdog()
        # Cancel any in-flight restart so it cannot re-issue discovery after
        # teardown; the done callback drops each task from the set.
        for task in self._background_tasks:
            task.cancel()

    async def async_start(self) -> None:
        """Start mgmt discovery for this adapter."""
        async with self._start_stop_lock:
            await self._async_start()

    async def _async_start(self) -> None:
        """Issue the discovery/monitor command and arm the watchdog."""
        idx = self.adapter_idx
        mgmt = get_manager().get_bluez_mgmt_ctl()
        if idx is None or mgmt is None or not mgmt.can_discover:
            msg = f"{self.name}: mgmt discovery is not available"
            raise ScannerStartError(msg)
        mode = _resolve_radio_mode(self.requested_mode or BluetoothScanningMode.PASSIVE)
        if mode is BluetoothScanningMode.ACTIVE:
            if not await self._async_start_discovery_window(mgmt, idx):
                msg = f"{self.name}: failed to start mgmt discovery"
                raise ScannerStartError(msg)
        else:
            handle = await mgmt.add_adv_pattern_monitor(idx)
            if handle is None:
                msg = f"{self.name}: failed to add advertisement monitor"
                raise ScannerStartError(msg)
            self._monitor_handle = handle
        # Use the setter so mode-change subscribers are notified, matching
        # HaScanner.
        self.set_current_mode(mode)
        self.scanning = True
        self._started = True
        self._async_setup_scanner_watchdog()
        self._on_start_success()

    async def async_stop(self) -> None:
        """Stop mgmt discovery and the watchdog."""
        async with self._start_stop_lock:
            self._started = False
            self._async_stop_scanner_watchdog()
            await self._async_stop_discovery()
            self.scanning = False

    async def _async_stop_discovery(self) -> None:
        """Stop the active discovery or remove the passive monitor."""
        idx = self.adapter_idx
        mgmt = get_manager().get_bluez_mgmt_ctl()
        if idx is None or mgmt is None:
            # The controller went away with discovery possibly still running in
            # the kernel; log so the orphaned state is observable.
            _LOGGER.debug(
                "%s: cannot stop discovery, mgmt controller unavailable", self.name
            )
            return
        if self._monitor_handle is not None:
            if await mgmt.remove_adv_monitor(idx, self._monitor_handle):
                self._monitor_handle = None
            else:
                # Keep the handle so a later stop can retry rather than leak it.
                _LOGGER.warning(
                    "%s: failed to remove advertisement monitor %s",
                    self.name,
                    self._monitor_handle,
                )
        elif not await mgmt.stop_discovery(idx):
            _LOGGER.warning("%s: failed to stop mgmt discovery", self.name)

    def _async_on_discovering(self, discovering: bool) -> None:
        """
        Start the next discovery window when the kernel ends one.

        mgmt Start Discovery runs a single LE window (about 10 s), then the
        kernel stops discovery and sends MGMT_EV_DISCOVERING. bluetoothd starts
        discovery again at that point; without this, active scanning stayed
        off until the watchdog restarted it about two minutes later.
        """
        if self._start_stop_lock.locked():
            # A start, stop or restart is in flight. Remember a window end so
            # a start in flight opens the next window once it returns; a stop
            # clears _started, so nothing is resumed after it.
            self._discovery_window_ended = not discovering
            return
        if (
            discovering
            or not self._started
            or self.current_mode is not BluetoothScanningMode.ACTIVE
        ):
            return
        self.scanning = False
        self._create_background_task(self._async_resume_discovery())

    async def _async_start_discovery_window(
        self, mgmt: MGMTBluetoothCtl, idx: int
    ) -> bool:
        """Start discovery, and the next window if this one already ended."""
        self._discovery_window_ended = False
        # start_discovery counts BUSY (already running) as started, and a
        # window that was already running can end before it returns.
        if not await mgmt.start_discovery(idx):
            return False
        if self._discovery_window_ended:
            self._create_background_task(self._async_resume_discovery())
        return True

    async def _async_resume_discovery(self) -> None:
        """Start discovery again under the start/stop lock."""
        async with self._start_stop_lock:
            if not self._started:
                return
            idx = self.adapter_idx
            mgmt = get_manager().get_bluez_mgmt_ctl()
            if (
                idx is None
                or mgmt is None
                or not await self._async_start_discovery_window(mgmt, idx)
            ):
                _LOGGER.debug(
                    "%s: failed to start the next discovery window", self.name
                )
                self.scanning = False
                return
            # A connection in progress keeps scanning paused (see connecting()).
            self.scanning = not self._connecting

    def _async_scanner_watchdog(self) -> None:
        """Restart discovery if the adapter has gone quiet."""
        if not self._async_watchdog_triggered():
            return
        if self._start_stop_lock.locked():
            return
        _LOGGER.debug(
            "%s: mgmt scanner quiet for %ss, restarting discovery",
            self.name,
            self.time_since_last_detection(),
        )
        self.scanning = False
        self._create_background_task(self._async_restart())

    async def _async_restart(self) -> None:
        """Stop and start discovery again under the start/stop lock."""
        async with self._start_stop_lock:
            if not self._started:
                # A stop ran while this restart was queued on the lock; do not
                # resurrect discovery that was deliberately stopped.
                _LOGGER.debug(
                    "%s: stopped while restart was pending, skipping", self.name
                )
                return
            await self._async_stop_discovery()
            if self._monitor_handle is not None:
                # The passive monitor could not be removed; do not re-add one or
                # we would stack (and leak) a second kernel monitor over the
                # still-registered handle. The watchdog re-fires next tick to
                # retry the removal.
                _LOGGER.debug(
                    "%s: monitor removal pending, deferring discovery restart",
                    self.name,
                )
                return
            try:
                await self._async_start()
            except ScannerStartError:
                _LOGGER.exception("%s: failed to restart mgmt discovery", self.name)

    def _create_background_task(self, coro: Coroutine[Any, Any, None]) -> None:
        """Run a coroutine, keeping a reference so it is not GC'd mid-flight."""
        task = asyncio.create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._on_background_task_done)

    def _on_background_task_done(self, task: asyncio.Task[None]) -> None:
        """Drop the task reference and surface any escaped exception in logs."""
        self._background_tasks.discard(task)
        if not task.cancelled() and (exc := task.exception()) is not None:
            # Otherwise this only shows up as asyncio's "Task exception was
            # never retrieved" at GC time, which is easy to miss.
            _LOGGER.error("%s: background task failed", self.name, exc_info=exc)

    # -- connection slots --------------------------------------------------
    def _can_connect(self) -> bool:
        """
        Whether a new connection fits within the adapter's slot budget.

        This is an advisory gate, not a reservation: the slot is only recorded
        once the client connects, so two attempts that both pass here before
        either registers can overshoot the budget by one. The bleak slot path
        has the same shape; it bounds, it does not strictly serialize.
        """
        if not self.connectable:
            return False
        slots = self._slot_limit()
        return slots == 0 or len(self._connections) < slots

    def _slot_limit(self) -> int:
        """Configured connection-slot count for this adapter (0 if unregistered)."""
        return get_manager().slot_manager.get_allocations(self.adapter).slots

    def _register_connection(self, address: str) -> None:
        """Record a live connection (called by the client on connect)."""
        self._connections.add(address)

    def _unregister_connection(self, address: str) -> None:
        """Drop a connection (called by the client on disconnect)."""
        self._connections.discard(address)

    def _store_long_term_key(self, key: LongTermKey) -> None:
        """Persist a bonded key (called by the client after pairing)."""
        # Canonicalize the address so forget (which may be called with a
        # differently-cased address) always matches.
        stored_key = (key.address.upper(), key.central, key.ediv)
        if self._long_term_keys.get(stored_key) == key:
            return  # unchanged; nothing to persist, symmetric with forget
        self._long_term_keys[stored_key] = key
        self._notify_long_term_keys_changed()

    def _forget_long_term_keys(self, address: str) -> None:
        """Drop every bonded key for a peer (called by the client on unpair)."""
        canonical = address.upper()
        remaining = {
            stored_key: value
            for stored_key, value in self._long_term_keys.items()
            if value.address.upper() != canonical
        }
        if remaining != self._long_term_keys:
            self._long_term_keys = remaining
            self._notify_long_term_keys_changed()

    def _notify_long_term_keys_changed(self) -> None:
        """Tell the owner the bond store changed so it can be persisted."""
        if self._long_term_keys_changed is None:
            return
        try:
            self._long_term_keys_changed()
        except Exception:
            # A faulty persistence hook must not break a pair/unpair flow.
            _LOGGER.exception("%s: long-term key change callback failed", self.name)

    def set_long_term_keys_changed_callback(
        self, callback: Callable[[], None] | None
    ) -> None:
        """Register a callback fired whenever the bond store changes."""
        self._long_term_keys_changed = callback

    def export_long_term_keys(self) -> list[LongTermKey]:
        """Snapshot the bonded keys so the owner can persist them."""
        return list(self._long_term_keys.values())

    def restore_long_term_keys(self, keys: Iterable[LongTermKey]) -> None:
        """Seed the bond store from persistence (e.g. on startup)."""
        for key in keys:
            self._long_term_keys[(key.address.upper(), key.central, key.ediv)] = key

    def get_allocations(self) -> Allocations | None:
        """Report slot usage from this scanner's own connection tracking."""
        slots = self._slot_limit()
        if not slots:
            return None
        return Allocations(
            self.adapter,
            slots,
            # Clamp at 0: a TOCTOU overshoot past the advisory gate must not
            # report negative free slots.
            max(0, slots - len(self._connections)),
            # Sorted for stable output (the set order is arbitrary), so repeated
            # reads do not look like allocation changes.
            sorted(self._connections),
        )

    # -- discovered-device read-out ---------------------------------------
    # BaseHaScanner leaves these abstract; only remote scanners implement them.
    # They are served from _previous_service_info (populated by the inherited
    # ingestion path) so the manager's unavailable tracking, connect path, and
    # diagnostics work once this scanner is registered.
    @property
    def discovered_devices(self) -> list[BLEDevice]:
        """Return the devices seen so far."""
        return [info.device for info in self._previous_service_info.values()]

    @property
    def discovered_devices_and_advertisement_data(
        self,
    ) -> dict[str, tuple[BLEDevice, AdvertisementData]]:
        """Return each discovered device with its latest advertisement."""
        return {
            address: (info.device, info.advertisement)
            for address, info in self._previous_service_info.items()
        }

    @property
    def discovered_addresses(self) -> Iterable[str]:
        """Return the addresses seen so far."""
        return self._previous_service_info

    def get_discovered_device_advertisement_data(
        self, address: str
    ) -> tuple[BLEDevice, AdvertisementData] | None:
        """Return the device and advertisement for a discovered address."""
        if (info := self._previous_service_info.get(address)) is not None:
            return info.device, info.advertisement
        return None


def create_local_scanner(
    mode: BluetoothScanningMode, adapter: str, address: str
) -> BaseHaScanner:
    """
    Build the best local scanner for an adapter.

    Returns :class:`HaScannerMgmt` when mgmt discovery is available (Linux with a
    usable management socket, an ``hciN`` adapter, and a real adapter BD_ADDR),
    otherwise the bleak-backed :class:`HaScanner`.

    A real ``address`` is required because the L2CAP connect path binds to it to
    pin connections to the adapter that discovered the device; a missing address
    would bind to ``BDADDR_ANY`` and let the kernel pick a different radio.

    AUTO mode falls back to :class:`HaScanner`: the mgmt scanner does not yet
    implement active-window promotion (``async_request_active_window``), so it
    cannot satisfy AUTO's on-demand switch to active scanning.

    It also falls back when raw L2CAP sockets cannot be opened
    (``can_use_l2cap``): mgmt discovery and L2CAP connect need different
    permissions, so a process that can discover but not open an L2CAP socket
    must use the bleak/DBus path to stay connectable.
    """
    manager = get_manager()
    mgmt = manager.get_bluez_mgmt_ctl()
    if (
        IS_LINUX
        and mgmt is not None
        and mgmt.can_discover
        and adapter.startswith("hci")
        and address != DEFAULT_ADDRESS
        and mode is not BluetoothScanningMode.AUTO
        and can_use_l2cap()
    ):
        return HaScannerMgmt(mode, adapter, address)
    return HaScanner(mode, adapter, address)
