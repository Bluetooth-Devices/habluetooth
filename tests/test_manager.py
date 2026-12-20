"""Tests for the manager."""

import asyncio
import logging
import time
from collections.abc import Callable, Iterable
from datetime import timedelta
from typing import Any
from unittest.mock import ANY, AsyncMock, Mock, PropertyMock, patch

import pytest
from bleak.backends.scanner import AdvertisementData, BLEDevice
from bleak_retry_connector import AllocationChange, Allocations, BleakSlotManager
from bluetooth_adapters import ADAPTER_ADDRESS, ADAPTER_PASSIVE_SCAN
from bluetooth_adapters.systems.linux import LinuxAdapters
from bluetooth_data_tools import monotonic_time_coarse
from freezegun import freeze_time

from habluetooth import (
    FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS,
    TRACKER_BUFFERING_WOBBLE_SECONDS,
    UNAVAILABLE_TRACK_SECONDS,
    BluetoothManager,
    BluetoothReachabilityIntent,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    HaBluetoothSlotAllocations,
    HaScannerModeChange,
    HaScannerRegistration,
    HaScannerRegistrationEvent,
    get_manager,
    set_manager,
)
from habluetooth.central_manager import CentralBluetoothManager
from habluetooth.const import EVENT_DRIVEN_REPEAT_SECONDS, RESCUE_SCAN_ACCEPT_SECONDS

from . import (
    HCI0_SOURCE_ADDRESS,
    HCI1_SOURCE_ADDRESS,
    NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS,
    InjectableRemoteScanner,
    async_fire_time_changed,
    generate_advertisement_data,
    generate_ble_device,
    inject_advertisement_with_source,
    inject_advertisement_with_time_and_source,
    inject_advertisement_with_time_and_source_connectable,
    patch_bluetooth_time,
    utcnow,
)
from .conftest import FakeBluetoothAdapters, FakeScanner

SOURCE_LOCAL = "local"


@pytest.mark.asyncio
@pytest.mark.skipif("platform.system() == 'Windows'")
async def test_async_recover_failed_adapters() -> None:
    """Return the BluetoothManager instance."""
    attempt = 0

    class MockLinuxAdapters(LinuxAdapters):
        @property
        def adapters(self) -> dict[str, Any]:
            nonlocal attempt
            attempt += 1

            if attempt == 1:
                return {
                    "hci0": {
                        "address": "00:00:00:00:00:01",
                        "hw_version": "usb:v1D6Bp0246d053F",
                        "passive_scan": False,
                        "sw_version": "homeassistant",
                        "manufacturer": "ACME",
                        "product": "Bluetooth Adapter 5.0",
                        "product_id": "aa01",
                        "vendor_id": "cc01",
                    },
                    "hci1": {
                        "address": "00:00:00:00:00:00",
                        "hw_version": "usb:v1D6Bp0246d053F",
                        "passive_scan": False,
                        "sw_version": "homeassistant",
                        "manufacturer": "ACME",
                        "product": "Bluetooth Adapter 5.0",
                        "product_id": "aa01",
                        "vendor_id": "cc01",
                    },
                    "hci2": {
                        "address": "00:00:00:00:00:00",
                        "hw_version": "usb:v1D6Bp0246d053F",
                        "passive_scan": False,
                        "sw_version": "homeassistant",
                        "manufacturer": "ACME",
                        "product": "Bluetooth Adapter 5.0",
                        "product_id": "aa01",
                        "vendor_id": "cc01",
                    },
                }

            return {
                "hci0": {
                    "address": "00:00:00:00:00:01",
                    "hw_version": "usb:v1D6Bp0246d053F",
                    "passive_scan": False,
                    "sw_version": "homeassistant",
                    "manufacturer": "ACME",
                    "product": "Bluetooth Adapter 5.0",
                    "product_id": "aa01",
                    "vendor_id": "cc01",
                },
                "hci1": {
                    "address": "00:00:00:00:00:02",
                    "hw_version": "usb:v1D6Bp0246d053F",
                    "passive_scan": False,
                    "sw_version": "homeassistant",
                    "manufacturer": "ACME",
                    "product": "Bluetooth Adapter 5.0",
                    "product_id": "aa01",
                    "vendor_id": "cc01",
                },
                "hci2": {
                    "address": "00:00:00:00:00:03",
                    "hw_version": "usb:v1D6Bp0246d053F",
                    "passive_scan": False,
                    "sw_version": "homeassistant",
                    "manufacturer": "ACME",
                    "product": "Bluetooth Adapter 5.0",
                    "product_id": "aa01",
                    "vendor_id": "cc01",
                },
            }

    with (
        patch("habluetooth.manager.async_reset_adapter") as mock_async_reset_adapter,
    ):
        adapters = MockLinuxAdapters()
        slot_manager = BleakSlotManager()
        manager = BluetoothManager(adapters, slot_manager)
        await manager.async_setup()
        set_manager(manager)
        adapter = await manager.async_get_adapter_from_address_or_recover(
            "00:00:00:00:00:03"
        )
        assert adapter == "hci2"
        adapter = await manager.async_get_adapter_from_address_or_recover(
            "00:00:00:00:00:02"
        )
        assert adapter == "hci1"
        adapter = await manager.async_get_adapter_from_address_or_recover(
            "00:00:00:00:00:01"
        )
        assert adapter == "hci0"

    assert mock_async_reset_adapter.call_count == 2
    assert mock_async_reset_adapter.call_args_list == [
        (("hci1", "00:00:00:00:00:00", False),),
        (("hci2", "00:00:00:00:00:00", False),),
    ]


@pytest.mark.asyncio
async def test_create_manager() -> None:
    """Return the BluetoothManager instance."""
    adapters = FakeBluetoothAdapters()
    slot_manager = BleakSlotManager()
    manager = BluetoothManager(adapters, slot_manager)
    set_manager(manager)
    assert manager


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_register_disappeared_callback(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test bluetooth async_register_disappeared_callback handles failures."""
    manager = get_manager()
    assert manager._loop is not None

    address = "44:44:33:11:23:12"

    switchbot_device_signal_100 = generate_ble_device(
        address, "wohand_signal_100", rssi=-100
    )
    switchbot_adv_signal_100 = generate_advertisement_data(
        local_name="wohand_signal_100", service_uuids=[]
    )
    inject_advertisement_with_source(
        switchbot_device_signal_100, switchbot_adv_signal_100, "hci0"
    )

    failed_disappeared: list[str] = []

    def _failing_callback(_address: str) -> None:
        """Failing callback."""
        failed_disappeared.append(_address)
        msg = "This is a test"
        raise ValueError(msg)

    ok_disappeared: list[str] = []

    def _ok_callback(_address: str) -> None:
        """Ok callback."""
        ok_disappeared.append(_address)

    cancel1 = manager.async_register_disappeared_callback(_failing_callback)
    # Make sure the second callback still works if the first one fails and
    # raises an exception
    cancel2 = manager.async_register_disappeared_callback(_ok_callback)

    switchbot_adv_signal_100 = generate_advertisement_data(
        local_name="wohand_signal_100",
        manufacturer_data={123: b"abc"},
        service_uuids=[],
        rssi=-80,
    )
    inject_advertisement_with_source(
        switchbot_device_signal_100, switchbot_adv_signal_100, "hci1"
    )

    future_time = utcnow() + timedelta(seconds=3600)
    future_monotonic_time = time.monotonic() + 3600
    with (
        freeze_time(future_time),
        patch(
            "habluetooth.manager.monotonic_time_coarse",
            return_value=future_monotonic_time,
        ),
    ):
        manager._async_check_unavailable()
        async_fire_time_changed(future_time)

    assert len(ok_disappeared) == 1
    assert ok_disappeared[0] == address
    assert len(failed_disappeared) == 1
    assert failed_disappeared[0] == address

    cancel1()
    cancel2()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_check_unavailable_materializes_each_scanner_once() -> None:
    """
    _async_check_unavailable must hit each scanner's discovered_addresses once.

    Regression for https://github.com/Bluetooth-Devices/habluetooth/issues/505:
    the prior two-pass loop accessed every connectable scanner twice per
    cycle, and ``HaScanner.discovered_addresses`` rebuilds bleak's
    discovered-devices dict on every access.
    """
    manager = get_manager()
    address = "44:44:33:11:23:12"

    connectable_calls = 0
    non_connectable_calls = 0

    class CountingConnectable(FakeScanner):
        @property
        def discovered_addresses(self) -> Iterable[str]:
            nonlocal connectable_calls
            connectable_calls += 1
            return (address,)

    class CountingNonConnectable(FakeScanner):
        @property
        def discovered_addresses(self) -> Iterable[str]:
            nonlocal non_connectable_calls
            non_connectable_calls += 1
            return (address,)

    connectable = CountingConnectable("hci0", "hci0", connectable=True)
    non_connectable = CountingNonConnectable("hci1", "hci1", connectable=False)
    cancel_c = manager.async_register_scanner(connectable)
    cancel_n = manager.async_register_scanner(non_connectable)

    manager._async_check_unavailable()

    assert connectable_calls == 1
    assert non_connectable_calls == 1

    cancel_c()
    cancel_n()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_register_allocation_callback(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test bluetooth async_register_allocation_callback handles failures."""
    manager = get_manager()
    assert manager._loop is not None

    address = "44:44:33:11:23:12"

    switchbot_device_signal_100 = generate_ble_device(
        address, "wohand_signal_100", rssi=-100
    )
    switchbot_adv_signal_100 = generate_advertisement_data(
        local_name="wohand_signal_100", service_uuids=[]
    )
    inject_advertisement_with_source(
        switchbot_device_signal_100, switchbot_adv_signal_100, "hci0"
    )

    failed_allocations: list[HaBluetoothSlotAllocations] = []

    def _failing_callback(allocations: HaBluetoothSlotAllocations) -> None:
        """Failing callback."""
        failed_allocations.append(allocations)
        msg = "This is a test"
        raise ValueError(msg)

    ok_allocations: list[HaBluetoothSlotAllocations] = []

    def _ok_callback(allocations: HaBluetoothSlotAllocations) -> None:
        """Ok callback."""
        ok_allocations.append(allocations)

    cancel1 = manager.async_register_allocation_callback(_failing_callback)
    # Make sure the second callback still works if the first one fails and
    # raises an exception
    cancel2 = manager.async_register_allocation_callback(_ok_callback)

    switchbot_adv_signal_100 = generate_advertisement_data(
        local_name="wohand_signal_100",
        manufacturer_data={123: b"abc"},
        service_uuids=[],
        rssi=-80,
    )
    inject_advertisement_with_source(
        switchbot_device_signal_100, switchbot_adv_signal_100, "hci1"
    )

    assert manager.async_current_allocations() == [
        HaBluetoothSlotAllocations(
            source="AA:BB:CC:DD:EE:00", slots=5, free=5, allocated=[]
        ),
        HaBluetoothSlotAllocations(
            source="AA:BB:CC:DD:EE:11", slots=5, free=5, allocated=[]
        ),
    ]
    manager.async_on_allocation_changed(
        Allocations(
            "AA:BB:CC:DD:EE:00",
            5,
            4,
            ["44:44:33:11:23:12"],
        )
    )

    assert len(ok_allocations) == 1
    assert ok_allocations[0] == HaBluetoothSlotAllocations(
        "AA:BB:CC:DD:EE:00",
        5,
        4,
        ["44:44:33:11:23:12"],
    )
    assert len(failed_allocations) == 1
    assert failed_allocations[0] == HaBluetoothSlotAllocations(
        "AA:BB:CC:DD:EE:00",
        5,
        4,
        ["44:44:33:11:23:12"],
    )

    with patch.object(
        manager.slot_manager,
        "get_allocations",
        return_value=Allocations(
            adapter="hci0",
            slots=5,
            free=4,
            allocated=["44:44:33:11:23:12"],
        ),
    ):
        manager.slot_manager._call_callbacks(
            AllocationChange.ALLOCATED, "/org/bluez/hci0/dev_44_44_33_11_23_12"
        )

    assert len(ok_allocations) == 2

    assert manager.async_current_allocations() == [
        HaBluetoothSlotAllocations("AA:BB:CC:DD:EE:00", 5, 4, ["44:44:33:11:23:12"]),
        HaBluetoothSlotAllocations(
            source="AA:BB:CC:DD:EE:11", slots=5, free=5, allocated=[]
        ),
    ]
    assert manager.async_current_allocations("AA:BB:CC:DD:EE:00") == [
        HaBluetoothSlotAllocations("AA:BB:CC:DD:EE:00", 5, 4, ["44:44:33:11:23:12"]),
    ]
    cancel1()
    cancel2()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_register_allocation_callback_non_connectable(
    register_non_connectable_scanner: None,
) -> None:
    """Test async_current_allocations for a non-connectable scanner."""
    manager = get_manager()
    assert manager._loop is not None
    assert manager.async_current_allocations() == [
        HaBluetoothSlotAllocations(
            source="AA:BB:CC:DD:EE:FF",
            slots=0,
            free=0,
            allocated=[],
        ),
    ]


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_register_scanner_registration_callback(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test bluetooth async_register_scanner_registration_callback handles failures."""
    manager = get_manager()
    assert manager._loop is not None

    scanners = manager.async_current_scanners()
    assert len(scanners) == 2
    sources = {scanner.source for scanner in scanners}
    assert sources == {"AA:BB:CC:DD:EE:00", "AA:BB:CC:DD:EE:11"}

    failed_scanner_callbacks: list[HaScannerRegistration] = []

    def _failing_callback(scanner_registration: HaScannerRegistration) -> None:
        """Failing callback."""
        failed_scanner_callbacks.append(scanner_registration)
        msg = "This is a test"
        raise ValueError(msg)

    ok_scanner_callbacks: list[HaScannerRegistration] = []

    def _ok_callback(scanner_registration: HaScannerRegistration) -> None:
        """Ok callback."""
        ok_scanner_callbacks.append(scanner_registration)

    cancel1 = manager.async_register_scanner_registration_callback(
        _failing_callback, None
    )
    # Make sure the second callback still works if the first one fails and
    # raises an exception
    cancel2 = manager.async_register_scanner_registration_callback(_ok_callback, None)

    hci3_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    hci3_scanner.connectable = True
    manager = get_manager()
    cancel = manager.async_register_scanner(hci3_scanner, connection_slots=5)

    assert len(ok_scanner_callbacks) == 1
    assert ok_scanner_callbacks[0] == HaScannerRegistration(
        HaScannerRegistrationEvent.ADDED, hci3_scanner
    )
    assert len(failed_scanner_callbacks) == 1

    cancel()

    assert len(ok_scanner_callbacks) == 2
    assert ok_scanner_callbacks[1] == HaScannerRegistration(
        HaScannerRegistrationEvent.REMOVED, hci3_scanner
    )
    cancel1()
    cancel2()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_register_scanner_mode_change_callback(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test bluetooth async_register_scanner_mode_change_callback handles failures."""
    manager = get_manager()
    assert manager._loop is not None

    scanners = manager.async_current_scanners()
    assert len(scanners) == 2
    scanner = scanners[0]

    failed_mode_callbacks: list[HaScannerModeChange] = []

    def _failing_callback(mode_change: HaScannerModeChange) -> None:
        """Failing callback."""
        failed_mode_callbacks.append(mode_change)
        msg = "This is a test"
        raise ValueError(msg)

    ok_mode_callbacks: list[HaScannerModeChange] = []

    def _ok_callback(mode_change: HaScannerModeChange) -> None:
        """Ok callback."""
        ok_mode_callbacks.append(mode_change)

    cancel1 = manager.async_register_scanner_mode_change_callback(
        _failing_callback, None
    )
    # Make sure the second callback still works if the first one fails and
    # raises an exception
    cancel2 = manager.async_register_scanner_mode_change_callback(_ok_callback, None)

    # Test specific source callback
    source_specific_callbacks: list[HaScannerModeChange] = []

    def _source_specific_callback(mode_change: HaScannerModeChange) -> None:
        """Source specific callback."""
        source_specific_callbacks.append(mode_change)

    cancel3 = manager.async_register_scanner_mode_change_callback(
        _source_specific_callback, scanner.source
    )

    # Change requested mode

    scanner.set_requested_mode(BluetoothScanningMode.ACTIVE)

    assert len(ok_mode_callbacks) == 1
    assert ok_mode_callbacks[0].scanner == scanner
    assert ok_mode_callbacks[0].requested_mode == BluetoothScanningMode.ACTIVE
    assert ok_mode_callbacks[0].current_mode == scanner.current_mode

    assert len(failed_mode_callbacks) == 1
    assert len(source_specific_callbacks) == 1

    # Change current mode
    scanner.set_current_mode(BluetoothScanningMode.ACTIVE)

    assert len(ok_mode_callbacks) == 2
    assert ok_mode_callbacks[1].scanner == scanner
    assert ok_mode_callbacks[1].current_mode == BluetoothScanningMode.ACTIVE

    assert len(failed_mode_callbacks) == 2
    assert len(source_specific_callbacks) == 2

    # No change when setting the same mode
    scanner.set_current_mode(BluetoothScanningMode.ACTIVE)
    assert len(ok_mode_callbacks) == 2

    cancel1()
    cancel2()
    cancel3()


_PASSIVE_WARNING = "is in passive-only mode"


@pytest.mark.asyncio
async def test_active_scan_warns_about_existing_passive_scanner(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Registering an active scan warns when a passive-only scanner exists."""
    manager = get_manager()
    passive = FakeScanner(
        "AA:BB:CC:DD:EE:01", "hci1", requested_mode=BluetoothScanningMode.PASSIVE
    )
    cancel_scanner = manager.async_register_scanner(passive)
    try:
        with caplog.at_level(logging.WARNING):
            cancel_scan = manager.async_register_active_scan("AA:BB:CC:DD:EE:99")
        assert _PASSIVE_WARNING in caplog.text
        assert passive.name in caplog.text
    finally:
        cancel_scan()
        cancel_scanner()


@pytest.mark.asyncio
async def test_scanner_going_passive_after_active_scan_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A scanner becoming passive while active scans exist warns once."""
    manager = get_manager()
    cancel_scan = manager.async_register_active_scan("AA:BB:CC:DD:EE:99")
    auto = FakeScanner(
        "AA:BB:CC:DD:EE:02", "hci2", requested_mode=BluetoothScanningMode.AUTO
    )
    cancel_scanner = manager.async_register_scanner(auto)
    try:
        with caplog.at_level(logging.WARNING):
            # Current-mode toggles on an AUTO scanner must not warn.
            auto.set_current_mode(BluetoothScanningMode.ACTIVE)
            assert _PASSIVE_WARNING not in caplog.text
            # Flipping the requested mode to passive warns.
            auto.set_requested_mode(BluetoothScanningMode.PASSIVE)
        assert caplog.text.count(_PASSIVE_WARNING) == 1
        assert auto.name in caplog.text
    finally:
        cancel_scanner()
        cancel_scan()


@pytest.mark.asyncio
async def test_passive_scanner_warning_dedupes_per_source(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One passive scanner warns once across many active-scan registrations."""
    manager = get_manager()
    passive = FakeScanner(
        "AA:BB:CC:DD:EE:03", "hci3", requested_mode=BluetoothScanningMode.PASSIVE
    )
    cancel_scanner = manager.async_register_scanner(passive)
    cancels: list[Callable[[], None]] = []
    try:
        with caplog.at_level(logging.WARNING):
            cancels.extend(
                manager.async_register_active_scan(addr)
                for addr in ("AA:BB:CC:DD:EE:91", "AA:BB:CC:DD:EE:92")
            )
        assert caplog.text.count(_PASSIVE_WARNING) == 1
    finally:
        for cancel in cancels:
            cancel()
        cancel_scanner()


@pytest.mark.asyncio
async def test_active_scan_no_warning_for_auto_or_active_scanner(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No warning when the only scanners are auto or active."""
    manager = get_manager()
    auto = FakeScanner(
        "AA:BB:CC:DD:EE:04", "hci4", requested_mode=BluetoothScanningMode.AUTO
    )
    active = FakeScanner(
        "AA:BB:CC:DD:EE:05", "hci5", requested_mode=BluetoothScanningMode.ACTIVE
    )
    cancel_auto = manager.async_register_scanner(auto)
    cancel_active = manager.async_register_scanner(active)
    try:
        with caplog.at_level(logging.WARNING):
            cancel_scan = manager.async_register_active_scan("AA:BB:CC:DD:EE:99")
        assert _PASSIVE_WARNING not in caplog.text
    finally:
        cancel_scan()
        cancel_auto()
        cancel_active()


@pytest.mark.asyncio
async def test_passive_scanner_warning_resets_after_unregister(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Re-registering a passive scanner warns again after it is unregistered."""
    manager = get_manager()
    cancel_scan = manager.async_register_active_scan("AA:BB:CC:DD:EE:99")
    try:
        with caplog.at_level(logging.WARNING):
            cancel_scanner = manager.async_register_scanner(
                FakeScanner(
                    "AA:BB:CC:DD:EE:06",
                    "hci6",
                    requested_mode=BluetoothScanningMode.PASSIVE,
                )
            )
        assert caplog.text.count(_PASSIVE_WARNING) == 1
        cancel_scanner()
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            cancel_scanner2 = manager.async_register_scanner(
                FakeScanner(
                    "AA:BB:CC:DD:EE:06",
                    "hci6",
                    requested_mode=BluetoothScanningMode.PASSIVE,
                )
            )
        assert caplog.text.count(_PASSIVE_WARNING) == 1
        cancel_scanner2()
    finally:
        cancel_scan()


@pytest.mark.asyncio
async def test_async_register_scanner_with_connection_slots() -> None:
    """Test registering a scanner with connection slots."""
    manager = get_manager()
    assert manager._loop is not None

    scanners = manager.async_current_scanners()
    assert len(scanners) == 0

    hci3_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    hci3_scanner.connectable = True
    manager = get_manager()
    cancel = manager.async_register_scanner(hci3_scanner, connection_slots=5)
    assert manager.async_current_allocations(hci3_scanner.source) == [
        HaBluetoothSlotAllocations(hci3_scanner.source, 5, 5, [])
    ]

    cancel()


@pytest.mark.asyncio
async def test_async_register_connectable_scanner_seeds_allocations() -> None:
    """Registering a connectable scanner seeds a zeroed allocations entry."""
    manager = get_manager()
    hci3_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    hci3_scanner.connectable = True
    cancel = manager.async_register_scanner(hci3_scanner)
    assert manager.async_current_allocations(hci3_scanner.source) == [
        HaBluetoothSlotAllocations(hci3_scanner.source, 0, 0, [])
    ]
    cancel()


@pytest.mark.asyncio
async def test_async_register_scanner_preserves_pre_registration_allocations() -> None:
    """An allocation push that arrives before registration is preserved."""
    manager = get_manager()
    hci3_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    hci3_scanner.connectable = True
    manager.async_on_allocation_changed(
        Allocations("AA:BB:CC:DD:EE:33", 3, 2, ["44:44:33:11:23:12"])
    )
    cancel = manager.async_register_scanner(hci3_scanner)
    assert manager.async_current_allocations(hci3_scanner.source) == [
        HaBluetoothSlotAllocations("AA:BB:CC:DD:EE:33", 3, 2, ["44:44:33:11:23:12"])
    ]
    cancel()


@pytest.mark.asyncio
async def test_async_reregister_scanner_reseeds_zeroed_allocations(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A register, unregister, re-register round-trip clears stale allocations."""
    manager = get_manager()
    hci3_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    hci3_scanner.connectable = True
    cancel = manager.async_register_scanner(hci3_scanner)
    manager.async_on_allocation_changed(
        Allocations("AA:BB:CC:DD:EE:33", 3, 2, ["44:44:33:11:23:12"])
    )
    cancel()
    assert manager.async_current_allocations(hci3_scanner.source) == []
    # A reconnecting proxy re-registers under the same source and must
    # start from a clean slate rather than the previous session's list;
    # since the previous registration was cancelled first this is not a
    # duplicate and must not log the duplicate source error.
    with caplog.at_level(logging.ERROR):
        cancel = manager.async_register_scanner(hci3_scanner)
    assert "already registered" not in caplog.text
    assert manager.async_current_allocations(hci3_scanner.source) == [
        HaBluetoothSlotAllocations(hci3_scanner.source, 0, 0, [])
    ]
    cancel()


@pytest.mark.asyncio
async def test_async_unregister_duplicate_source_completes_teardown(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    Registering a duplicate source is a caller bug and is logged loudly.

    Unregistering the second of two scanners sharing a source must still
    not abort: the first unregister already cleared the shared allocations
    entry, so the second must run the rest of the teardown, including the
    REMOVED registration event, rather than raising midway.
    """
    manager = get_manager()
    scanner_a = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    scanner_a.connectable = True
    scanner_b = FakeScanner("AA:BB:CC:DD:EE:33", "hci4")
    scanner_b.connectable = True
    with caplog.at_level(logging.ERROR):
        cancel_a = manager.async_register_scanner(scanner_a)
        assert "already registered" not in caplog.text
        cancel_b = manager.async_register_scanner(scanner_b)
    assert "already registered by scanner hci3" in caplog.text
    events: list[HaScannerRegistration] = []
    cancel_callback = manager.async_register_scanner_registration_callback(
        events.append, None
    )
    cancel_a()
    cancel_b()
    assert [event.event for event in events] == [
        HaScannerRegistrationEvent.REMOVED,
        HaScannerRegistrationEvent.REMOVED,
    ]
    assert manager.async_current_allocations(scanner_a.source) == []
    cancel_callback()


@pytest.mark.asyncio
async def test_async_unregister_scanner_notifies_zeroed_allocations() -> None:
    """Unregistering a scanner notifies subscribers with zeroed allocations."""
    manager = get_manager()
    hci3_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    hci3_scanner.connectable = True
    cancel = manager.async_register_scanner(hci3_scanner)
    manager.async_on_allocation_changed(
        Allocations("AA:BB:CC:DD:EE:33", 3, 2, ["44:44:33:11:23:12"])
    )
    allocations: list[HaBluetoothSlotAllocations] = []
    cancel_callback = manager.async_register_allocation_callback(
        allocations.append, hci3_scanner.source
    )
    # Home Assistant's websocket subscribes globally (source=None) by
    # default; it must receive the zeroed payload as well.
    global_allocations: list[HaBluetoothSlotAllocations] = []
    cancel_global_callback = manager.async_register_allocation_callback(
        global_allocations.append
    )
    cancel()
    zeroed = HaBluetoothSlotAllocations(hci3_scanner.source, 0, 0, [])
    assert allocations == [zeroed]
    assert global_allocations == [zeroed]
    assert manager.async_current_allocations(hci3_scanner.source) == []
    cancel_callback()
    cancel_global_callback()


@pytest.mark.asyncio
async def test_async_unregister_scanner_is_idempotent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Double-invoking the cancel callback must not raise."""
    manager = get_manager()
    hci3_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    hci3_scanner.connectable = True
    cancel = manager.async_register_scanner(hci3_scanner, connection_slots=5)

    cancel()
    assert hci3_scanner not in manager.async_current_scanners()

    with caplog.at_level("DEBUG", logger="habluetooth.manager"):
        cancel()

    assert any("already unregistered" in record.message for record in caplog.records)


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_diagnostics(register_hci0_scanner: None) -> None:
    """Test bluetooth diagnostics."""
    manager = get_manager()
    assert manager._loop is not None
    manager.async_on_allocation_changed(
        Allocations(
            "AA:BB:CC:DD:EE:00",
            5,
            4,
            ["44:44:33:11:23:12"],
        )
    )
    diagnostics = await manager.async_diagnostics()
    assert diagnostics == {
        "adapters": {},
        "advertisement_tracker": ANY,
        "all_history": ANY,
        "allocations": {
            "AA:BB:CC:DD:EE:00": {
                "allocated": ["44:44:33:11:23:12"],
                "free": 4,
                "slots": 5,
                "source": "AA:BB:CC:DD:EE:00",
            }
        },
        "auto_scheduler": ANY,
        "connectable_history": ANY,
        "scanners": [
            {
                "connect_failures": {},
                "connect_in_progress": {},
                "connect_completed_total": 0,
                "connect_failed_total": 0,
                "last_connect_completed_time": 0.0,
                "discovered_devices_and_advertisement_data": [],
                "connectable": True,
                "current_mode": None,
                "requested_mode": None,
                "last_detection": 0.0,
                "monotonic_time": ANY,
                "name": "hci0 (AA:BB:CC:DD:EE:00)",
                "scanning": True,
                "source": "AA:BB:CC:DD:EE:00",
                "start_time": 0.0,
                "type": "FakeScanner",
            }
        ],
        "slot_manager": {
            "adapter_slots": {"hci0": 5},
            "allocations_by_adapter": {"hci0": []},
            "manager": False,
        },
    }


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_advertisements_do_not_switch_adapters_for_no_reason(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test we only switch adapters when needed."""
    address = "44:44:33:11:23:12"

    switchbot_device_signal_100 = generate_ble_device(
        address, "wohand_signal_100", rssi=-100
    )
    switchbot_adv_signal_100 = generate_advertisement_data(
        local_name="wohand_signal_100", service_uuids=[]
    )
    inject_advertisement_with_source(
        switchbot_device_signal_100, switchbot_adv_signal_100, HCI0_SOURCE_ADDRESS
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_signal_100
    )

    switchbot_device_signal_99 = generate_ble_device(
        address, "wohand_signal_99", rssi=-99
    )
    switchbot_adv_signal_99 = generate_advertisement_data(
        local_name="wohand_signal_99", service_uuids=[]
    )
    inject_advertisement_with_source(
        switchbot_device_signal_99, switchbot_adv_signal_99, HCI0_SOURCE_ADDRESS
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_signal_99
    )

    switchbot_device_signal_98 = generate_ble_device(
        address, "wohand_good_signal", rssi=-98
    )
    switchbot_adv_signal_98 = generate_advertisement_data(
        local_name="wohand_good_signal", service_uuids=[]
    )
    inject_advertisement_with_source(
        switchbot_device_signal_98, switchbot_adv_signal_98, HCI1_SOURCE_ADDRESS
    )

    # should not switch to hci1
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_signal_99
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_switching_adapters_based_on_rssi(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test switching adapters based on rssi."""
    address = "44:44:33:11:23:45"

    switchbot_device_poor_signal = generate_ble_device(address, "wohand_poor_signal")
    switchbot_adv_poor_signal = generate_advertisement_data(
        local_name="wohand_poor_signal", service_uuids=[], rssi=-100
    )
    inject_advertisement_with_source(
        switchbot_device_poor_signal,
        switchbot_adv_poor_signal,
        HCI0_SOURCE_ADDRESS,
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )

    switchbot_device_good_signal = generate_ble_device(address, "wohand_good_signal")
    switchbot_adv_good_signal = generate_advertisement_data(
        local_name="wohand_good_signal", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_source(
        switchbot_device_good_signal,
        switchbot_adv_good_signal,
        HCI1_SOURCE_ADDRESS,
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    inject_advertisement_with_source(
        switchbot_device_good_signal,
        switchbot_adv_poor_signal,
        HCI0_SOURCE_ADDRESS,
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    # We should not switch adapters unless the signal hits the threshold
    switchbot_device_similar_signal = generate_ble_device(
        address, "wohand_similar_signal"
    )
    switchbot_adv_similar_signal = generate_advertisement_data(
        local_name="wohand_similar_signal", service_uuids=[], rssi=-62
    )

    inject_advertisement_with_source(
        switchbot_device_similar_signal,
        switchbot_adv_similar_signal,
        HCI0_SOURCE_ADDRESS,
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_switching_adapters_based_on_zero_rssi(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test switching adapters based on zero rssi."""
    address = "44:44:33:11:23:45"

    switchbot_device_no_rssi = generate_ble_device(address, "wohand_poor_signal")
    switchbot_adv_no_rssi = generate_advertisement_data(
        local_name="wohand_no_rssi", service_uuids=[], rssi=0
    )
    inject_advertisement_with_source(
        switchbot_device_no_rssi, switchbot_adv_no_rssi, HCI0_SOURCE_ADDRESS
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_no_rssi
    )

    switchbot_device_good_signal = generate_ble_device(address, "wohand_good_signal")
    switchbot_adv_good_signal = generate_advertisement_data(
        local_name="wohand_good_signal", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_source(
        switchbot_device_good_signal,
        switchbot_adv_good_signal,
        HCI1_SOURCE_ADDRESS,
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    inject_advertisement_with_source(
        switchbot_device_good_signal, switchbot_adv_no_rssi, HCI0_SOURCE_ADDRESS
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    # We should not switch adapters unless the signal hits the threshold
    switchbot_device_similar_signal = generate_ble_device(
        address, "wohand_similar_signal"
    )
    switchbot_adv_similar_signal = generate_advertisement_data(
        local_name="wohand_similar_signal", service_uuids=[], rssi=-62
    )

    inject_advertisement_with_source(
        switchbot_device_similar_signal,
        switchbot_adv_similar_signal,
        HCI0_SOURCE_ADDRESS,
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_switching_adapters_based_on_stale(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test switching adapters based on the previous advertisement being stale."""
    address = "44:44:33:11:23:41"
    start_time_monotonic = 50.0

    switchbot_device_poor_signal_hci0 = generate_ble_device(
        address, "wohand_poor_signal_hci0"
    )
    switchbot_adv_poor_signal_hci0 = generate_advertisement_data(
        local_name="wohand_poor_signal_hci0", service_uuids=[], rssi=-100
    )
    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci0,
        switchbot_adv_poor_signal_hci0,
        start_time_monotonic,
        HCI0_SOURCE_ADDRESS,
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci0
    )

    switchbot_device_poor_signal_hci1 = generate_ble_device(
        address, "wohand_poor_signal_hci1"
    )
    switchbot_adv_poor_signal_hci1 = generate_advertisement_data(
        local_name="wohand_poor_signal_hci1", service_uuids=[], rssi=-99
    )
    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci1,
        switchbot_adv_poor_signal_hci1,
        start_time_monotonic,
        HCI1_SOURCE_ADDRESS,
    )

    # Should not switch adapters until the advertisement is stale
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci0
    )

    # Should switch to hci1 since the previous advertisement is stale
    # even though the signal is poor because the device is now
    # likely unreachable via hci0
    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci1,
        switchbot_adv_poor_signal_hci1,
        start_time_monotonic + FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS + 1,
        "hci1",
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci1
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_switching_adapters_based_on_stale_with_discovered_interval(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test switching with discovered interval."""
    address = "44:44:33:11:23:41"
    start_time_monotonic = 50.0

    switchbot_device_poor_signal_hci0 = generate_ble_device(
        address, "wohand_poor_signal_hci0"
    )
    switchbot_adv_poor_signal_hci0 = generate_advertisement_data(
        local_name="wohand_poor_signal_hci0", service_uuids=[], rssi=-100
    )
    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci0,
        switchbot_adv_poor_signal_hci0,
        start_time_monotonic,
        HCI0_SOURCE_ADDRESS,
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci0
    )

    get_manager().async_set_fallback_availability_interval(address, 10)

    switchbot_device_poor_signal_hci1 = generate_ble_device(
        address, "wohand_poor_signal_hci1"
    )
    switchbot_adv_poor_signal_hci1 = generate_advertisement_data(
        local_name="wohand_poor_signal_hci1", service_uuids=[], rssi=-99
    )
    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci1,
        switchbot_adv_poor_signal_hci1,
        start_time_monotonic,
        HCI1_SOURCE_ADDRESS,
    )

    # Should not switch adapters until the advertisement is stale
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci0
    )

    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci1,
        switchbot_adv_poor_signal_hci1,
        start_time_monotonic + 10 + 1,
        HCI1_SOURCE_ADDRESS,
    )

    # Should not switch yet since we are not within the
    # wobble period
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci0
    )

    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci1,
        switchbot_adv_poor_signal_hci1,
        start_time_monotonic + 10 + TRACKER_BUFFERING_WOBBLE_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    # One missed interval is a per-scanner reception lottery: still hci0.
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci0
    )
    inject_advertisement_with_time_and_source(
        switchbot_device_poor_signal_hci1,
        switchbot_adv_poor_signal_hci1,
        start_time_monotonic + 23,
        HCI1_SOURCE_ADDRESS,
    )
    # Past the roam gate (1.5 stale windows): switch to hci1 since the
    # previous advertisement is stale even though the signal is poor
    # because the device is now likely unreachable via hci0
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal_hci1
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_does_not_switch_to_much_weaker_scanner(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A far weaker scanner must not steal a strong owner on a single stale interval.

    Regression for #568: scan-response-only sensors behind many active proxies
    oscillated because a weaker proxy holding a stale capture won the receive-time
    staleness check on a single missed interval. This device has a registered
    active-scan need, so the rescue flow governs; a materially weaker passive
    challenger instead waits for durably-gone (see
    test_stale_passive_weaker_scanner_waits_for_durably_gone).
    """
    address = "44:44:33:11:23:42"
    start = 50.0
    cancel_active = get_manager().async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-46
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    get_manager().async_set_fallback_availability_interval(address, 10)  # stale=15

    weak = generate_ble_device(address, "weak_hci1")
    weak_adv = generate_advertisement_data(
        local_name="weak_hci1", service_uuids=[], rssi=-90
    )
    # Just past the normal stale window: a 44 dB weaker scanner must NOT win.
    inject_advertisement_with_time_and_source(
        weak,
        weak_adv,
        start + 10 + TRACKER_BUFFERING_WOBBLE_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    assert get_manager().async_ble_device_from_address(address, True) is strong
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_switches_to_weaker_scanner_once_durably_gone(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A device that moved into weak-only coverage still hands off after a longer wait.

    The device needs active scans, so the weaker scanner is held off on a single
    stale interval but takes over once the owner has been silent for
    stale_seconds * DURABLY_GONE_STALE_FACTOR.
    """
    address = "44:44:33:11:23:43"
    start = 50.0
    cancel_active = get_manager().async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-46
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 15 * 2.5 = 37.5
    get_manager().async_set_fallback_availability_interval(address, 10)

    weak = generate_ble_device(address, "weak_hci1")
    weak_adv = generate_advertisement_data(
        local_name="weak_hci1", service_uuids=[], rssi=-90
    )
    # Within the durably-gone window: still the strong owner.
    inject_advertisement_with_time_and_source(
        weak, weak_adv, start + 30, HCI1_SOURCE_ADDRESS
    )
    assert get_manager().async_ble_device_from_address(address, True) is strong
    # Past the durably-gone window: the weak scanner finally takes over.
    inject_advertisement_with_time_and_source(
        weak, weak_adv, start + 40, HCI1_SOURCE_ADDRESS
    )
    assert get_manager().async_ble_device_from_address(address, True) is weak
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
@pytest.mark.parametrize("debug", [True, False])
async def test_stale_switches_to_comparable_scanner_at_normal_window(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    debug: bool,
) -> None:
    """
    A comparable scanner takes over a weak passive owner after the roam gate.

    The owner is weak (below STRONG_OWNER_STALE_RSSI), so its silence is
    treated as the device possibly being gone, but a single missed
    interval is a per-scanner reception lottery; the comparable scanner
    may only take over once STALE_ROAM_FACTOR stale windows elapsed. A
    strong owner is protected regardless (see
    test_stale_keeps_strong_owner_against_comparable_scanner). Runs with
    debug logging both on and off to cover the log branches.
    """
    address = "44:44:33:11:23:44"
    start = 50.0
    get_manager()._debug = debug
    owner = generate_ble_device(address, "owner_hci0")
    owner_adv = generate_advertisement_data(
        local_name="owner_hci0", service_uuids=[], rssi=-90
    )
    inject_advertisement_with_time_and_source(
        owner, owner_adv, start, HCI0_SOURCE_ADDRESS
    )
    get_manager().async_set_fallback_availability_interval(address, 10)

    # Weak owner, comparable challenger: kept on a single missed interval
    # (a per-scanner reception miss must not roam a stationary device).
    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-95
    )
    inject_advertisement_with_time_and_source(
        comparable,
        comparable_adv,
        start + 10 + TRACKER_BUFFERING_WOBBLE_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    assert get_manager().async_ble_device_from_address(address, True) is owner
    # Past STALE_ROAM_FACTOR stale windows (1.5 * 15 = 22.5): the ordinary
    # roaming handoff proceeds.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 23, HCI1_SOURCE_ADDRESS
    )
    assert get_manager().async_ble_device_from_address(address, True) is comparable


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_keeps_strong_owner_against_comparable_scanner(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A strong/close owner is not stolen by a comparable scanner on a stale interval.

    Regression for the stationary-device flap: a strong owner (>=
    STRONG_OWNER_STALE_RSSI) that briefly goes quiet is almost certainly
    still there, so for a device that needs active scans a merely-comparable
    scanner must wait for durable absence (or a completed rescue window)
    rather than steal on one missed interval.
    """
    address = "44:44:33:11:23:47"
    start = 50.0
    cancel_active = get_manager().async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    get_manager().async_set_fallback_availability_interval(address, 10)  # stale=15

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    # Just past the normal stale window: a comparable scanner must NOT steal
    # the strong owner.
    inject_advertisement_with_time_and_source(
        comparable,
        comparable_adv,
        start + 10 + TRACKER_BUFFERING_WOBBLE_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    assert get_manager().async_ble_device_from_address(address, True) is strong
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_strong_owner_yields_to_comparable_when_durably_gone(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A strong owner that is durably silent still hands off to a comparable scanner."""
    address = "44:44:33:11:23:48"
    start = 50.0
    cancel_active = get_manager().async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 15 * 2.5 = 37.5
    get_manager().async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    # Within the durably-gone window: strong owner kept.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 30, HCI1_SOURCE_ADDRESS
    )
    assert get_manager().async_ble_device_from_address(address, True) is strong
    # Past durably-gone: the comparable scanner finally takes over.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 40, HCI1_SOURCE_ADDRESS
    )
    assert get_manager().async_ble_device_from_address(address, True) is comparable
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_strong_owner_yields_to_stronger_scanner(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A strong owner still yields immediately to a materially stronger scanner."""
    address = "44:44:33:11:23:49"
    start = 50.0
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    get_manager().async_set_fallback_availability_interval(address, 10)

    # >16 dB stronger: the RSSI path takes over immediately, strong owner or not.
    stronger = generate_ble_device(address, "stronger_hci1")
    stronger_adv = generate_advertisement_data(
        local_name="stronger_hci1", service_uuids=[], rssi=-20
    )
    inject_advertisement_with_time_and_source(
        stronger,
        stronger_adv,
        start + 10 + TRACKER_BUFFERING_WOBBLE_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    assert get_manager().async_ble_device_from_address(address, True) is stronger


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_passive_weaker_scanner_waits_for_durably_gone(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A far weaker challenger cannot steal a passive device on one missed interval.

    A hair-past-stale capture by a materially weaker scanner would flap
    ownership right back on the owner's next advertisement, so it waits
    for the durably-gone handoff instead.
    """
    address = "44:44:33:11:23:60"
    start = 50.0
    # Exercise the non-debug switch path; the sibling passive test runs
    # with the test-default debug logging on.
    get_manager()._debug = False
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-46
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 37.5
    get_manager().async_set_fallback_availability_interval(address, 10)

    weak = generate_ble_device(address, "weak_hci1")
    weak_adv = generate_advertisement_data(
        local_name="weak_hci1", service_uuids=[], rssi=-90
    )
    # Just past the normal stale window: the far weaker scanner must NOT
    # steal ownership on a single missed interval.
    inject_advertisement_with_time_and_source(
        weak,
        weak_adv,
        start + 10 + TRACKER_BUFFERING_WOBBLE_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    assert get_manager().async_ble_device_from_address(address, True) is strong
    # Past durably-gone: the weak scanner finally takes over.
    inject_advertisement_with_time_and_source(
        weak, weak_adv, start + 40, HCI1_SOURCE_ADDRESS
    )
    assert get_manager().async_ble_device_from_address(address, True) is weak


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_passive_strong_owner_keeps_comparable_until_durably_gone(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A comparable challenger cannot steal a passive strong owner on one miss.

    A comparable pair cannot reclaim on the RSSI path, so a stale steal
    would ping-pong on alternating missed intervals (issue #580); the
    challenger waits for the durably-gone handoff instead.
    """
    address = "44:44:33:11:23:61"
    start = 50.0
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 37.5
    get_manager().async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source(
        comparable,
        comparable_adv,
        start + 10 + TRACKER_BUFFERING_WOBBLE_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    assert get_manager().async_ble_device_from_address(address, True) is strong
    # Past durably-gone: the comparable scanner takes over.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 40, HCI1_SOURCE_ADDRESS
    )
    assert get_manager().async_ble_device_from_address(address, True) is comparable


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
@pytest.mark.parametrize("debug", [True, False])
async def test_stale_active_need_defers_then_switches_after_rescue_window(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    debug: bool,
) -> None:
    """
    An active-need device defers the stale handoff until a rescue window ran.

    The first challenger advertisement past the stale window starts a rescue
    episode (ownership kept); once the rescue's accept time is recorded and
    the owner stays silent, the next challenger advertisement that postdates
    it takes ownership. Runs with debug logging both on and off to cover
    both sides of the logging branches.
    """
    manager = get_manager()
    manager._debug = debug
    address = "44:44:33:11:23:62"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 37.5
    manager.async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    # Past the stale window: deferred, episode started, owner kept.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    assert manager._rescue_triggered[address] == start + 16
    # A rescue window covering the address completed while the owner
    # stayed silent (the fake scanners cannot run real windows, so the
    # completion is recorded directly).
    manager._auto_scheduler._rescue_accept_after[address] = start + 20
    # Still before the completion: owner kept.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 19, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    # Past the accept time but within one advertising interval of the
    # trigger: still deferred (the owner gets a full re-hear cycle).
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 25, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    # Past the accept time and one full interval past the trigger: hand off.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 27, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is comparable
    assert address not in manager._rescue_triggered
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_active_need_no_roaming_shortcut_for_weak_owner(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    An active-need device never takes the roaming shortcut.

    A comparable challenger of a weak owner switches instantly for a
    passive device, but for an active-need device the challenger may not
    have actively scanned recently, so the handoff defers through the
    rescue and lands only past the accept time.
    """
    manager = get_manager()
    address = "44:44:33:11:23:77"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    weak_owner = generate_ble_device(address, "weak_owner_hci0")
    weak_owner_adv = generate_advertisement_data(
        local_name="weak_owner_hci0", service_uuids=[], rssi=-90
    )
    inject_advertisement_with_time_and_source(
        weak_owner, weak_owner_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 37.5
    manager.async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-95
    )
    # Comparable challenger of a weak owner just past stale: deferred,
    # episode started (no instant roaming handoff).
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is weak_owner
    assert manager._rescue_triggered[address] == start + 16
    # A rescue window covered the address; the handoff needs the accept
    # time passed and one full advertising interval since the trigger.
    manager._auto_scheduler._rescue_accept_after[address] = start + 21
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 27, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is comparable
    assert address not in manager._rescue_triggered
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_active_need_owner_reheard_invalidates_episode(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    The owner being heard again invalidates a rescue episode.

    A completion recorded for an old episode must not authorize an instant
    switch in a later stale episode; the owner re-hearing the device resets
    the state so the next episode starts fresh.
    """
    manager = get_manager()
    address = "44:44:33:11:23:63"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    # Episode starts.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    assert manager._rescue_triggered[address] == start + 16
    manager._auto_scheduler._rescue_accept_after[address] = start + 17
    # The owner re-hears the device: the episode is now moot.
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start + 18, HCI0_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    # Next stale episode: the old completion (start + 17) predates the
    # owner's last adv, so this must start a new episode, not switch.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 35, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    assert manager._rescue_triggered[address] == start + 35
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_active_need_retriggers_when_window_never_ran(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A rescue that never produced a window is re-triggered after the retry wait."""
    manager = get_manager()
    address = "44:44:33:11:23:64"
    start = 50.0
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 65, durably-gone = 162.5: room for the 30s retry.
    manager.async_set_fallback_availability_interval(address, 60)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    # A cdef class method cannot be patched in the compiled build, so
    # observe the trigger calls by swapping in a mock scheduler through
    # the writable _auto_scheduler slot. Only rejected challenger advs
    # flow while it is installed, so the winning-adv path that needs the
    # real scheduler is never hit.
    real_scheduler = manager._auto_scheduler
    mock_scheduler = Mock()
    mock_scheduler._requests_by_address = {address: {Mock()}}
    mock_scheduler._rescue_accept_after = {}
    manager._auto_scheduler = mock_scheduler
    try:
        # Episode starts: first trigger.
        inject_advertisement_with_time_and_source(
            comparable, comparable_adv, start + 70, HCI1_SOURCE_ADDRESS
        )
        assert mock_scheduler.trigger_rescue.call_count == 1
        # Within the retry wait: no second trigger.
        inject_advertisement_with_time_and_source(
            comparable, comparable_adv, start + 90, HCI1_SOURCE_ADDRESS
        )
        assert mock_scheduler.trigger_rescue.call_count == 1
        # Past the retry wait with no completion recorded: re-trigger.
        inject_advertisement_with_time_and_source(
            comparable, comparable_adv, start + 105, HCI1_SOURCE_ADDRESS
        )
        assert mock_scheduler.trigger_rescue.call_count == 2
        # The retry restarted the episode, so the next adv within the
        # retry wait does not re-trigger again.
        inject_advertisement_with_time_and_source(
            comparable, comparable_adv, start + 120, HCI1_SOURCE_ADDRESS
        )
        assert mock_scheduler.trigger_rescue.call_count == 2
        # And another full retry wait later it does.
        inject_advertisement_with_time_and_source(
            comparable, comparable_adv, start + 140, HCI1_SOURCE_ADDRESS
        )
        assert mock_scheduler.trigger_rescue.call_count == 3
    finally:
        manager._auto_scheduler = real_scheduler
    assert manager.async_ble_device_from_address(address, True) is strong


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
@pytest.mark.parametrize("debug", [True, False])
async def test_stale_active_need_comparable_active_challenger_defers(
    register_hci0_scanner: None,
    debug: bool,
) -> None:
    """
    A comparable ACTIVE challenger of a strong owner defers with grace.

    Its side of the rescue is covered immediately but the accept time
    keeps the standard grace, so the owner gets one re-hear window; only
    a challenger advertisement past the accept time takes ownership.
    Runs with debug logging both on and off to cover the log branches.
    """
    manager = get_manager()
    manager._debug = debug
    address = "44:44:33:11:23:67"
    cancel_active = manager.async_register_active_scan(address)
    active_scanner = FakeScanner(
        "AA:BB:CC:DD:EE:22",
        "hci2",
        requested_mode=BluetoothScanningMode.ACTIVE,
    )
    active_scanner.connectable = True
    cancel_scanner = manager.async_register_scanner(active_scanner, connection_slots=5)
    now = monotonic_time_coarse()
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, now - 16, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 37.5
    manager.async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci2")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci2", service_uuids=[], rssi=-60
    )
    # Just past the stale window: deferred, the challenger's side of the
    # rescue is covered with the accept grace.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, now, "AA:BB:CC:DD:EE:22"
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    assert manager._rescue_triggered[address] == now
    accept = manager._auto_scheduler._rescue_accept_after[address]
    assert accept >= now + RESCUE_SCAN_ACCEPT_SECONDS - 1
    # Within the grace window: still the owner.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, now + 2, "AA:BB:CC:DD:EE:22"
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    # Past the accept but within one advertising interval: still deferred.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, accept + 1, "AA:BB:CC:DD:EE:22"
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    # Past the accept and one full interval past the trigger: hand off.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, max(accept + 1, now + 11), "AA:BB:CC:DD:EE:22"
    )
    assert manager.async_ble_device_from_address(address, True) is comparable
    assert address not in manager._rescue_triggered
    cancel_active()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_active_need_weaker_active_challenger_defers() -> None:
    """
    A materially weaker ACTIVE challenger defers instead of stealing.

    Its side of the rescue counts as covered immediately, so it wins on
    its next advertisement only if the owner stays silent; the owner being
    heard again keeps the device where it is.
    """
    manager = get_manager()
    address = "44:44:33:11:23:75"
    cancel_active = manager.async_register_active_scan(address)
    owner_scanner = FakeScanner("AA:BB:CC:DD:EE:99", "hci9")
    owner_scanner.connectable = True
    active_scanner = FakeScanner(
        "AA:BB:CC:DD:EE:AA",
        "hci10",
        requested_mode=BluetoothScanningMode.ACTIVE,
    )
    active_scanner.connectable = True
    cancel_owner = manager.async_register_scanner(owner_scanner, connection_slots=5)
    cancel_challenger = manager.async_register_scanner(
        active_scanner, connection_slots=5
    )
    now = monotonic_time_coarse()
    strong = generate_ble_device(address, "strong_hci9")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci9", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, now - 16, "AA:BB:CC:DD:EE:99"
    )
    # stale_seconds = 15, durably-gone = 37.5
    manager.async_set_fallback_availability_interval(address, 10)

    weak = generate_ble_device(address, "weak_hci10")
    weak_adv = generate_advertisement_data(
        local_name="weak_hci10", service_uuids=[], rssi=-90
    )
    # Far weaker ACTIVE challenger just past the stale window: deferred,
    # its rescue side counts as covered with the accept grace.
    inject_advertisement_with_time_and_source(weak, weak_adv, now, "AA:BB:CC:DD:EE:AA")
    assert manager.async_ble_device_from_address(address, True) is strong
    assert manager._rescue_triggered[address] == now
    accept = manager._auto_scheduler._rescue_accept_after[address]
    assert accept >= now + RESCUE_SCAN_ACCEPT_SECONDS - 1
    # Within the grace window: still the owner.
    inject_advertisement_with_time_and_source(
        weak, weak_adv, now + 2, "AA:BB:CC:DD:EE:AA"
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    # Past the accept and one full interval past the trigger: hand off.
    inject_advertisement_with_time_and_source(
        weak, weak_adv, max(accept + 1, now + 11), "AA:BB:CC:DD:EE:AA"
    )
    assert manager.async_ble_device_from_address(address, True) is weak
    assert address not in manager._rescue_triggered
    cancel_active()
    cancel_owner()
    cancel_challenger()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_owner_paused_for_connection_hands_off_immediately(
    register_hci1_scanner: None,
) -> None:
    """
    An owner that paused scanning for a connection is not kept in arbitration.

    The #590 hold was reverted (issue #591): pinning ownership to a deaf
    scanner rejected fresh challenger data while recording nothing. A
    scanner that pauses scanning to connect hands its devices to any
    challenger immediately; the stale damping and the rescue flow only
    arbitrate between scanners that are still scanning.
    """
    manager = get_manager()
    address = "44:44:33:11:23:68"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    owner_scanner = FakeScanner("AA:BB:CC:DD:EE:33", "hci3")
    owner_scanner.connectable = True
    cancel_scanner = manager.async_register_scanner(owner_scanner, connection_slots=5)
    strong = generate_ble_device(address, "strong_hci3")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci3", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, "AA:BB:CC:DD:EE:33"
    )
    manager.async_set_fallback_availability_interval(address, 10)

    weak = generate_ble_device(address, "weak_hci1")
    weak_adv = generate_advertisement_data(
        local_name="weak_hci1", service_uuids=[], rssi=-90
    )
    with owner_scanner.connecting():
        assert owner_scanner.scanning is False
        # Not even stale (elapsed 1 < 15) and far weaker: hands off
        # immediately, and no rescue episode is started.
        inject_advertisement_with_time_and_source(
            weak, weak_adv, start + 1, HCI1_SOURCE_ADDRESS
        )
        assert manager.async_ble_device_from_address(address, True) is weak
        assert address not in manager._rescue_triggered
    cancel_active()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_active_need_retry_does_not_clobber_matured_accept(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    The retry never restarts an episode whose window already ran.

    Once an accept time is recorded, the episode is only waiting out the
    accept and interval gates; restarting it would push the trigger time
    forward and make the gates unreachable for slow advertisers.
    """
    manager = get_manager()
    address = "44:44:33:11:23:79"
    start = 50.0
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 35, durably-gone = 87.5
    manager.async_set_fallback_availability_interval(address, 30)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    real_scheduler = manager._auto_scheduler
    mock_scheduler = Mock()
    mock_scheduler._requests_by_address = {address: {Mock()}}
    mock_scheduler._rescue_accept_after = {}
    manager._auto_scheduler = mock_scheduler
    try:
        # Episode starts.
        inject_advertisement_with_time_and_source(
            comparable, comparable_adv, start + 36, HCI1_SOURCE_ADDRESS
        )
        assert mock_scheduler.trigger_rescue.call_count == 1
        assert manager._rescue_triggered[address] == start + 36
        # A window ran; its accept time is still in the future.
        mock_scheduler._rescue_accept_after[address] = start + 80
        # Past the retry wait, but the accept exists: no restart, the
        # trigger time is preserved so the gates can mature.
        inject_advertisement_with_time_and_source(
            comparable, comparable_adv, start + 70, HCI1_SOURCE_ADDRESS
        )
        assert mock_scheduler.trigger_rescue.call_count == 1
        assert manager._rescue_triggered[address] == start + 36
        assert manager.async_ble_device_from_address(address, True) is strong
    finally:
        manager._auto_scheduler = real_scheduler
        manager._rescue_triggered.pop(address, None)


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_stale_active_need_durably_gone_ends_episode(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Durably-gone still hands off even when the rescue window never completed."""
    manager = get_manager()
    address = "44:44:33:11:23:65"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    # stale_seconds = 15, durably-gone = 37.5
    manager.async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    assert address in manager._rescue_triggered
    # Past durably-gone with no rescue completion: hand off anyway.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 40, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is comparable
    assert address not in manager._rescue_triggered
    cancel_active()


class _AutoWindowScanner(FakeScanner):
    """AUTO-capable fake scanner recording windows with discoverable data."""

    def __init__(self, source: str, adapter: str, mode: BluetoothScanningMode) -> None:
        super().__init__(source, adapter, requested_mode=mode)
        self.connectable = True
        self.active_window_calls: list[float] = []
        self._discovered: dict[str, tuple[BLEDevice, AdvertisementData]] = {}

    async def async_request_active_window(self, duration: float) -> bool:
        self.active_window_calls.append(duration)
        return True

    @property
    def discovered_devices_and_advertisement_data(
        self,
    ) -> dict[str, tuple[BLEDevice, AdvertisementData]]:
        return self._discovered


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rescue_end_to_end_owner_mid_connect_fallback_window() -> None:
    """
    The full rescue chain resolves a mid-connect AUTO owner.

    The AUTO owner still reports scanning while a connect attempt is in
    progress, so the challenger's stale advertisement is deferred and a
    rescue is triggered. The owner's worker tick cannot flip the owner's
    radio, delegates the window to a fallback scanner, and records the
    accept time; the first challenger advertisement past it takes
    ownership.
    """
    manager = get_manager()
    sched = manager._auto_scheduler
    address = "44:44:33:11:23:69"
    cancel_active = manager.async_register_active_scan(address)
    owner = _AutoWindowScanner("AA:BB:CC:DD:EE:55", "hci5", BluetoothScanningMode.AUTO)
    fallback = _AutoWindowScanner(
        "AA:BB:CC:DD:EE:66", "hci6", BluetoothScanningMode.AUTO
    )
    challenger = _AutoWindowScanner(
        "AA:BB:CC:DD:EE:77", "hci7", BluetoothScanningMode.PASSIVE
    )
    cancels = [
        manager.async_register_scanner(scanner, connection_slots=5)
        for scanner in (owner, fallback, challenger)
    ]
    now = monotonic_time_coarse()
    strong = generate_ble_device(address, "strong")
    strong_adv = generate_advertisement_data(
        local_name="strong", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, now - 16, owner.source
    )
    # stale_seconds = 15, durably-gone = 37.5
    manager.async_set_fallback_availability_interval(address, 10)
    fallback._discovered[address] = (
        generate_ble_device(address, "x"),
        generate_advertisement_data(local_name="x", rssi=-70),
    )
    owner._add_connecting(address)
    try:
        weak = generate_ble_device(address, "weak")
        weak_adv = generate_advertisement_data(
            local_name="weak", service_uuids=[], rssi=-60
        )
        # Past the stale window: deferred, rescue triggered.
        inject_advertisement_with_time_and_source(
            weak, weak_adv, now, challenger.source
        )
        assert manager.async_ble_device_from_address(address, True) is strong
        assert manager._rescue_triggered[address] == now
        # The owner's worker tick delegates the rescue window to the
        # fallback scanner because the owner is mid-connect.
        await sched._workers[owner.source]._tick()
        assert owner.active_window_calls == []
        assert fallback.active_window_calls
        accept = sched._rescue_accept_after[address]
        assert accept >= now
        # First challenger adv past the accept time and one advertising
        # interval past the trigger: hand off.
        inject_advertisement_with_time_and_source(
            weak, weak_adv, max(accept + 1, now + 11), challenger.source
        )
        assert manager.async_ble_device_from_address(address, True) is weak
        assert address not in manager._rescue_triggered
    finally:
        owner._finished_connecting(address, connected=False)
        cancel_active()
        for cancel in cancels:
            cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rescue_episode_is_per_address_any_challenger_completes(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A rescue episode is keyed by address, not by the challenger.

    Challenger A starts the episode; once the accept time passes, a
    different challenger's advertisement completes the handoff.
    """
    manager = get_manager()
    address = "44:44:33:11:23:70"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    other = FakeScanner("AA:BB:CC:DD:EE:88", "hci8")
    other.connectable = True
    cancel_other = manager.async_register_scanner(other, connection_slots=5)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)

    challenger_a = generate_ble_device(address, "challenger_hci1")
    challenger_a_adv = generate_advertisement_data(
        local_name="challenger_hci1", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source(
        challenger_a, challenger_a_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    assert manager._rescue_triggered[address] == start + 16
    manager._auto_scheduler._rescue_accept_after[address] = start + 20
    challenger_b = generate_ble_device(address, "challenger_hci8")
    challenger_b_adv = generate_advertisement_data(
        local_name="challenger_hci8", service_uuids=[], rssi=-62
    )
    inject_advertisement_with_time_and_source(
        challenger_b, challenger_b_adv, start + 27, "AA:BB:CC:DD:EE:88"
    )
    assert manager.async_ble_device_from_address(address, True) is challenger_b
    assert address not in manager._rescue_triggered
    cancel_active()
    cancel_other()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_connectable_recheck_does_not_drive_rescue_episode(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """
    The connectable re-check never starts a rescue episode.

    All-history is owned by a fresh non-connectable source, so the
    all-history decision keeps without entering the stale branch; the
    connectable re-check then sees a stale connectable owner and denies
    the handoff, but with record_demotion=False it must not start an
    episode.
    """
    manager = get_manager()
    address = "44:44:33:11:23:71"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    connectable_owner = generate_ble_device(address, "conn_hci0")
    connectable_owner_adv = generate_advertisement_data(
        local_name="conn_hci0", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source(
        connectable_owner, connectable_owner_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)
    # A much stronger non-connectable source takes all-history on the
    # RSSI path; the connectable history stays with hci0.
    nc_device = generate_ble_device(address, "nc")
    nc_adv = generate_advertisement_data(local_name="nc", service_uuids=[], rssi=-30)
    inject_advertisement_with_time_and_source_connectable(
        nc_device, nc_adv, start + 10, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
    )
    assert manager.async_ble_device_from_address(address, False) is nc_device
    assert manager.async_ble_device_from_address(address, True) is connectable_owner
    # A weak connectable challenger: all-history keeps (fresh strong
    # owner); the connectable re-check hits the stale branch and denies,
    # and must not start an episode.
    challenger = generate_ble_device(address, "challenger_hci1")
    challenger_adv = generate_advertisement_data(
        local_name="challenger_hci1", service_uuids=[], rssi=-80
    )
    inject_advertisement_with_time_and_source(
        challenger, challenger_adv, start + 17, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, False) is nc_device
    assert manager.async_ble_device_from_address(address, True) is connectable_owner
    assert address not in manager._rescue_triggered
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_connectable_recheck_roams_active_need_device_at_stale(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """
    The connectable re-check keeps the roaming rule for active-need devices.

    Connection routing cares about liveness, not scan-response freshness:
    when the weak connectable owner goes silent, the connectable history
    must repoint to a comparable live challenger at the stale window
    instead of routing connect attempts at a dead radio until durably
    gone, and it must not drive rescue episode state.
    """
    manager = get_manager()
    address = "44:44:33:11:23:78"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address)
    connectable_owner = generate_ble_device(address, "conn_hci0")
    connectable_owner_adv = generate_advertisement_data(
        local_name="conn_hci0", service_uuids=[], rssi=-80
    )
    inject_advertisement_with_time_and_source(
        connectable_owner, connectable_owner_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)
    # A much stronger non-connectable source takes all-history on the
    # RSSI path; the connectable history stays with hci0.
    nc_device = generate_ble_device(address, "nc")
    nc_adv = generate_advertisement_data(local_name="nc", service_uuids=[], rssi=-30)
    inject_advertisement_with_time_and_source_connectable(
        nc_device, nc_adv, start + 10, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
    )
    assert manager.async_ble_device_from_address(address, True) is connectable_owner
    # A comparable connectable challenger of the weak owner within the
    # roam gate: the connectable history is kept (single reception miss).
    challenger = generate_ble_device(address, "challenger_hci1")
    challenger_adv = generate_advertisement_data(
        local_name="challenger_hci1", service_uuids=[], rssi=-85
    )
    inject_advertisement_with_time_and_source(
        challenger, challenger_adv, start + 17, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is connectable_owner
    # Past the roam gate (1.5 * 15 = 22.5 since the connectable owner's
    # last adv): all-history keeps (fresh strong NC owner), but the
    # connectable re-check roams to the live challenger.
    inject_advertisement_with_time_and_source(
        challenger, challenger_adv, start + 24, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, False) is nc_device
    assert manager.async_ble_device_from_address(address, True) is challenger
    assert address not in manager._rescue_triggered
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rescue_registration_is_case_normalized(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A lowercase active-scan registration still drives the rescue flow."""
    manager = get_manager()
    address = "44:44:33:11:23:72"
    start = 50.0
    cancel_active = manager.async_register_active_scan(address.lower())
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)

    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    # Deferred (episode started), not handed off: the lowercase
    # registration matched the uppercase advertisement address.
    assert manager.async_ble_device_from_address(address, True) is strong
    assert manager._rescue_triggered[address] == start + 16
    cancel_active()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rescue_accept_time_boundaries(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    The accept gates are accept_after >= pending and new.time > accept_after.

    An advertisement at exactly the accept time stays deferred (strict
    greater-than); an accept time equal to the trigger time counts
    (greater-or-equal).
    """
    manager = get_manager()
    start = 50.0
    manager_sched = manager._auto_scheduler

    # Part 1: adv at exactly the accept time stays deferred.
    address = "44:44:33:11:23:73"
    cancel_a = manager.async_register_active_scan(address)
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)
    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    manager_sched._rescue_accept_after[address] = start + 20
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 20, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    # Past the accept but within one advertising interval of the trigger:
    # still deferred.
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 24, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    cancel_a()

    # Part 2: an accept time equal to the trigger time counts.
    address = "44:44:33:11:23:74"
    cancel_b = manager.async_register_active_scan(address)
    strong2 = generate_ble_device(address, "strong2_hci0")
    strong2_adv = generate_advertisement_data(
        local_name="strong2_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong2, strong2_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)
    comparable2 = generate_ble_device(address, "comparable2_hci1")
    comparable2_adv = generate_advertisement_data(
        local_name="comparable2_hci1", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source(
        comparable2, comparable2_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    manager_sched._rescue_accept_after[address] = start + 16
    inject_advertisement_with_time_and_source(
        comparable2, comparable2_adv, start + 27, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is comparable2
    cancel_b()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_passive_stale_arbitration_clears_orphaned_episode(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A device that lost its active-scan need drops its episode on arbitration.

    The orphaned entry must not linger; it would keep the scheduler's
    no-episode fast path off for every window dispatch.
    """
    manager = get_manager()
    address = "44:44:33:11:23:76"
    start = 50.0
    strong = generate_ble_device(address, "strong_hci0")
    strong_adv = generate_advertisement_data(
        local_name="strong_hci0", service_uuids=[], rssi=-50
    )
    inject_advertisement_with_time_and_source(
        strong, strong_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)
    # Episode left behind by an active-scan need that was since unregistered.
    manager._rescue_triggered[address] = start

    weak = generate_ble_device(address, "weak_hci1")
    weak_adv = generate_advertisement_data(
        local_name="weak_hci1", service_uuids=[], rssi=-90
    )
    # Weaker passive challenger past stale: kept, and the orphaned
    # episode is cleaned up.
    inject_advertisement_with_time_and_source(
        weak, weak_adv, start + 16, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is strong
    assert address not in manager._rescue_triggered


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_clear_advertisement_history_clears_rescue_state(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """async_clear_advertisement_history drops any in-flight rescue episode."""
    manager = get_manager()
    address = "44:44:33:11:23:66"
    manager._rescue_triggered[address] = 123.0
    manager.async_clear_advertisement_history(address)
    assert address not in manager._rescue_triggered


def _rssi_adv(rssi: int) -> AdvertisementData:
    return generate_advertisement_data(
        local_name="smoothing", service_uuids=[], rssi=rssi
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_ignores_single_spike(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A one-off RSSI spike from a challenger does not flip a stationary owner.

    Instantaneously the spike clears the 16 dB threshold, but the smoothed
    per-source RSSI does not, so ownership stays put.
    """
    manager = get_manager()
    address = "44:44:33:11:23:50"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    # Challenger first seen weaker (-60), so it enters the smoothing bucket.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-60), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is owner

    # Single spike to -30 (instantaneously 20 dB stronger than the owner):
    # smoothed hci1 = 0.3*-30 + 0.7*-60 = -51, still below -50 + threshold,
    # so it must NOT switch.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-30), t + 2, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is owner


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_switches_on_sustained_stronger(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A sustained stronger challenger wins once its smoothed RSSI crosses."""
    manager = get_manager()
    address = "44:44:33:11:23:51"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-55), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is owner

    # Sustained -20 (30 dB stronger): the smoothed value climbs past the
    # threshold after a few samples and ownership flips.
    for i in range(8):
        inject_advertisement_with_time_and_source(
            challenger, _rssi_adv(-20), t + 2 + i, HCI1_SOURCE_ADDRESS
        )
    assert manager.async_ble_device_from_address(address, True) is challenger


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_first_sighting_switches_immediately(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A first-seen challenger with a real margin switches at once (instantaneous)."""
    manager = get_manager()
    address = "44:44:33:11:23:52"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    # No prior smoothed history for the challenger: it seeds at its
    # instantaneous -20, which is a genuine 30 dB margin, so it wins now.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-20), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is challenger


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_bucket_evicted_with_history(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """The smoothed-RSSI bucket is allocated cross-source and cleared with history."""
    manager = get_manager()
    address = "44:44:33:11:23:53"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    # Single source so far: no bucket allocated.
    assert address not in manager._smoothed_rssi
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-60), t + 1, HCI1_SOURCE_ADDRESS
    )
    # Cross-source seen: bucket now holds both sources.
    assert set(manager._smoothed_rssi[address]) == {
        HCI0_SOURCE_ADDRESS,
        HCI1_SOURCE_ADDRESS,
    }

    manager.async_clear_advertisement_history(address)
    assert address not in manager._smoothed_rssi


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_source_evicted_on_unregister(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Unregistering a scanner drops its source from every smoothed bucket."""
    manager = get_manager()
    address = "44:44:33:11:23:54"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-60), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert HCI1_SOURCE_ADDRESS in manager._smoothed_rssi[address]

    def _unregister(source: str) -> None:
        for scanner in list(manager._sources.values()):
            if scanner.source == source:
                manager._async_unregister_scanner_internal(
                    manager._connectable_scanners, scanner, None
                )

    _unregister(HCI1_SOURCE_ADDRESS)
    # One source remains, so the bucket survives without the dropped source.
    assert HCI1_SOURCE_ADDRESS not in manager._smoothed_rssi[address]
    assert HCI0_SOURCE_ADDRESS in manager._smoothed_rssi[address]

    # Dropping the last source empties the bucket; the address is removed so
    # the map can return to truly empty and re-enable the proxy-free fast path.
    _unregister(HCI0_SOURCE_ADDRESS)
    assert address not in manager._smoothed_rssi
    assert not manager._smoothed_rssi


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_skips_unregistered_old_source(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A new bucket is not seeded against a source that has unregistered.

    An old source lingers in _all_history after it unregisters (the
    unavailable sweep clears it later); seeding its stale RSSI would
    reintroduce the source the unregister cleanup just dropped.
    """
    manager = get_manager()
    address = "44:44:33:11:23:55"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    # Seen from hci0 only, so no bucket exists yet.
    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    assert address not in manager._smoothed_rssi

    # hci0 unregisters, but its advertisement lingers in _all_history.
    for scanner in list(manager._sources.values()):
        if scanner.source == HCI0_SOURCE_ADDRESS:
            manager._async_unregister_scanner_internal(
                manager._connectable_scanners, scanner, None
            )
    assert manager._all_history[address].source == HCI0_SOURCE_ADDRESS

    # hci1 now advertises; the dead hci0 source must not be seeded, so no
    # bucket is created for what is now effectively a single-source device.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-60), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert address not in manager._smoothed_rssi


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_ignores_missing_rssi(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A dropped RSSI (0) is not folded into the smoothed average.

    Proxies occasionally report no RSSI. Folding NO_RSSI_VALUE (-127) into the
    EWMA would poison the value and, because the average remembers it, drag it
    down for several adverts, manufacturing phantom weak readings. A no-RSSI
    advert must instead keep the last good smoothed value and write nothing.
    """
    manager = get_manager()
    address = "44:44:33:11:23:5A"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    # First cross-source sighting seeds the bucket at the real reading.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-45), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert manager._smoothed_rssi[address][HCI1_SOURCE_ADDRESS] == -45

    # A burst of no-RSSI adverts must leave the smoothed value pinned, not walk
    # it toward -127.
    for i in range(3):
        inject_advertisement_with_time_and_source(
            challenger, _rssi_adv(0), t + 2 + i, HCI1_SOURCE_ADDRESS
        )
    assert manager._smoothed_rssi[address][HCI1_SOURCE_ADDRESS] == -45
    # The owner is unaffected by the dropped readings.
    assert manager.async_ble_device_from_address(address, True) is owner

    # A new source whose very first advert has no RSSI is not seeded into the
    # existing bucket (it loses arbitration via NO_RSSI_VALUE instead).
    third = generate_ble_device(address, "third_hci2")
    inject_advertisement_with_time_and_source(third, _rssi_adv(0), t + 6, "hci2")
    assert "hci2" not in manager._smoothed_rssi[address]
    assert manager.async_ble_device_from_address(address, True) is owner


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_smoothing_no_bucket_seeded_from_missing_rssi(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A no-RSSI first cross-source sighting does not seed or steal ownership.

    The bucket is seeded from the existing owner only; the no-RSSI source is
    left unseeded so it loses arbitration (NO_RSSI_VALUE) and the owner is kept,
    rather than priming the average with -127 or taking ownership with no
    signal. The source's next real advert seeds it cleanly.
    """
    manager = get_manager()
    address = "44:44:33:11:23:5B"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    # First cross-source advert has no RSSI: the challenger is not seeded and
    # does not take ownership.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(0), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert manager._smoothed_rssi[address] == {HCI0_SOURCE_ADDRESS: -50}
    assert manager.async_ble_device_from_address(address, True) is owner

    # A later real reading seeds the challenger cleanly.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-45), t + 2, HCI1_SOURCE_ADDRESS
    )
    assert manager._smoothed_rssi[address] == {
        HCI0_SOURCE_ADDRESS: -50,
        HCI1_SOURCE_ADDRESS: -45,
    }


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_deadband_does_not_slow_one_way_move(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A fresh challenger still takes ownership at the plain threshold.

    The deadband only applies to a source reclaiming ownership it was just
    demoted from; a challenger that has never owned the address pays only
    ADV_RSSI_SWITCH_THRESHOLD (16 dB), so a 17 dB one-way move is not slowed.
    The demoted owner is recorded for the asymmetric reclaim check.
    """
    manager = get_manager()
    address = "44:44:33:11:23:56"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    # 17 dB stronger and never previously the owner: switches on the plain
    # 16 dB threshold, no deadband.
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-33), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is challenger
    # hci0 was demoted, so a quick reclaim by it now faces the deadband.
    assert HCI0_SOURCE_ADDRESS in manager._demoted_sources[address]

    # Per-address eviction clears the reclaim record.
    manager.async_clear_advertisement_history(address)
    assert address not in manager._demoted_sources


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_deadband_damps_reclaim(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A just-demoted source must clear THRESHOLD + DEADBAND to reclaim ownership.

    hci0 owns, hci1 takes over (one-way, plain threshold), then hci0 tries to
    reclaim: a 20 dB margin sits inside the 16 + 6 deadband and must not switch
    back, while a sustained 24 dB margin clears it and reclaims. Without the
    asymmetric deadband the 20 dB reclaim would flip ownership immediately.
    """
    manager = get_manager()
    address = "44:44:33:11:23:57"
    t = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    challenger = generate_ble_device(address, "challenger_hci1")

    inject_advertisement_with_time_and_source(
        owner, _rssi_adv(-50), t, HCI0_SOURCE_ADDRESS
    )
    # hci1 takes over (fresh challenger, plain 16 dB threshold).
    inject_advertisement_with_time_and_source(
        challenger, _rssi_adv(-30), t + 1, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is challenger
    assert HCI0_SOURCE_ADDRESS in manager._demoted_sources[address]

    # hci0 reclaims at a sustained 20 dB margin (smoothed converges to -10 vs
    # hci1's -30): inside the 16 + 6 deadband, so ownership stays with hci1.
    for i in range(15):
        inject_advertisement_with_time_and_source(
            owner, _rssi_adv(-10), t + 2 + i, HCI0_SOURCE_ADDRESS
        )
    assert manager.async_ble_device_from_address(address, True) is challenger

    # A sustained 24 dB margin (smoothed converges to -6) clears the deadband
    # and hci0 reclaims.
    for i in range(15):
        inject_advertisement_with_time_and_source(
            owner, _rssi_adv(-6), t + 20 + i, HCI0_SOURCE_ADDRESS
        )
    assert manager.async_ble_device_from_address(address, True) is owner
    # The reclaim demotes hci1 in turn.
    assert HCI1_SOURCE_ADDRESS in manager._demoted_sources[address]

    # Per-source eviction on unregister drops the reclaim record for that source.
    for scanner in list(manager._sources.values()):
        if scanner.source == HCI1_SOURCE_ADDRESS:
            manager._async_unregister_scanner_internal(
                manager._connectable_scanners, scanner, None
            )
    assert address not in manager._demoted_sources


def _assert_nway_reclaim_damped(address: str, sources: list[str]) -> None:
    """
    Drive ownership through every source in order, then reclaim from the first.

    Each current owner is faded so the next fresh source takes over, which
    leaves every earlier owner in the demoted set. The first source then
    reclaims: a sustained 19 dB margin (inside 16 + 6) must not switch because
    it is still demoted, while a sustained 25 dB margin clears the deadband and
    wins. Single-slot hysteresis (only the most-recent loser) would let the
    first source back at the plain 16 dB, so this fails without the set.
    """
    manager = get_manager()
    devices = [generate_ble_device(address, f"dev_{source}") for source in sources]
    now = 50.0
    inject_advertisement_with_time_and_source(
        devices[0], _rssi_adv(-40), now, sources[0]
    )
    for k in range(1, len(sources)):
        for _ in range(12):
            now += 1
            inject_advertisement_with_time_and_source(
                devices[k - 1], _rssi_adv(-60), now, sources[k - 1]
            )
        now += 1
        inject_advertisement_with_time_and_source(
            devices[k], _rssi_adv(-40), now, sources[k]
        )
    assert manager.async_ble_device_from_address(address, True) is devices[-1]
    assert manager._demoted_sources[address] == set(sources[:-1])

    # Reclaim inside the deadband: blocked because the first source is demoted.
    for _ in range(15):
        now += 1
        inject_advertisement_with_time_and_source(
            devices[0], _rssi_adv(-21), now, sources[0]
        )
    assert manager.async_ble_device_from_address(address, True) is devices[-1]

    # Reclaim past the deadband: wins.
    for _ in range(15):
        now += 1
        inject_advertisement_with_time_and_source(
            devices[0], _rssi_adv(-15), now, sources[0]
        )
    assert manager.async_ble_device_from_address(address, True) is devices[0]


def _register_connectable_source(source: str) -> Callable[[], None]:
    scanner = FakeScanner(source, source)
    scanner.connectable = True
    return get_manager().async_register_scanner(scanner, connection_slots=5)


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_deadband_damps_three_way_reclaim(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A reclaim after a 3-way bounce is still charged the deadband."""
    cancel = _register_connectable_source("hci2")
    try:
        _assert_nway_reclaim_damped(
            "44:44:33:11:23:5C",
            [HCI0_SOURCE_ADDRESS, HCI1_SOURCE_ADDRESS, "hci2"],
        )
    finally:
        cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_deadband_damps_four_way_reclaim(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A reclaim by the earliest owner after a 4-way bounce still pays the deadband."""
    cancels = [
        _register_connectable_source("hci2"),
        _register_connectable_source("hci3"),
    ]
    try:
        _assert_nway_reclaim_damped(
            "44:44:33:11:23:5D",
            [HCI0_SOURCE_ADDRESS, HCI1_SOURCE_ADDRESS, "hci2", "hci3"],
        )
    finally:
        for cancel in cancels:
            cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_deadband_not_charged_after_stale_handoff(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A stale-path handoff records no demotion, so the owner reclaims at THRESHOLD.

    The deadband must only damp active RSSI ping-pong; a weak owner that goes
    silent and is taken over on the stale path must not then be charged the
    deadband to recover, which would leave the rightful owner stuck on a weaker
    proxy (the regression #570/#580 guard against). Only an active RSSI switch
    records a demotion.
    """
    manager = get_manager()
    address = "44:44:33:11:23:58"
    start = 50.0
    owner = generate_ble_device(address, "owner_hci0")
    owner_adv = generate_advertisement_data(
        local_name="owner_hci0", service_uuids=[], rssi=-90
    )
    inject_advertisement_with_time_and_source(
        owner, owner_adv, start, HCI0_SOURCE_ADDRESS
    )
    manager.async_set_fallback_availability_interval(address, 10)

    # Weak owner goes silent; a comparable (weaker) scanner takes over on
    # the stale path once the roam gate elapsed, not the active RSSI path.
    comparable = generate_ble_device(address, "comparable_hci1")
    comparable_adv = generate_advertisement_data(
        local_name="comparable_hci1", service_uuids=[], rssi=-95
    )
    inject_advertisement_with_time_and_source(
        comparable, comparable_adv, start + 23, HCI1_SOURCE_ADDRESS
    )
    assert manager.async_ble_device_from_address(address, True) is comparable
    # The stale handoff is not an RSSI-path switch, so no reclaim penalty is set.
    assert address not in manager._demoted_sources


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_rssi_deadband_connectable_recheck_records_no_demotion(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A connectable re-check switch does not record an all-history demotion.

    When the best (all-history) advertisement stays put but the connectable
    history switches sources on RSSI, that switch must not write to
    _demoted_sources; it is not an all-history ownership change, so a future
    challenger of the all-history owner is not wrongly treated as a reclaim.
    """
    manager = get_manager()
    address = "44:44:33:11:23:59"
    now = 50.0
    # hci1 owns the best (all-history) path with a strong non-connectable adv.
    best = generate_ble_device(address, "best_hci1")
    inject_advertisement_with_time_and_source_connectable(
        best, _rssi_adv(-30), now, HCI1_SOURCE_ADDRESS, False
    )
    # hci0 is the only connectable path, but weak.
    weak_conn = generate_ble_device(address, "weak_conn_hci0")
    inject_advertisement_with_time_and_source_connectable(
        weak_conn, _rssi_adv(-90), now + 1, HCI0_SOURCE_ADDRESS, True
    )
    assert manager.async_ble_device_from_address(address, True) is weak_conn

    # A third source sends a much stronger connectable adv: it loses the
    # all-history compare to hci1 but wins the connectable re-check over hci0.
    strong_conn = generate_ble_device(address, "strong_conn_hci2")
    inject_advertisement_with_time_and_source_connectable(
        strong_conn, _rssi_adv(-50), now + 2, "hci2", True
    )
    # all-history owner unchanged; connectable history switched to the new path.
    assert manager.async_ble_device_from_address(address, False) is best
    assert manager.async_ble_device_from_address(address, True) is strong_conn
    # The connectable-only switch records no all-history demotion.
    assert address not in manager._demoted_sources


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_switching_adapters_based_on_rssi_connectable_to_non_connectable(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Test switching adapters based on rssi from connectable to non connectable."""
    address = "44:44:33:11:23:45"
    now = time.monotonic()
    switchbot_device_poor_signal = generate_ble_device(address, "wohand_poor_signal")
    switchbot_adv_poor_signal = generate_advertisement_data(
        local_name="wohand_poor_signal", service_uuids=[], rssi=-100
    )
    inject_advertisement_with_time_and_source_connectable(
        switchbot_device_poor_signal,
        switchbot_adv_poor_signal,
        now,
        HCI0_SOURCE_ADDRESS,
        True,
    )

    assert (
        get_manager().async_ble_device_from_address(address, False)
        is switchbot_device_poor_signal
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )
    switchbot_device_good_signal = generate_ble_device(address, "wohand_good_signal")
    switchbot_adv_good_signal = generate_advertisement_data(
        local_name="wohand_good_signal", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source_connectable(
        switchbot_device_good_signal,
        switchbot_adv_good_signal,
        now,
        "hci1",
        False,
    )

    assert (
        get_manager().async_ble_device_from_address(address, False)
        is switchbot_device_good_signal
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )
    inject_advertisement_with_time_and_source_connectable(
        switchbot_device_good_signal,
        switchbot_adv_poor_signal,
        now,
        "hci0",
        False,
    )
    assert (
        get_manager().async_ble_device_from_address(address, False)
        is switchbot_device_good_signal
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )
    switchbot_device_excellent_signal = generate_ble_device(
        address, "wohand_excellent_signal"
    )
    switchbot_adv_excellent_signal = generate_advertisement_data(
        local_name="wohand_excellent_signal", service_uuids=[], rssi=-25
    )

    inject_advertisement_with_time_and_source_connectable(
        switchbot_device_excellent_signal,
        switchbot_adv_excellent_signal,
        now,
        "hci2",
        False,
    )
    assert (
        get_manager().async_ble_device_from_address(address, False)
        is switchbot_device_excellent_signal
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_connectable_advertisement_can_be_retrieved_best_path_is_non_connectable(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    Test we can still get a connectable BLEDevice when the best path is non-connectable.

    In this case the device is closer to a non-connectable scanner, but the
    at least one connectable scanner has the device in range.
    """
    address = "44:44:33:11:23:45"
    now = time.monotonic()
    switchbot_device_good_signal = generate_ble_device(address, "wohand_good_signal")
    switchbot_adv_good_signal = generate_advertisement_data(
        local_name="wohand_good_signal", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_time_and_source_connectable(
        switchbot_device_good_signal,
        switchbot_adv_good_signal,
        now,
        HCI1_SOURCE_ADDRESS,
        False,
    )

    assert (
        get_manager().async_ble_device_from_address(address, False)
        is switchbot_device_good_signal
    )
    assert get_manager().async_ble_device_from_address(address, True) is None

    switchbot_device_poor_signal = generate_ble_device(address, "wohand_poor_signal")
    switchbot_adv_poor_signal = generate_advertisement_data(
        local_name="wohand_poor_signal", service_uuids=[], rssi=-100
    )
    inject_advertisement_with_time_and_source_connectable(
        switchbot_device_poor_signal,
        switchbot_adv_poor_signal,
        now,
        HCI0_SOURCE_ADDRESS,
        True,
    )

    assert (
        get_manager().async_ble_device_from_address(address, False)
        is switchbot_device_good_signal
    )
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_switching_adapters_when_one_goes_away(
    register_hci0_scanner: None,
) -> None:
    """Test switching adapters when one goes away."""
    cancel_hci2 = get_manager().async_register_scanner(FakeScanner("hci2", "hci2"))

    address = "44:44:33:11:23:45"

    switchbot_device_good_signal = generate_ble_device(address, "wohand_good_signal")
    switchbot_adv_good_signal = generate_advertisement_data(
        local_name="wohand_good_signal", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_source(
        switchbot_device_good_signal, switchbot_adv_good_signal, "hci2"
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    switchbot_device_poor_signal = generate_ble_device(address, "wohand_poor_signal")
    switchbot_adv_poor_signal = generate_advertisement_data(
        local_name="wohand_poor_signal", service_uuids=[], rssi=-100
    )
    inject_advertisement_with_source(
        switchbot_device_poor_signal,
        switchbot_adv_poor_signal,
        HCI0_SOURCE_ADDRESS,
    )

    # We want to prefer the good signal when we have options
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    cancel_hci2()

    inject_advertisement_with_source(
        switchbot_device_poor_signal,
        switchbot_adv_poor_signal,
        HCI0_SOURCE_ADDRESS,
    )

    # Now that hci2 is gone, we should prefer the poor signal
    # since no poor signal is better than no signal
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_switching_adapters_when_one_stop_scanning(
    register_hci0_scanner: None,
) -> None:
    """Test switching adapters when stops scanning."""
    hci2_scanner = FakeScanner("hci2", "hci2")
    cancel_hci2 = get_manager().async_register_scanner(hci2_scanner)

    address = "44:44:33:11:23:45"

    switchbot_device_good_signal = generate_ble_device(address, "wohand_good_signal")
    switchbot_adv_good_signal = generate_advertisement_data(
        local_name="wohand_good_signal", service_uuids=[], rssi=-60
    )
    inject_advertisement_with_source(
        switchbot_device_good_signal, switchbot_adv_good_signal, "hci2"
    )

    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    switchbot_device_poor_signal = generate_ble_device(address, "wohand_poor_signal")
    switchbot_adv_poor_signal = generate_advertisement_data(
        local_name="wohand_poor_signal", service_uuids=[], rssi=-100
    )
    inject_advertisement_with_source(
        switchbot_device_poor_signal,
        switchbot_adv_poor_signal,
        HCI0_SOURCE_ADDRESS,
    )

    # We want to prefer the good signal when we have options
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_good_signal
    )

    hci2_scanner.scanning = False

    inject_advertisement_with_source(
        switchbot_device_poor_signal,
        switchbot_adv_poor_signal,
        HCI0_SOURCE_ADDRESS,
    )

    # Now that hci2 has stopped scanning, we should prefer the poor signal
    # since poor signal is better than no signal
    assert (
        get_manager().async_ble_device_from_address(address, True)
        is switchbot_device_poor_signal
    )

    cancel_hci2()


@pytest.mark.usefixtures("enable_bluetooth", "macos_adapter")
@pytest.mark.asyncio
async def test_set_fallback_interval_small() -> None:
    """Test we can set the fallback advertisement interval."""
    assert (
        get_manager().async_get_fallback_availability_interval("44:44:33:11:23:12")
        is None
    )

    get_manager().async_set_fallback_availability_interval("44:44:33:11:23:12", 2.0)
    assert (
        get_manager().async_get_fallback_availability_interval("44:44:33:11:23:12")
        == 2.0
    )

    start_monotonic_time = time.monotonic()
    switchbot_device = generate_ble_device("44:44:33:11:23:12", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand", service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"]
    )
    switchbot_device_went_unavailable = False

    inject_advertisement_with_time_and_source(
        switchbot_device,
        switchbot_adv,
        start_monotonic_time,
        SOURCE_LOCAL,
    )

    def _switchbot_device_unavailable_callback(
        _address: BluetoothServiceInfoBleak,
    ) -> None:
        """Switchbot device unavailable callback."""
        nonlocal switchbot_device_went_unavailable
        switchbot_device_went_unavailable = True

    assert (
        get_manager().async_get_learned_advertising_interval("44:44:33:11:23:12")
        is None
    )

    switchbot_device_unavailable_cancel = get_manager().async_track_unavailable(
        _switchbot_device_unavailable_callback,
        switchbot_device.address,
        connectable=False,
    )

    monotonic_now = start_monotonic_time + 2
    with patch_bluetooth_time(
        monotonic_now + UNAVAILABLE_TRACK_SECONDS,
    ):
        async_fire_time_changed(utcnow() + timedelta(seconds=UNAVAILABLE_TRACK_SECONDS))
        await asyncio.sleep(0)

    assert switchbot_device_went_unavailable is True
    switchbot_device_unavailable_cancel()

    # We should forget fallback interval after it expires
    assert (
        get_manager().async_get_fallback_availability_interval("44:44:33:11:23:12")
        is None
    )


@pytest.mark.usefixtures("enable_bluetooth", "macos_adapter")
@pytest.mark.asyncio
async def test_set_fallback_interval_big() -> None:
    """Test we can set the fallback advertisement interval."""
    assert (
        get_manager().async_get_fallback_availability_interval("44:44:33:11:23:12")
        is None
    )

    # Force the interval to be really big and check it doesn't expire using
    # the default timeout of 900 seconds.

    get_manager().async_set_fallback_availability_interval(
        "44:44:33:11:23:12", 604800.0
    )
    assert (
        get_manager().async_get_fallback_availability_interval("44:44:33:11:23:12")
        == 604800.0
    )

    start_monotonic_time = time.monotonic()
    switchbot_device = generate_ble_device("44:44:33:11:23:12", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand", service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"]
    )
    switchbot_device_went_unavailable = False

    inject_advertisement_with_time_and_source(
        switchbot_device,
        switchbot_adv,
        start_monotonic_time,
        SOURCE_LOCAL,
    )

    def _switchbot_device_unavailable_callback(
        _address: BluetoothServiceInfoBleak,
    ) -> None:
        """Switchbot device unavailable callback."""
        nonlocal switchbot_device_went_unavailable
        switchbot_device_went_unavailable = True

    assert (
        get_manager().async_get_learned_advertising_interval("44:44:33:11:23:12")
        is None
    )

    switchbot_device_unavailable_cancel = get_manager().async_track_unavailable(
        _switchbot_device_unavailable_callback,
        switchbot_device.address,
        connectable=False,
    )

    # Check that device hasn't expired after a day

    monotonic_now = start_monotonic_time + 86400
    with patch_bluetooth_time(
        monotonic_now + UNAVAILABLE_TRACK_SECONDS,
    ):
        async_fire_time_changed(utcnow() + timedelta(seconds=UNAVAILABLE_TRACK_SECONDS))
        await asyncio.sleep(0)

    assert switchbot_device_went_unavailable is False

    # Try again after it has expired

    monotonic_now = start_monotonic_time + 604800
    with patch_bluetooth_time(
        monotonic_now + UNAVAILABLE_TRACK_SECONDS,
    ):
        async_fire_time_changed(utcnow() + timedelta(seconds=UNAVAILABLE_TRACK_SECONDS))
        await asyncio.sleep(0)

    assert switchbot_device_went_unavailable is True

    switchbot_device_unavailable_cancel()  # type: ignore[unreachable]

    # We should forget fallback interval after it expires
    assert (
        get_manager().async_get_fallback_availability_interval("44:44:33:11:23:12")
        is None
    )


@pytest.mark.asyncio
async def test_subclassing_bluetooth_manager(caplog: pytest.LogCaptureFixture) -> None:
    """Test subclassing BluetoothManager."""
    slot_manager = BleakSlotManager()
    bluetooth_adapters = FakeBluetoothAdapters()

    class TestBluetoothManager(BluetoothManager):
        """
        Test class for BluetoothManager.

        This class implements _discover_service_info.
        """

        def _discover_service_info(
            self, service_info: BluetoothServiceInfoBleak
        ) -> None:
            """
            Discover a new service info.

            This method is intended to be overridden by subclasses.
            """

    TestBluetoothManager(bluetooth_adapters, slot_manager)
    assert "does not implement _discover_service_info" not in caplog.text

    class TestBluetoothManager2(BluetoothManager):
        """
        Test class for BluetoothManager.

        This class does not implement _discover_service_info.
        """

    TestBluetoothManager2(bluetooth_adapters, slot_manager)
    assert "does not implement _discover_service_info" in caplog.text


@pytest.mark.asyncio
async def test_is_operating_degraded_on_linux_with_mgmt() -> None:
    """Test is_operating_degraded returns False on Linux with mgmt control."""
    mock_bluetooth_adapters = FakeBluetoothAdapters()
    manager = BluetoothManager(
        mock_bluetooth_adapters,
        slot_manager=Mock(),
    )

    with (
        patch("habluetooth.manager.IS_LINUX", True),
        patch.object(manager, "_mgmt_ctl", Mock()),
    ):
        # Mock mgmt_ctl being available
        assert manager.is_operating_degraded() is False


@pytest.mark.asyncio
async def test_is_operating_degraded_on_linux_without_mgmt() -> None:
    """Test is_operating_degraded returns True on Linux without mgmt control."""
    mock_bluetooth_adapters = FakeBluetoothAdapters()
    manager = BluetoothManager(
        mock_bluetooth_adapters,
        slot_manager=Mock(),
    )

    with patch("habluetooth.manager.IS_LINUX", True):
        # mgmt_ctl is None by default
        assert manager._mgmt_ctl is None
        assert manager.is_operating_degraded() is True


@pytest.mark.asyncio
async def test_is_operating_degraded_on_non_linux() -> None:
    """Test is_operating_degraded returns False on non-Linux systems."""
    mock_bluetooth_adapters = FakeBluetoothAdapters()
    manager = BluetoothManager(
        mock_bluetooth_adapters,
        slot_manager=Mock(),
    )

    with patch("habluetooth.manager.IS_LINUX", False):
        # Should return False regardless of mgmt_ctl state
        assert manager.is_operating_degraded() is False

        # Even with mgmt_ctl set
        manager._mgmt_ctl = Mock()
        assert manager.is_operating_degraded() is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("adapters", "expected_level"),
    [
        pytest.param(
            {"hci0": {"address": "00:1A:7D:DA:71:04"}}, logging.WARNING, id="adapter"
        ),
        pytest.param({}, logging.DEBUG, id="no_adapter"),
    ],
)
async def test_is_operating_degraded_after_permission_error(
    caplog: pytest.LogCaptureFixture,
    adapters: dict[str, Any],
    expected_level: int,
) -> None:
    """Test is_operating_degraded after mgmt setup fails with permission error."""
    caplog.set_level(logging.DEBUG, logger="habluetooth.manager")
    mock_bluetooth_adapters = FakeBluetoothAdapters()
    manager = BluetoothManager(
        mock_bluetooth_adapters,
        slot_manager=Mock(),
    )

    with (
        patch("habluetooth.manager.IS_LINUX", True),
        patch("habluetooth.manager.MGMTBluetoothCtl") as mock_mgmt_class,
        patch.object(
            FakeBluetoothAdapters,
            "adapters",
            new_callable=PropertyMock,
            return_value=adapters,
        ),
    ):
        # Make setup fail with permission error
        mock_mgmt_instance = Mock()
        mock_mgmt_instance.setup = AsyncMock(
            side_effect=PermissionError("No permission")
        )
        mock_mgmt_class.return_value = mock_mgmt_instance

        # Setup should handle the error and set mgmt_ctl to None
        await manager.async_setup()

        # Should be in degraded mode
        assert manager._mgmt_ctl is None
        assert manager.is_operating_degraded() is True

    records = [
        record
        for record in caplog.records
        if "Missing required permissions" in record.getMessage()
    ]
    assert len(records) == 1
    assert records[0].levelno == expected_level
    assert records[0].exc_info is None


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_scanner_count_includes_non_connectable(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """Connectable count excludes non-connectable; full count includes both."""
    manager = get_manager()
    assert manager.async_scanner_count(connectable=True) == 1
    assert manager.async_scanner_count(connectable=False) == 2


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_address_present_non_connectable_history(
    register_non_connectable_scanner: None,
) -> None:
    """async_address_present(connectable=False) reads the all-history map."""
    manager = get_manager()
    address = "44:44:33:11:23:99"
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", service_uuids=[])
    inject_advertisement_with_time_and_source_connectable(
        device, adv, time.monotonic(), "AA:BB:CC:DD:EE:FF", False
    )
    assert manager.async_address_present(address, connectable=False) is True
    assert manager.async_address_present(address, connectable=True) is False
    missing = "00:00:00:00:00:00"
    assert manager.async_address_present(missing, connectable=False) is False


@pytest.mark.asyncio
async def test_async_track_unavailable_connectable_branch() -> None:
    """connectable=True routes the callback to the connectable callback map."""
    manager = get_manager()

    def _cb(_info: BluetoothServiceInfoBleak) -> None:
        return

    address = "11:22:33:44:55:66"
    cancel = manager.async_track_unavailable(_cb, address, connectable=True)
    try:
        assert _cb in manager._connectable_unavailable_callbacks[address]
        assert address not in manager._unavailable_callbacks
    finally:
        cancel()
    assert address not in manager._connectable_unavailable_callbacks


@pytest.mark.asyncio
async def test_async_current_allocations_unknown_source_returns_empty() -> None:
    """Querying an unknown source returns [] rather than None."""
    manager = get_manager()
    assert manager.async_current_allocations("not-a-real-source") == []


@pytest.mark.asyncio
async def test_async_recover_failed_adapters_skips_when_lock_held() -> None:
    """If recovery is already in flight, a concurrent call is a no-op."""
    manager = get_manager()
    with patch.object(
        manager, "async_get_bluetooth_adapters", new=AsyncMock()
    ) as mock_get:
        await manager._recovery_lock.acquire()
        try:
            await manager._async_recover_failed_adapters()
        finally:
            manager._recovery_lock.release()
    mock_get.assert_not_called()


@pytest.mark.asyncio
async def test_async_get_bluetooth_adapters_cached_false_triggers_refresh() -> None:
    """cached=False forces a refresh of the underlying adapter source."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    with patch.object(
        manager._bluetooth_adapters, "refresh", new=AsyncMock()
    ) as mock_refresh:
        await manager.async_get_bluetooth_adapters(cached=False)
    mock_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_refresh_adapters_propagates_exception_to_waiters() -> None:
    """Concurrent callers must see the refresh exception, not silent success."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    refresh_started = asyncio.Event()
    release_refresh = asyncio.Event()

    async def slow_failing_refresh() -> None:
        refresh_started.set()
        await release_refresh.wait()
        msg = "boom"
        raise RuntimeError(msg)

    with patch.object(manager._bluetooth_adapters, "refresh", new=slow_failing_refresh):
        leader = asyncio.create_task(manager._async_refresh_adapters())
        await refresh_started.wait()
        waiter_a = asyncio.create_task(manager._async_refresh_adapters())
        waiter_b = asyncio.create_task(manager._async_refresh_adapters())
        # Yield so waiters register on the shared future.
        await asyncio.sleep(0)
        release_refresh.set()
        with pytest.raises(RuntimeError, match="boom"):
            await leader
        with pytest.raises(RuntimeError, match="boom"):
            await waiter_a
        with pytest.raises(RuntimeError, match="boom"):
            await waiter_b
    # Shared future must be cleared so the next call refreshes again.
    assert manager._adapter_refresh_future is None


@pytest.mark.asyncio
async def test_async_refresh_adapters_success_resolves_waiters() -> None:
    """Concurrent callers all see success and share the same refresh call."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    refresh_started = asyncio.Event()
    release_refresh = asyncio.Event()
    call_count = 0

    async def slow_refresh() -> None:
        nonlocal call_count
        call_count += 1
        refresh_started.set()
        await release_refresh.wait()

    with patch.object(manager._bluetooth_adapters, "refresh", new=slow_refresh):
        leader = asyncio.create_task(manager._async_refresh_adapters())
        await refresh_started.wait()
        waiter_a = asyncio.create_task(manager._async_refresh_adapters())
        waiter_b = asyncio.create_task(manager._async_refresh_adapters())
        await asyncio.sleep(0)
        release_refresh.set()
        await leader
        await waiter_a
        await waiter_b
    assert call_count == 1
    assert manager._adapter_refresh_future is None


@pytest.mark.asyncio
async def test_async_refresh_adapters_leader_cancellation_does_not_silently_succeed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Leader cancellation must not let waiters proceed as if refresh succeeded."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    refresh_started = asyncio.Event()

    async def hanging_refresh() -> None:
        refresh_started.set()
        await asyncio.Event().wait()  # never resolves

    with patch.object(manager._bluetooth_adapters, "refresh", new=hanging_refresh):
        leader = asyncio.create_task(manager._async_refresh_adapters())
        await refresh_started.wait()
        waiter = asyncio.create_task(manager._async_refresh_adapters())
        await asyncio.sleep(0)
        leader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await leader
        # Waiter must observe a CancelledError, not silently complete.
        with pytest.raises(asyncio.CancelledError):
            await waiter
    assert manager._adapter_refresh_future is None


@pytest.mark.asyncio
async def test_async_refresh_adapters_waiter_cancellation_does_not_break_leader() -> (
    None
):
    """Cancelling one waiter must not strand the leader or other siblings."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    refresh_started = asyncio.Event()
    release_refresh = asyncio.Event()

    async def slow_refresh() -> None:
        refresh_started.set()
        await release_refresh.wait()

    with patch.object(manager._bluetooth_adapters, "refresh", new=slow_refresh):
        leader = asyncio.create_task(manager._async_refresh_adapters())
        await refresh_started.wait()
        waiter_a = asyncio.create_task(manager._async_refresh_adapters())
        waiter_b = asyncio.create_task(manager._async_refresh_adapters())
        await asyncio.sleep(0)
        waiter_a.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter_a
        # Leader and surviving waiter must still complete normally.
        release_refresh.set()
        await leader
        await waiter_b
    assert manager._adapter_refresh_future is None


@pytest.mark.asyncio
async def test_async_refresh_adapters_adapters_property_failure_propagates() -> None:
    """Property access failure after refresh() must not strand waiters."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    refresh_started = asyncio.Event()
    release_refresh = asyncio.Event()

    async def slow_refresh() -> None:
        refresh_started.set()
        await release_refresh.wait()

    failing_adapters = PropertyMock(side_effect=RuntimeError("adapters boom"))
    with (
        patch.object(manager._bluetooth_adapters, "refresh", new=slow_refresh),
        patch.object(type(manager._bluetooth_adapters), "adapters", failing_adapters),
    ):
        leader = asyncio.create_task(manager._async_refresh_adapters())
        await refresh_started.wait()
        waiter = asyncio.create_task(manager._async_refresh_adapters())
        await asyncio.sleep(0)
        release_refresh.set()
        with pytest.raises(RuntimeError, match="adapters boom"):
            await leader
        with pytest.raises(RuntimeError, match="adapters boom"):
            await waiter
    assert manager._adapter_refresh_future is None


@pytest.mark.asyncio
async def test_async_refresh_adapters_recovers_after_prior_failure() -> None:
    """Sequential call after a failed refresh must start fresh and succeed."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    call_count = 0

    async def flaky_refresh() -> None:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            msg = "first boom"
            raise RuntimeError(msg)

    with patch.object(manager._bluetooth_adapters, "refresh", new=flaky_refresh):
        with pytest.raises(RuntimeError, match="first boom"):
            await manager._async_refresh_adapters()
        assert manager._adapter_refresh_future is None
        # Second call must start a fresh refresh, not reuse stale future state.
        await manager._async_refresh_adapters()
    assert call_count == 2
    assert manager._adapter_refresh_future is None


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_connectable() -> None:
    """A connectable device in range reports its connectable scanner."""
    manager = get_manager()
    address = "44:44:33:11:23:45"
    scanner = InjectableRemoteScanner(
        "AA:BB:CC:DD:EE:FF", "Living Room Proxy", None, True
    )
    cancel = manager.async_register_scanner(scanner)
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-50)
    scanner.inject_advertisement(device, adv)

    diag = manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.CONNECTION
    )
    # The address is intentionally not embedded; callers already have it.
    assert address not in diag
    assert "in connectable history" in diag
    assert "1 scanner(s) registered, 1 scanning, 1 connectable" in diag
    assert "Living Room Proxy (AA:BB:CC:DD:EE:FF) (connectable=True, rssi=-50" in diag
    # The "via" source resolves to the scanner name rather than a bare address.
    assert "last advertisement" in diag
    assert "via Living Room Proxy (AA:BB:CC:DD:EE:FF)" in diag
    cancel()


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_non_connectable_only() -> None:
    """A device only seen by a non-connectable scanner has no connectable path."""
    manager = get_manager()
    address = "44:44:33:11:23:46"
    connectable = InjectableRemoteScanner("hci0", "hci0", None, True)
    cancel_c = manager.async_register_scanner(connectable)
    non_connectable = InjectableRemoteScanner("proxy", "proxy", None, False)
    cancel_n = manager.async_register_scanner(non_connectable)
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-70)
    non_connectable.inject_advertisement(device, adv)

    diag = manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.CONNECTION
    )
    assert "only in non-connectable history (no connectable path)" in diag
    assert "seen by 1 scanner(s) but none with a connectable path" in diag
    assert "proxy (connectable=False, rssi=-70" in diag
    cancel_c()
    cancel_n()


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_advertisement_intent() -> None:
    """An advertisement intent ignores connectable paths and slots."""
    manager = get_manager()
    address = "44:44:33:11:23:4a"
    non_connectable = InjectableRemoteScanner("proxy", "proxy", None, False)
    cancel = manager.async_register_scanner(non_connectable)
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-70)
    non_connectable.inject_advertisement(device, adv)

    diag = manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.PASSIVE_ADVERTISEMENT
    )
    assert "advertising, seen by 1 scanner(s)" in diag
    assert "no connectable path" not in diag
    assert "slots" not in diag
    # ACTIVE_ADVERTISEMENT is treated the same as PASSIVE_ADVERTISEMENT for now.
    assert diag == manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.ACTIVE_ADVERTISEMENT
    )
    cancel()


@pytest.mark.parametrize(
    "intent",
    [
        BluetoothReachabilityIntent.CONNECTION,
        BluetoothReachabilityIntent.PASSIVE_ADVERTISEMENT,
        BluetoothReachabilityIntent.ACTIVE_ADVERTISEMENT,
    ],
)
@pytest.mark.asyncio
async def test_address_reachability_diagnostics_unknown(
    intent: BluetoothReachabilityIntent,
) -> None:
    """An address never seen reports as unknown for every intent."""
    manager = get_manager()
    diag = manager.async_address_reachability_diagnostics("44:44:33:11:23:47", intent)
    assert "unknown (never seen by any scanner)" in diag


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_after_clearing_history() -> None:
    """A cleared address is reported as cleared, not as never seen."""
    manager = get_manager()
    address = "44:44:33:11:23:4b"
    scanner = InjectableRemoteScanner("proxy", "proxy", None, True)
    cancel = manager.async_register_scanner(scanner)
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-70)
    scanner.inject_advertisement(device, adv)

    # Clearing empties the manager history but keeps the scanner record, so
    # the diagnostics must not claim no scanner has ever seen the address
    manager.async_clear_advertisement_history(address)

    diag = manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.CONNECTION
    )
    assert "not in history (advertisement history was cleared)" in diag
    assert "never seen by any scanner" not in diag
    cancel()


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_no_connectable_scanners() -> None:
    """With only a non-connectable scanner the connectable count is zero."""
    manager = get_manager()
    address = "44:44:33:11:23:48"
    non_connectable = InjectableRemoteScanner("proxy", "proxy", None, False)
    cancel = manager.async_register_scanner(non_connectable)
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-70)
    non_connectable.inject_advertisement(device, adv)

    diag = manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.CONNECTION
    )
    assert "1 scanner(s) registered, 1 scanning, 0 connectable" in diag
    cancel()


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_out_of_slots() -> None:
    """A connectable scanner with no free slots is reported as full."""
    manager = get_manager()
    address = "44:44:33:11:23:49"
    scanner = InjectableRemoteScanner("esphome_proxy", "esphome_proxy", None, True)
    cancel = manager.async_register_scanner(scanner)
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-50)
    scanner.inject_advertisement(device, adv)

    with patch.object(
        scanner,
        "get_allocations",
        return_value=Allocations("esphome_proxy", 3, 0, []),
    ):
        diag = manager.async_address_reachability_diagnostics(
            address, BluetoothReachabilityIntent.CONNECTION
        )
    assert "connectable scanner(s) that report slot allocations are all full" in diag
    assert "slots=0/3" in diag
    cancel()


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_in_history_no_scanner() -> None:
    """An address in history but cached by no scanner is not called advertising."""
    manager = get_manager()
    address = "44:44:33:11:23:4c"
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-70)
    # Injected from a source with no registered scanner; lands in history but
    # no scanner currently has it cached.
    inject_advertisement_with_source(device, adv, "ghost")

    diag = manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.PASSIVE_ADVERTISEMENT
    )
    assert "previously seen but no scanner currently has it cached" in diag
    assert "advertising" not in diag


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_connection_in_history_no_scanner() -> (
    None
):
    """A connect intent says the device is not in any discovered map."""
    manager = get_manager()
    address = "44:44:33:11:23:4d"
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", rssi=-70)
    # In history but cached by no scanner: no connect path.
    inject_advertisement_with_source(device, adv, "ghost")

    diag = manager.async_address_reachability_diagnostics(
        address, BluetoothReachabilityIntent.CONNECTION
    )
    assert "in connectable history" in diag
    assert "no scanner currently has it in its discovered devices" in diag
    assert "slot" not in diag


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_all_scanners_connecting() -> None:
    """When every scanner is paused connecting, the device cannot be seen."""
    manager = get_manager()
    address = "44:44:33:11:23:4b"
    scanner = InjectableRemoteScanner("esphome_proxy", "esphome_proxy", None, True)
    cancel = manager.async_register_scanner(scanner)

    with scanner.connecting():
        assert scanner.scanning is False
        diag = manager.async_address_reachability_diagnostics(
            address, BluetoothReachabilityIntent.CONNECTION
        )
    assert "1 scanner(s) registered, 0 scanning, 1 connectable" in diag
    assert "1 paused while connecting" in diag
    assert "no scanner is currently scanning" in diag
    assert "add more Bluetooth adapters or proxies" in diag
    cancel()


@pytest.mark.asyncio
async def test_address_reachability_diagnostics_scanner_stopped_not_connecting() -> (
    None
):
    """A stopped scanner (not connecting) reports no scanning without the advice."""
    manager = get_manager()
    scanner = InjectableRemoteScanner("esphome_proxy", "esphome_proxy", None, True)
    cancel = manager.async_register_scanner(scanner)
    scanner.scanning = False

    diag = manager.async_address_reachability_diagnostics(
        "44:44:33:11:23:4d", BluetoothReachabilityIntent.CONNECTION
    )
    assert "1 scanner(s) registered, 0 scanning, 1 connectable" in diag
    assert "no scanner is currently scanning" in diag
    assert "paused while connecting" not in diag
    assert "add more Bluetooth adapters or proxies" not in diag
    cancel()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_bleak_callback_exception_is_logged_and_isolated(
    register_hci0_scanner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A raising bleak callback is caught and logged; siblings still fire."""
    manager = get_manager()
    address = "44:44:33:11:23:01"
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", service_uuids=[], rssi=-40)

    received: list[Any] = []

    def _failing(_device: Any, _adv: Any) -> None:
        msg = "boom"
        raise ValueError(msg)

    def _ok(_device: Any, _adv: Any) -> None:
        received.append(_device)

    cancel_fail = manager.async_register_bleak_callback(_failing, {})
    cancel_ok = manager.async_register_bleak_callback(_ok, {})
    try:
        # A single advertisement dispatch fans out to both callbacks in one
        # loop; the failing one must not stop the ok one from firing.
        inject_advertisement_with_source(device, adv, "hci0")
        assert received  # the ok callback fired despite the sibling raising
        assert "Error in callback" in caplog.text
    finally:
        cancel_fail()
        cancel_ok()


@pytest.mark.asyncio
async def test_supports_passive_scan_reflects_adapter_capability() -> None:
    """supports_passive_scan is True iff any adapter advertises passive scan."""
    manager = BluetoothManager(FakeBluetoothAdapters(), Mock())
    manager._adapters = {"hci0": {ADAPTER_PASSIVE_SCAN: False}}
    assert manager.supports_passive_scan is False
    manager._adapters = {
        "hci0": {ADAPTER_PASSIVE_SCAN: False},
        "hci1": {ADAPTER_PASSIVE_SCAN: True},
    }
    assert manager.supports_passive_scan is True


@pytest.mark.asyncio
async def test_supports_passive_scan_for_unknown_adapter_is_false() -> None:
    """supports_passive_scan_for fails closed for an adapter not in the cache."""
    manager = BluetoothManager(FakeBluetoothAdapters(), Mock())
    manager._adapters = {"hci0": {ADAPTER_PASSIVE_SCAN: True}}
    assert manager.supports_passive_scan_for("hci0") is True
    assert manager.supports_passive_scan_for("hci1") is False


@pytest.mark.asyncio
async def test_get_bluetooth_adapters_cached_with_empty_cache() -> None:
    """cached=True still populates when the adapter cache is empty (no refresh)."""
    adapters = FakeBluetoothAdapters()
    manager = BluetoothManager(adapters, Mock())
    with patch("habluetooth.manager.IS_LINUX", False):
        await manager.async_setup()
    try:
        manager._adapters = {}
        # cached=True with an empty cache repopulates straight from the backend
        # without taking the refresh path.
        with patch.object(adapters, "refresh", wraps=adapters.refresh) as spy:
            result = await manager.async_get_bluetooth_adapters(cached=True)
        spy.assert_not_called()
        assert result == adapters.adapters
    finally:
        manager.async_stop()


@pytest.mark.asyncio
async def test_get_adapter_from_address_refreshes_when_not_found() -> None:
    """A miss triggers a refresh, then a second lookup."""
    adapters = FakeBluetoothAdapters()
    manager = BluetoothManager(adapters, Mock())
    with patch("habluetooth.manager.IS_LINUX", False):
        await manager.async_setup()
    try:
        manager._adapters = {}
        # Unknown address: first lookup misses, a refresh runs, second lookup
        # still misses against the empty fake backend.
        with patch.object(adapters, "refresh", wraps=adapters.refresh) as spy:
            assert (
                await manager.async_get_adapter_from_address("00:00:00:00:00:09")
                is None
            )
        spy.assert_called_once()  # the miss forced a refresh

        # Known address resolves on the first lookup.
        manager._adapters = {"hci7": {ADAPTER_ADDRESS: "00:00:00:00:00:07"}}
        assert (
            await manager.async_get_adapter_from_address("00:00:00:00:00:07") == "hci7"
        )
    finally:
        manager.async_stop()


@pytest.mark.asyncio
async def test_async_setup_assigns_central_manager_when_unset() -> None:
    """async_setup claims the central singleton when it is unset."""
    original = CentralBluetoothManager.manager
    manager = BluetoothManager(FakeBluetoothAdapters(), Mock())
    try:
        CentralBluetoothManager.manager = None
        with patch("habluetooth.manager.IS_LINUX", False):
            await manager.async_setup()
        assert CentralBluetoothManager.manager is manager
    finally:
        CentralBluetoothManager.manager = original
        manager.async_stop()


@pytest.mark.asyncio
async def test_async_setup_returns_early_on_non_linux() -> None:
    """On non-Linux, setup skips mgmt control entirely."""
    manager = BluetoothManager(FakeBluetoothAdapters(), Mock())
    with patch("habluetooth.manager.IS_LINUX", False):
        await manager.async_setup()
        # Inside the non-Linux patch, setup returned before touching mgmt.
        assert manager._mgmt_ctl is None
        assert manager.is_operating_degraded() is False
    manager.async_stop()


@pytest.mark.asyncio
async def test_async_setup_handles_connection_error() -> None:
    """A CONNECTION_ERRORS failure during mgmt setup degrades gracefully."""
    manager = BluetoothManager(FakeBluetoothAdapters(), Mock())
    with (
        patch("habluetooth.manager.IS_LINUX", True),
        patch("habluetooth.manager.MGMTBluetoothCtl") as mock_mgmt_class,
    ):
        mock_instance = Mock()
        mock_instance.setup = AsyncMock(side_effect=OSError("no socket"))
        mock_mgmt_class.return_value = mock_instance
        await manager.async_setup()
    try:
        assert manager._mgmt_ctl is None
        assert manager.has_advertising_side_channel is False
    finally:
        manager.async_stop()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "adapters",
    [
        pytest.param({"hci0": {"address": "00:1A:7D:DA:71:04"}}, id="adapter"),
        pytest.param({}, id="no_adapter"),
    ],
)
@pytest.mark.parametrize(
    ("error", "expected_reason"),
    [
        pytest.param(
            OSError("Bluetooth management capability check timed out"),
            "Bluetooth management capability check timed out",
            id="with_message",
        ),
        pytest.param(TimeoutError(), "TimeoutError", id="without_message"),
    ],
)
async def test_async_setup_connection_error_log(
    caplog: pytest.LogCaptureFixture,
    adapters: dict[str, Any],
    error: Exception,
    expected_reason: str,
) -> None:
    """A non-permission mgmt setup failure is logged at debug without advice."""
    caplog.set_level(logging.DEBUG, logger="habluetooth.manager")
    manager = BluetoothManager(FakeBluetoothAdapters(), slot_manager=Mock())

    with (
        patch("habluetooth.manager.IS_LINUX", True),
        patch("habluetooth.manager.MGMTBluetoothCtl") as mock_mgmt_class,
        patch.object(
            FakeBluetoothAdapters,
            "adapters",
            new_callable=PropertyMock,
            return_value=adapters,
        ),
    ):
        mock_mgmt_class.return_value.setup = AsyncMock(side_effect=error)
        await manager.async_setup()

        # is_operating_degraded reads IS_LINUX, so check it inside the patch
        try:
            assert manager._mgmt_ctl is None
            assert manager.is_operating_degraded() is True
        finally:
            manager.async_stop()

    records = [
        record
        for record in caplog.records
        if "Bluetooth management API is unavailable" in record.getMessage()
    ]
    assert len(records) == 1
    assert records[0].levelno == logging.DEBUG
    assert records[0].getMessage() == (
        f"Bluetooth management API is unavailable: {expected_reason}. "
        "Falling back to BlueZ D-Bus"
    )
    assert "NET_ADMIN" not in caplog.text
    assert "Missing required permissions" not in caplog.text


@pytest.mark.asyncio
async def test_async_stop_without_unavailable_tracking() -> None:
    """async_stop is a no-op for unavailable tracking when none is scheduled."""
    manager = BluetoothManager(FakeBluetoothAdapters(), Mock())
    with patch("habluetooth.manager.IS_LINUX", False):
        await manager.async_setup()
    manager._cancel_unavailable_tracking = None
    # Should not raise even though there is no tracking handle to cancel.
    manager.async_stop()
    assert manager.shutdown is True


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_unavailable_callback_exception_isolated(
    register_hci0_scanner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A raising unavailable callback is logged; a sibling still fires."""
    manager = get_manager()
    address = "44:44:33:11:23:02"
    start = time.monotonic()
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", service_uuids=[], rssi=-60)
    inject_advertisement_with_time_and_source_connectable(
        device, adv, start, HCI0_SOURCE_ADDRESS, False
    )

    ok_calls: list[Any] = []

    def _failing(_info: BluetoothServiceInfoBleak) -> None:
        msg = "boom"
        raise ValueError(msg)

    def _ok(_info: BluetoothServiceInfoBleak) -> None:
        ok_calls.append(_info)

    cancel_fail = manager.async_track_unavailable(_failing, address, connectable=False)
    cancel_ok = manager.async_track_unavailable(_ok, address, connectable=False)
    try:
        # Push the clock well past the fallback staleness window so the device
        # is considered unavailable.
        with patch_bluetooth_time(start + 100_000):
            manager._async_check_unavailable()
        assert len(ok_calls) == 1
        assert "Error in unavailable callback" in caplog.text
    finally:
        cancel_fail()
        cancel_ok()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_remove_unavailable_callback_keeps_siblings(
    register_hci0_scanner: None,
) -> None:
    """Cancelling one unavailable callback leaves the address entry in place."""
    manager = get_manager()
    address = "44:44:33:11:23:03"

    def _cb_a(_info: BluetoothServiceInfoBleak) -> None:
        return

    def _cb_b(_info: BluetoothServiceInfoBleak) -> None:
        return

    cancel_a = manager.async_track_unavailable(_cb_a, address, connectable=False)
    cancel_b = manager.async_track_unavailable(_cb_b, address, connectable=False)
    try:
        cancel_a()
        # One callback remains, so the address bucket is not deleted.
        assert address in manager._unavailable_callbacks
        assert _cb_b in manager._unavailable_callbacks[address]
    finally:
        cancel_b()
    assert address not in manager._unavailable_callbacks


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_unregister_source_callback_keeps_siblings(
    register_hci0_scanner: None,
) -> None:
    """Cancelling one source-keyed callback leaves the source bucket in place."""
    manager = get_manager()

    def _cb_a(_change: HaScannerModeChange) -> None:
        return

    def _cb_b(_change: HaScannerModeChange) -> None:
        return

    cancel_a = manager.async_register_scanner_mode_change_callback(_cb_a, None)
    cancel_b = manager.async_register_scanner_mode_change_callback(_cb_b, None)
    try:
        cancel_a()
        # One callback remains under the None source, so it is not deleted.
        assert None in manager._scanner_mode_change_callbacks
        assert _cb_b in manager._scanner_mode_change_callbacks[None]
    finally:
        cancel_b()
    assert None not in manager._scanner_mode_change_callbacks
    # Cancelling again once the source bucket is gone is a no-op.
    cancel_b()
    assert None not in manager._scanner_mode_change_callbacks


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_should_keep_previous_adv_logs_when_debug_enabled(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With debug on, the keep-previous decision logs its switch reasons."""
    manager = get_manager()
    manager._debug = True
    address = "44:44:33:11:23:04"
    device = generate_ble_device(address, "wohand")

    start = time.monotonic()
    weak = generate_advertisement_data(local_name="wohand", service_uuids=[], rssi=-40)
    inject_advertisement_with_time_and_source(device, weak, start, HCI0_SOURCE_ADDRESS)

    with caplog.at_level(logging.DEBUG, logger="habluetooth.manager"):
        # A clearly stronger reading from a second still-scanning source wins
        # on RSSI (RSSI-switch debug branch).
        strong = generate_advertisement_data(
            local_name="wohand", service_uuids=[], rssi=-20
        )
        inject_advertisement_with_time_and_source(
            device, strong, start + 1, HCI1_SOURCE_ADDRESS
        )
        assert "new rssi" in caplog.text

        caplog.clear()
        # A far-future reading makes the previous one stale, so any new
        # advertisement wins regardless of RSSI (stale-switch debug branch).
        inject_advertisement_with_time_and_source(
            device, weak, start + 100_000, HCI0_SOURCE_ADDRESS
        )
        assert "time elapsed" in caplog.text


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_non_connectable_advertisement_rejected_in_favour_of_previous(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A weaker non-connectable reading is rejected without re-adding history."""
    manager = get_manager()
    address = "44:44:33:11:23:05"
    device = generate_ble_device(address, "wohand")
    start = time.monotonic()

    strong = generate_advertisement_data(
        local_name="wohand", service_uuids=[], rssi=-30
    )
    inject_advertisement_with_time_and_source_connectable(
        device, strong, start, HCI0_SOURCE_ADDRESS, False
    )

    # A weaker, non-connectable reading from a second still-scanning source is
    # rejected; the stronger hci0 reading stays in history.
    weak = generate_advertisement_data(local_name="wohand", service_uuids=[], rssi=-95)
    inject_advertisement_with_time_and_source_connectable(
        device, weak, start + 1, HCI1_SOURCE_ADDRESS, False
    )

    kept = manager.async_last_service_info(address, connectable=False)
    assert kept is not None
    assert kept.source == HCI0_SOURCE_ADDRESS
    assert kept.rssi == -30


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_should_keep_previous_adv_switches_without_debug_logging(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Switch decisions are silent when debug logging is disabled."""
    manager = get_manager()
    manager._debug = False
    address = "44:44:33:11:23:06"
    device = generate_ble_device(address, "wohand")
    start = time.monotonic()

    weak = generate_advertisement_data(local_name="wohand", service_uuids=[], rssi=-40)
    inject_advertisement_with_time_and_source(device, weak, start, HCI0_SOURCE_ADDRESS)

    with caplog.at_level(logging.DEBUG, logger="habluetooth.manager"):
        # RSSI switch: a stronger second source wins.
        strong = generate_advertisement_data(
            local_name="wohand", service_uuids=[], rssi=-20
        )
        inject_advertisement_with_time_and_source(
            device, strong, start + 1, HCI1_SOURCE_ADDRESS
        )
        # Stale switch: a far-future reading wins.
        inject_advertisement_with_time_and_source(
            device, weak, start + 100_000, HCI0_SOURCE_ADDRESS
        )

    # The switch happened, but nothing was logged.
    latest = manager.async_last_service_info(address, connectable=True)
    assert latest is not None
    assert latest.source == HCI0_SOURCE_ADDRESS
    assert "Switching from" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_non_connectable_adv_promoted_when_connectable_path_registered(
    register_hci0_scanner: None,
) -> None:
    """
    A changed non-connectable adv is promoted when a connectable path is live.

    Regression test for #534: a connectable scanner has a path to the device, but
    the current best advertisement arrives from a non-connectable source. The
    service_info must surface as connectable so connectable callbacks and discovery
    fire, otherwise Home Assistant believes there is no connectable path.
    """
    manager = get_manager()
    address = "44:44:33:11:23:45"
    now = time.monotonic()

    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    bleak_devices: list[BLEDevice] = []

    def _on_bleak(dev: BLEDevice, _adv: AdvertisementData) -> None:
        bleak_devices.append(dev)

    # Register up front so the connectable_history replay on registration cannot
    # be mistaken for a promotion dispatch.
    cancel = manager.async_register_bleak_callback(_on_bleak, {})
    try:
        # Connectable adv from the registered hci0 scanner populates
        # connectable_history.
        device = generate_ble_device(address, "wohand")
        connectable_adv = generate_advertisement_data(
            local_name="wohand",
            service_uuids=[],
            manufacturer_data={1: b"\x01"},
            rssi=-60,
        )
        inject_advertisement_with_time_and_source_connectable(
            device, connectable_adv, now, HCI0_SOURCE_ADDRESS, True
        )

        discovered.clear()
        bleak_devices.clear()

        # A stronger non-connectable adv from another source wins the best-path
        # comparison and carries changed data so the identical-adv short-circuit
        # does not skip dispatch.
        non_connectable_adv = generate_advertisement_data(
            local_name="wohand",
            service_uuids=[],
            manufacturer_data={1: b"\x02"},
            rssi=-20,
        )
        inject_advertisement_with_time_and_source_connectable(
            device,
            non_connectable_adv,
            now,
            NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS,
            False,
        )
    finally:
        cancel()

    assert discovered
    assert discovered[-1].connectable is True
    assert bleak_devices


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_non_connectable_adv_not_promoted_after_connectable_scanner_unregisters() -> (  # noqa: E501
    None
):
    """
    A lingering connectable_history entry does not promote once its source is gone.

    connectable_history is only pruned by the periodic unavailable check, so an
    unregistered connectable scanner can leave a stale entry behind. The promotion
    must verify the stored source is still registered before claiming a live path.
    """
    manager = get_manager()
    address = "44:44:33:11:23:46"
    now = time.monotonic()

    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    bleak_devices: list[BLEDevice] = []

    def _on_bleak(dev: BLEDevice, _adv: AdvertisementData) -> None:
        bleak_devices.append(dev)

    # Register up front so the connectable_history replay on registration cannot
    # be mistaken for a promotion dispatch.
    cancel = manager.async_register_bleak_callback(_on_bleak, {})
    try:
        connectable_scanner = FakeScanner(HCI0_SOURCE_ADDRESS, "hci0")
        connectable_scanner.connectable = True
        cancel_scanner = manager.async_register_scanner(connectable_scanner)

        device = generate_ble_device(address, "wohand")
        connectable_adv = generate_advertisement_data(
            local_name="wohand",
            service_uuids=[],
            manufacturer_data={1: b"\x01"},
            rssi=-60,
        )
        inject_advertisement_with_time_and_source_connectable(
            device, connectable_adv, now, HCI0_SOURCE_ADDRESS, True
        )

        # Unregister the only connectable scanner; the connectable_history entry
        # intentionally lingers since unregister does not prune it.
        cancel_scanner()
        assert HCI0_SOURCE_ADDRESS not in manager._sources
        assert address in manager._connectable_history

        discovered.clear()
        bleak_devices.clear()

        non_connectable_adv = generate_advertisement_data(
            local_name="wohand",
            service_uuids=[],
            manufacturer_data={1: b"\x02"},
            rssi=-20,
        )
        inject_advertisement_with_time_and_source_connectable(
            device,
            non_connectable_adv,
            now,
            NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS,
            False,
        )
    finally:
        cancel()

    assert discovered
    assert discovered[-1].connectable is False
    assert not bleak_devices


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_connectable_adv_still_dispatches_to_bleak_callbacks(
    register_hci0_scanner: None,
) -> None:
    """A normal connectable adv still dispatches to bleak callbacks unchanged."""
    manager = get_manager()
    address = "44:44:33:11:23:47"
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", service_uuids=[], rssi=-40)

    bleak_devices: list[BLEDevice] = []

    def _on_bleak(dev: BLEDevice, _adv: AdvertisementData) -> None:
        bleak_devices.append(dev)

    cancel = manager.async_register_bleak_callback(_on_bleak, {})
    try:
        inject_advertisement_with_time_and_source_connectable(
            device, adv, time.monotonic(), HCI0_SOURCE_ADDRESS, True
        )
    finally:
        cancel()

    assert bleak_devices == [device]


def _inject_static_payload(
    address: str,
    rssi: int,
    time: float,
    source: str,
    connectable: bool,
    payload: bytes = b"\x01",
) -> None:
    """Inject one advertisement of a device that keeps sending the same payload."""
    inject_advertisement_with_time_and_source_connectable(
        generate_ble_device(address, "static"),
        generate_advertisement_data(
            local_name="static",
            service_uuids=[],
            manufacturer_data={1: payload},
            rssi=rssi,
        ),
        time,
        source,
        connectable,
    )


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.parametrize("clear_history", [True, False])
async def test_first_connectable_path_behind_non_connectable_owner_is_announced(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
    clear_history: bool,
) -> None:
    """
    A first connectable path is announced while a non-connectable scanner owns.

    The non-connectable scanner hears the device first and keeps ownership, since
    the connectable scanner is not strong enough to take over. The payload never
    changes, so every later advertisement is skipped as a repeat. The first
    connectable advertisement is the only chance to tell connectable callbacks
    and discovery that the device can be connected to.
    """
    manager = get_manager()
    address = "44:44:33:11:23:48"
    start = time.monotonic()
    if clear_history:
        _inject_static_payload(address, -72, start - 2, HCI0_SOURCE_ADDRESS, True)
        _inject_static_payload(
            address, -74, start - 1, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
        )
        manager.async_clear_advertisement_history(address)

    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    bleak_devices: list[BLEDevice] = []
    cancel = manager.async_register_bleak_callback(
        lambda device, _adv: bleak_devices.append(device), {}
    )

    _inject_static_payload(
        address, -74, start, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
    )
    assert [info.connectable for info in discovered] == [False]
    assert bleak_devices == []

    # 2 dB stronger is far below the switch threshold, so the non-connectable
    # scanner keeps ownership
    _inject_static_payload(address, -72, start + 0.1, HCI0_SOURCE_ADDRESS, True)
    owner = manager.async_last_service_info(address, False)
    assert owner is not None
    assert owner.source == NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS
    connectable_path = manager.async_last_service_info(address, True)
    assert connectable_path is not None
    assert connectable_path.source == HCI0_SOURCE_ADDRESS
    assert [info.connectable for info in discovered] == [False, True]
    assert [device.address for device in bleak_devices] == [address]

    # Later repeats from either scanner are not dispatched again
    for offset in range(1, 4):
        _inject_static_payload(
            address, -74, start + offset, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
        )
        _inject_static_payload(
            address, -72, start + offset + 0.1, HCI0_SOURCE_ADDRESS, True
        )
    assert len(discovered) == 2
    assert len(bleak_devices) == 1
    cancel()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_announcement_carries_owner_payload(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """The first connectable path is announced with the owner's payload."""
    manager = get_manager()
    address = "44:44:33:11:23:49"
    start = time.monotonic()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)

    _inject_static_payload(
        address, -74, start, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False, b"\x02"
    )
    # The connectable scanner delivers a late copy of an older payload, which
    # becomes the connectable path but is not dispatched
    _inject_static_payload(
        address, -72, start + 0.1, HCI0_SOURCE_ADDRESS, True, b"\x01"
    )
    connectable_path = manager.async_last_service_info(address, True)
    assert connectable_path is not None
    assert connectable_path.source == HCI0_SOURCE_ADDRESS
    assert [info.connectable for info in discovered] == [False, True]
    announced = discovered[-1]
    assert announced.source == NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS
    assert announced.manufacturer_data == {1: b"\x02"}


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_heard_first_is_dispatched_once(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """
    A connectable scanner that hears the device first is dispatched once.

    A non-connectable scanner hearing the same payload afterwards is held behind
    the connectable owner and adds no second announcement.
    """
    manager = get_manager()
    address = "44:44:33:11:23:4a"
    start = time.monotonic()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    bleak_devices: list[BLEDevice] = []
    cancel = manager.async_register_bleak_callback(
        lambda device, _adv: bleak_devices.append(device), {}
    )

    for offset in range(4):
        _inject_static_payload(address, -72, start + offset, HCI0_SOURCE_ADDRESS, True)
        _inject_static_payload(
            address,
            -74,
            start + offset + 0.1,
            NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS,
            False,
        )
    owner = manager.async_last_service_info(address, False)
    assert owner is not None
    assert owner.source == HCI0_SOURCE_ADDRESS
    assert [info.connectable for info in discovered] == [True]
    assert [device.address for device in bleak_devices] == [address]
    cancel()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_survives_ownership_move(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """
    A connectable scanner that takes ownership later adds no second announcement.

    Without the announcement the device is never dispatched as connectable, even
    after the connectable scanner takes ownership, because the payload is the same.
    """
    manager = get_manager()
    address = "44:44:33:11:23:4b"
    start = time.monotonic()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)

    _inject_static_payload(
        address, -74, start, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
    )
    _inject_static_payload(address, -72, start + 0.1, HCI0_SOURCE_ADDRESS, True)
    owner = manager.async_last_service_info(address, False)
    assert owner is not None
    assert owner.source == NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS

    # The connectable scanner gets much stronger and takes ownership with the
    # same payload
    for offset in range(1, 6):
        _inject_static_payload(
            address, -74, start + offset, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
        )
        _inject_static_payload(
            address, -40, start + offset + 0.1, HCI0_SOURCE_ADDRESS, True
        )
    owner = manager.async_last_service_info(address, False)
    assert owner is not None
    assert owner.source == HCI0_SOURCE_ADDRESS
    assert [info.connectable for info in discovered] == [False, True]


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_is_announced_again_after_sweep(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """
    The device is announced again each time its connectable path comes back.

    The unavailable sweep drops the connectable path while the non-connectable
    owner stays, so the next held advertisement opens a first connectable path
    again and is announced once.
    """
    manager = get_manager()
    address = "44:44:33:11:23:4c"
    start = monotonic_time_coarse()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    unavailable: list[BluetoothServiceInfoBleak] = []
    cancel = manager.async_track_unavailable(unavailable.append, address, True)

    _inject_static_payload(
        address, -74, start, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
    )
    for _ in range(3):
        _inject_static_payload(address, -72, start + 0.1, HCI0_SOURCE_ADDRESS, True)
        _inject_static_payload(address, -72, start + 0.2, HCI0_SOURCE_ADDRESS, True)
        assert manager.async_last_service_info(address, True) is not None
        # The fake connectable scanner reports no discovered addresses, so the
        # sweep drops the connectable path. The owner was heard just now and stays.
        manager._async_check_unavailable()
        assert manager.async_last_service_info(address, False) is not None
        assert manager.async_last_service_info(address, True) is None
    assert len(unavailable) == 3
    assert [info.connectable for info in discovered] == [False, True, True, True]
    cancel()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_behind_connectable_owner_after_sweep(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """
    A held advertisement restores the connectable path behind a connectable owner.

    The unavailable sweep drops the connectable path while the owner keeps all
    history. A second connectable scanner is not strong enough to take over, so
    its advertisement is held and the owner's is announced again.
    """
    manager = get_manager()
    address = "44:44:33:11:23:4f"
    start = monotonic_time_coarse()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    unavailable: list[BluetoothServiceInfoBleak] = []
    cancel = manager.async_track_unavailable(unavailable.append, address, True)

    _inject_static_payload(address, -74, start, HCI0_SOURCE_ADDRESS, True)
    # The fake scanners report no discovered addresses, so the sweep drops the
    # connectable path. The owner was heard just now and stays in all history.
    manager._async_check_unavailable()
    assert len(unavailable) == 1
    assert manager.async_last_service_info(address, True) is None
    for offset in (0.1, 0.2):
        _inject_static_payload(address, -72, start + offset, HCI1_SOURCE_ADDRESS, True)

    owner = manager.async_last_service_info(address, False)
    assert owner is not None
    assert owner.source == HCI0_SOURCE_ADDRESS
    held = manager.async_last_service_info(address, True)
    assert held is not None
    assert held.source == HCI1_SOURCE_ADDRESS
    assert [(info.source, info.connectable) for info in discovered] == [
        (HCI0_SOURCE_ADDRESS, True),
        (HCI0_SOURCE_ADDRESS, True),
    ]
    cancel()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_announced_when_bleak_callback_cancels_itself(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """A bleak callback that cancels itself does not stop the announcement."""
    manager = get_manager()
    address = "44:44:33:11:23:51"
    start = time.monotonic()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    calls: list[str] = []
    cancels: list[Callable[[], None]] = []

    def _cancel_itself(device: BLEDevice, _adv: AdvertisementData) -> None:
        calls.append("cancels itself")
        cancels.pop()()

    cancels.append(manager.async_register_bleak_callback(_cancel_itself, {}))
    cancel_other = manager.async_register_bleak_callback(
        lambda device, _adv: calls.append("other"), {}
    )

    _inject_static_payload(
        address, -74, start, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
    )
    _inject_static_payload(address, -72, start + 0.1, HCI0_SOURCE_ADDRESS, True)

    assert sorted(calls) == ["cancels itself", "other"]
    assert [info.connectable for info in discovered] == [False, True]
    cancel_other()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_second_connectable_scanner_not_announced(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """A second connectable scanner hearing the held device adds no announcement."""
    manager = get_manager()
    address = "44:44:33:11:23:4d"
    start = time.monotonic()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    bleak_devices: list[BLEDevice] = []
    cancel = manager.async_register_bleak_callback(
        lambda device, _adv: bleak_devices.append(device), {}
    )

    _inject_static_payload(
        address, -74, start, NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS, False
    )
    _inject_static_payload(address, -72, start + 0.1, HCI0_SOURCE_ADDRESS, True)
    for offset in range(3):
        _inject_static_payload(
            address, -73, start + offset + 0.2, HCI1_SOURCE_ADDRESS, True
        )
    owner = manager.async_last_service_info(address, False)
    assert owner is not None
    assert owner.source == NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS
    assert [info.connectable for info in discovered] == [False, True]
    assert [device.address for device in bleak_devices] == [address]
    cancel()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_first_connectable_path_announcement_uses_owner_service_uuids(
    register_hci0_scanner: None,
    register_non_connectable_scanner: None,
) -> None:
    """
    The announcement carries the owner's service UUIDs, not the held copy's.

    A bleak callback filtered on a UUID that only the connectable scanner's copy
    carries is not called. This is a known limit, shared with the promotion of a
    non-connectable owner's advertisements to connectable.
    """
    manager = get_manager()
    address = "44:44:33:11:23:4e"
    uuid = "0000fe95-0000-1000-8000-00805f9b34fb"
    start = time.monotonic()
    discovered: list[BluetoothServiceInfoBleak] = []
    manager._subclass_discover_info = Mock(side_effect=discovered.append)
    unfiltered: list[BLEDevice] = []
    cancel_unfiltered = manager.async_register_bleak_callback(
        lambda device, _adv: unfiltered.append(device), {}
    )
    filtered: list[BLEDevice] = []
    cancel_filtered = manager.async_register_bleak_callback(
        lambda device, _adv: filtered.append(device), {"UUIDs": {uuid}}
    )
    device = generate_ble_device(address, "static")

    # A passive non-connectable scanner gets no scan response, so no UUID
    inject_advertisement_with_time_and_source_connectable(
        device,
        generate_advertisement_data(
            local_name="static",
            service_uuids=[],
            manufacturer_data={1: b"\x01"},
            rssi=-74,
        ),
        start,
        NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS,
        False,
    )
    # An active connectable scanner merges in a scan response with the UUID
    for offset in range(3):
        inject_advertisement_with_time_and_source_connectable(
            device,
            generate_advertisement_data(
                local_name="static",
                service_uuids=[uuid],
                manufacturer_data={1: b"\x01"},
                rssi=-72,
            ),
            start + offset + 0.1,
            HCI0_SOURCE_ADDRESS,
            True,
        )
    owner = manager.async_last_service_info(address, False)
    assert owner is not None
    assert owner.source == NON_CONNECTABLE_REMOTE_SOURCE_ADDRESS
    assert [info.connectable for info in discovered] == [False, True]
    assert discovered[-1].service_uuids == []
    assert [device.address for device in unfiltered] == [address]
    assert filtered == []
    cancel_filtered()
    cancel_unfiltered()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_async_register_advertisement_callback(
    register_hci0_scanner: None,
) -> None:
    """Advertisement callbacks fire for every packet, even when unchanged."""
    manager = get_manager()
    address = "44:44:33:11:23:12"
    device = generate_ble_device(address, "wohand")
    adv = generate_advertisement_data(local_name="wohand", service_uuids=[])
    other_device = generate_ble_device("44:44:33:11:23:13", "other")

    seen: list[BluetoothServiceInfoBleak] = []

    def _failing_callback(_service_info: BluetoothServiceInfoBleak) -> None:
        msg = "This is a test"
        raise ValueError(msg)

    cancel_failing = manager.async_register_advertisement_callback(
        _failing_callback, address
    )
    cancel = manager.async_register_advertisement_callback(seen.append, address)

    inject_advertisement_with_source(device, adv, "hci0")
    inject_advertisement_with_source(device, adv, "hci0")
    inject_advertisement_with_source(other_device, adv, "hci0")
    assert [info.address for info in seen] == [address, address]

    # Packets dropped by the Apple noise pre-filter are not delivered.
    apple_noise = generate_advertisement_data(
        manufacturer_data={76: b"\x01\x00"}, service_uuids=[]
    )
    inject_advertisement_with_source(device, apple_noise, "hci0")
    assert len(seen) == 2

    cancel_failing()
    cancel()
    inject_advertisement_with_source(device, adv, "hci0")
    assert len(seen) == 2
    assert address not in manager._advertisement_callbacks


def _inject_event_payload(
    address: str,
    payload: bytes,
    rssi: int,
    time: float,
    source: str,
    manufacturer_data: dict[int, bytes] | None = None,
    connectable: bool = True,
) -> None:
    """Inject one advertisement of an event-driven device."""
    inject_advertisement_with_time_and_source_connectable(
        generate_ble_device(address, f"event_{source}"),
        generate_advertisement_data(
            local_name="event",
            service_data={"fcd2": payload},
            manufacturer_data=manufacturer_data or {},
            rssi=rssi,
        ),
        time,
        source,
        connectable,
    )


def _last_payload(address: str) -> bytes:
    """Return the payload the manager holds for an address."""
    service_info = get_manager().async_last_service_info(address, False)
    assert service_info is not None
    return service_info.service_data["fcd2"]


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_new_payload_from_weaker_scanner(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A new payload of an event-driven device wins from any scanner."""
    address = "44:44:33:11:23:50"
    start = 50.0
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x01", -90, start + 0.1, HCI1_SOURCE_ADDRESS)

    # Not registered: the much weaker scanner cannot take the device over
    _inject_event_payload(address, b"\x02", -90, start + 5, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x01"

    cancel = get_manager().async_register_event_driven(address)
    _inject_event_payload(address, b"\x03", -90, start + 10, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x03"
    service_info = get_manager().async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == HCI1_SOURCE_ADDRESS
    # The strong scanner's new payload wins back right away
    _inject_event_payload(address, b"\x04", -50, start + 15, HCI0_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x04"

    cancel()
    _inject_event_payload(address, b"\x05", -90, start + 20, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x04"


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_late_copy_does_not_replace_newer_payload(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A copy of an earlier payload from another scanner keeps the newer data."""
    address = "44:44:33:11:23:51"
    start = 50.0
    cancel = get_manager().async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x02", -50, start + 1, HCI0_SOURCE_ADDRESS)

    # The weaker scanner delivers its copy of the first payload late
    _inject_event_payload(address, b"\x01", -90, start + 2, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x02"

    # Past the repeat window the same payload counts as a new event
    _inject_event_payload(
        address,
        b"\x01",
        -90,
        start + 2 + EVENT_DRIVEN_REPEAT_SECONDS + 1,
        HCI1_SOURCE_ADDRESS,
    )
    assert _last_payload(address) == b"\x01"
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_late_copy_with_other_keys_keeps_newer_payload(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A late copy merged with different keys by its scanner is still a repeat."""
    address = "44:44:33:11:23:53"
    start = 50.0
    constant = {0x0BA9: b"\x01\x02"}
    cancel = get_manager().async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS, constant)
    _inject_event_payload(
        address, b"\x02", -50, start + 1, HCI0_SOURCE_ADDRESS, constant
    )

    # The weaker scanner never heard the manufacturer data, so its late copy
    # of the first payload carries different keys from the original
    _inject_event_payload(address, b"\x01", -90, start + 2, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x02"

    # A new value still wins from the weaker scanner
    _inject_event_payload(address, b"\x03", -90, start + 3, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x03"
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_late_copy_from_stronger_scanner_keeps_newer_payload(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A late copy of an older payload from a stronger scanner keeps newer data."""
    address = "44:44:33:11:23:54"
    start = 50.0
    cancel = get_manager().async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x01", -90, start + 0.1, HCI1_SOURCE_ADDRESS)

    # Only the weak scanner hears the next event
    _inject_event_payload(address, b"\x02", -90, start + 5, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x02"

    # The strong scanner delivers its copy of the first payload late
    _inject_event_payload(address, b"\x01", -50, start + 6, HCI0_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x02"
    for connectable in (False, True):
        service_info = get_manager().async_last_service_info(address, connectable)
        assert service_info is not None
        assert service_info.source == HCI1_SOURCE_ADDRESS
        assert service_info.service_data["fcd2"] == b"\x02"
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_late_copy_keeps_newer_connectable_payload(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A late copy accepted into all history still can't replace connectable data."""
    address = "44:44:33:11:23:58"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    non_connectable = FakeScanner(non_connectable_source, "hci3")
    cancel_scanner = manager.async_register_scanner(non_connectable)
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x01", -90, start + 0.1, HCI1_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x02", -90, start + 5, HCI1_SOURCE_ADDRESS)
    _inject_event_payload(
        address, b"\x03", -90, start + 6, non_connectable_source, connectable=False
    )

    # The all-history owner stops scanning, so the strong scanner's late copy
    # of the first payload takes over all history
    non_connectable.scanning = False
    _inject_event_payload(address, b"\x01", -50, start + 7, HCI0_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x01"

    # The connectable owner still scans and its payload is recent, so it stays
    service_info = manager.async_last_service_info(address, True)
    assert service_info is not None
    assert service_info.source == HCI1_SOURCE_ADDRESS
    assert service_info.service_data["fcd2"] == b"\x02"

    # The next copy of that older payload matches all history now, but it is
    # still not the latest event, so connectable history keeps the newer data
    _inject_event_payload(address, b"\x01", -50, start + 8, HCI0_SOURCE_ADDRESS)
    service_info = manager.async_last_service_info(address, True)
    assert service_info is not None
    assert service_info.source == HCI1_SOURCE_ADDRESS
    assert service_info.service_data["fcd2"] == b"\x02"
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_held_older_payload_is_not_only_connectable_path(
    register_hci0_scanner: None,
) -> None:
    """A held older payload isn't stored as the only connectable path."""
    address = "44:44:33:11:23:5b"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(
        address, b"\x01", -90, start, non_connectable_source, connectable=False
    )
    _inject_event_payload(
        address, b"\x02", -90, start + 1, non_connectable_source, connectable=False
    )

    # The strong connectable scanner delivers its copy of the first payload late
    _inject_event_payload(address, b"\x01", -50, start + 2, HCI0_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x02"
    assert manager.async_last_service_info(address, True) is None
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
@pytest.mark.parametrize("with_bleak_callback", [True, False])
async def test_event_driven_held_copy_surfaces_first_connectable_path(
    register_hci0_scanner: None,
    with_bleak_callback: bool,
) -> None:
    """A held copy that opens the first connectable path notifies consumers."""
    address = "44:44:33:11:23:59"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    seen: list[BLEDevice] = []
    cancel_callback = (
        manager.async_register_bleak_callback(
            lambda device, _adv: seen.append(device), {}
        )
        if with_bleak_callback
        else lambda: None
    )
    discovered: list[BluetoothServiceInfoBleak] = []
    discover_patch = patch.object(manager, "_subclass_discover_info", discovered.append)
    discover_patch.start()
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(
        address, b"\x01", -90, start, non_connectable_source, connectable=False
    )
    assert seen == []

    # The strong connectable scanner's copy is held from all history, but it
    # is the first connectable path, so consumers hear about it
    _inject_event_payload(address, b"\x01", -50, start + 0.1, HCI0_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x01"
    service_info = manager.async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == non_connectable_source
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == HCI0_SOURCE_ADDRESS
    # The first sighting was discovered as usual, then the connectable path
    assert [info.source for info in discovered] == [
        non_connectable_source,
        HCI0_SOURCE_ADDRESS,
    ]
    assert discovered[-1] is connectable_info
    assert [device.address for device in seen] == (
        [address] if with_bleak_callback else []
    )
    discover_patch.stop()
    cancel()
    cancel_callback()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
@pytest.mark.parametrize("copy_rssi", [-50, -95])
async def test_event_driven_copy_of_latest_event_advances_connectable(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    copy_rssi: int,
) -> None:
    """A copy of the latest event replaces older connectable data, whatever RSSI."""
    address = "44:44:33:11:23:5a"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -90, start, HCI1_SOURCE_ADDRESS)
    _inject_event_payload(
        address, b"\x02", -90, start + 5, non_connectable_source, connectable=False
    )

    # Another connectable scanner delivers its copy of the latest event
    _inject_event_payload(address, b"\x02", copy_rssi, start + 6, HCI0_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x02"
    service_info = manager.async_last_service_info(address, True)
    assert service_info is not None
    assert service_info.source == HCI0_SOURCE_ADDRESS
    assert service_info.service_data["fcd2"] == b"\x02"
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("copy_rssi", "connectable_source"),
    [(-50, HCI0_SOURCE_ADDRESS), (-95, HCI1_SOURCE_ADDRESS)],
)
async def test_event_driven_copy_with_same_connectable_payload_uses_rssi(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
    copy_rssi: int,
    connectable_source: str,
) -> None:
    """Against a connectable entry with the same payload, the RSSI rules decide."""
    address = "44:44:33:11:23:5c"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    event = {1: b"\x01"}
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(
        address, b"\x01", -90, start, non_connectable_source, event, False
    )
    _inject_event_payload(
        address, b"\x01", -90, start + 0.1, HCI1_SOURCE_ADDRESS, event
    )

    _inject_event_payload(
        address, b"\x01", copy_rssi, start + 0.2, HCI0_SOURCE_ADDRESS, event
    )
    service_info = manager.async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == non_connectable_source
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == connectable_source
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_late_manufacturer_copy_keeps_newer_payload(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A late older copy is recognised when the event is in manufacturer data."""
    address = "44:44:33:11:23:5f"
    start = 50.0
    manager = get_manager()
    cancel = manager.async_register_event_driven(address)
    for rssi, offset, source in (
        (-50, 0.0, HCI0_SOURCE_ADDRESS),
        (-90, 0.1, HCI1_SOURCE_ADDRESS),
    ):
        _inject_event_payload(
            address, b"\x00", rssi, start + offset, source, {1: b"\x01"}
        )
    _inject_event_payload(
        address, b"\x00", -90, start + 5, HCI1_SOURCE_ADDRESS, {1: b"\x02"}
    )

    # The strong scanner delivers its copy of the first event late
    _inject_event_payload(
        address, b"\x00", -50, start + 6, HCI0_SOURCE_ADDRESS, {1: b"\x01"}
    )
    for connectable in (False, True):
        service_info = manager.async_last_service_info(address, connectable)
        assert service_info is not None
        assert service_info.source == HCI1_SOURCE_ADDRESS
        assert service_info.manufacturer_data == {1: b"\x02"}
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_latest_copy_with_merged_key_advances_connectable(
    register_hci0_scanner: None,
) -> None:
    """A latest copy carrying an extra merged key still replaces older data."""
    address = "44:44:33:11:23:5d"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    constant = {0x0BA9: b"\x01\x02"}
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS, constant)
    _inject_event_payload(
        address, b"\x02", -90, start + 1, non_connectable_source, connectable=False
    )

    # The connectable scanner merges its earlier manufacturer data into its copy
    _inject_event_payload(
        address, b"\x02", -50, start + 1.1, HCI0_SOURCE_ADDRESS, constant
    )
    assert _last_payload(address) == b"\x02"
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.service_data["fcd2"] == b"\x02"
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_latest_copy_with_merged_key_opens_connectable_path(
    register_hci0_scanner: None,
) -> None:
    """A latest copy carrying an extra merged key opens the connectable path."""
    address = "44:44:33:11:23:5e"
    start = 50.0
    manager = get_manager()
    first_source = "AA:BB:CC:DD:EE:33"
    second_source = "AA:BB:CC:DD:EE:44"
    cancel_first = manager.async_register_scanner(FakeScanner(first_source, "hci3"))
    cancel_second = manager.async_register_scanner(FakeScanner(second_source, "hci4"))
    constant = {0x0BA9: b"\x01\x02"}
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(
        address, b"\x01", -90, start, first_source, constant, connectable=False
    )
    _inject_event_payload(
        address, b"\x02", -90, start + 1, second_source, connectable=False
    )

    _inject_event_payload(
        address, b"\x02", -50, start + 1.1, HCI0_SOURCE_ADDRESS, constant
    )
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == HCI0_SOURCE_ADDRESS
    cancel()
    cancel_second()
    cancel_first()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_copy_without_owner_merged_key_opens_connectable_path(
    register_hci0_scanner: None,
) -> None:
    """A copy lacking a key the owner merged in still opens the connectable path."""
    address = "44:44:33:11:23:60"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    constant = {0x0BA9: b"\x01\x02"}
    cancel = manager.async_register_event_driven(address)
    for payload, offset in ((b"\x01", 0.0), (b"\x02", 1.0)):
        _inject_event_payload(
            address,
            payload,
            -90,
            start + offset,
            non_connectable_source,
            constant,
            connectable=False,
        )

    # The connectable scanner's copy lacks the owner's merged manufacturer data
    _inject_event_payload(address, b"\x02", -50, start + 1.1, HCI0_SOURCE_ADDRESS)
    service_info = manager.async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == non_connectable_source
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == HCI0_SOURCE_ADDRESS
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_latest_copy_replaces_entry_missing_event_key(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A connectable entry lacking the latest event's key isn't kept by RSSI."""
    address = "44:44:33:11:23:61"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    event = {1: b"\x01"}
    cancel = manager.async_register_event_driven(address)
    # The strong connectable scanner has only the constant service data
    _inject_event_payload(address, b"\x00", -50, start, HCI0_SOURCE_ADDRESS)
    # The event is in manufacturer data, heard only by the non-connectable one
    _inject_event_payload(
        address, b"\x00", -90, start + 1, non_connectable_source, event, False
    )

    # The weaker connectable scanner delivers its copy of the event
    _inject_event_payload(
        address, b"\x00", -90, start + 1.1, HCI1_SOURCE_ADDRESS, event
    )
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == HCI1_SOURCE_ADDRESS
    assert connectable_info.manufacturer_data == event

    # A constant-only repeat from the strong scanner lacks the event, so it
    # doesn't replace the complete entry
    _inject_event_payload(address, b"\x00", -50, start + 1.2, HCI0_SOURCE_ADDRESS)
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == HCI1_SOURCE_ADDRESS
    assert connectable_info.manufacturer_data == event
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_return_to_earlier_value_updates_both_histories(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A device going back to an earlier value updates connectable history too."""
    address = "44:44:33:11:23:62"
    start = 50.0
    manager = get_manager()
    cancel = manager.async_register_event_driven(address)
    for payload, offset in ((b"\x01", 0.0), (b"\x02", 1.0), (b"\x01", 2.0)):
        _inject_event_payload(
            address, payload, -50, start + offset, HCI0_SOURCE_ADDRESS
        )

    for connectable in (False, True):
        service_info = manager.async_last_service_info(address, connectable)
        assert service_info is not None
        assert service_info.service_data["fcd2"] == b"\x01"
        assert service_info.time == start + 2

    # Another scanner's late copy of the second value doesn't bring it back
    _inject_event_payload(address, b"\x02", -90, start + 2.5, HCI1_SOURCE_ADDRESS)
    for connectable in (False, True):
        service_info = manager.async_last_service_info(address, connectable)
        assert service_info is not None
        assert service_info.source == HCI0_SOURCE_ADDRESS
        assert service_info.service_data["fcd2"] == b"\x01"
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_advertisement_without_data(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """An advertisement without data follows the normal rules."""
    address = "44:44:33:11:23:65"
    start = 50.0
    manager = get_manager()
    cancel = manager.async_register_event_driven(address)
    device = generate_ble_device(address, "event")
    name_only = generate_advertisement_data(local_name="event", rssi=-50)
    # The first advertisement after registering carries no data
    inject_advertisement_with_time_and_source(
        device, name_only, start, HCI0_SOURCE_ADDRESS
    )
    service_info = manager.async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == HCI0_SOURCE_ADDRESS

    # The first event still counts as new, from any scanner
    _inject_event_payload(address, b"\x01", -90, start + 1, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x01"
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_first_sighting_merged_key_opens_connectable_path(
    register_hci0_scanner: None,
) -> None:
    """A merged key in the first sighting doesn't hide the connectable path."""
    address = "44:44:33:11:23:64"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    cancel = manager.async_register_event_driven(address)
    # The first sighting carries a manufacturer value the scanner merged in
    _inject_event_payload(
        address,
        b"\x01",
        -90,
        start,
        non_connectable_source,
        {0x0BA9: b"\x01\x02"},
        connectable=False,
    )

    _inject_event_payload(address, b"\x01", -50, start + 0.1, HCI0_SOURCE_ADDRESS)
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == HCI0_SOURCE_ADDRESS
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_connectable_owner_return_to_earlier_value(
    register_hci1_scanner: None,
) -> None:
    """The connectable owner's earlier value updates it while all history is held."""
    address = "44:44:33:11:23:63"
    start = 50.0
    manager = get_manager()
    non_connectable_source = "AA:BB:CC:DD:EE:33"
    cancel_scanner = manager.async_register_scanner(
        FakeScanner(non_connectable_source, "hci3")
    )
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -90, start, HCI1_SOURCE_ADDRESS)
    _inject_event_payload(
        address, b"\x02", -90, start + 1, non_connectable_source, connectable=False
    )
    _inject_event_payload(address, b"\x02", -90, start + 1.1, HCI1_SOURCE_ADDRESS)

    # The connectable owner's next packet goes back to the first value
    _inject_event_payload(address, b"\x01", -90, start + 2, HCI1_SOURCE_ADDRESS)
    connectable_info = manager.async_last_service_info(address, True)
    assert connectable_info is not None
    assert connectable_info.source == HCI1_SOURCE_ADDRESS
    assert connectable_info.service_data["fcd2"] == b"\x01"
    cancel()
    cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_owner_repeat_refreshes_history(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """A repeat from the scanner that owns the device still refreshes its time."""
    address = "44:44:33:11:23:55"
    start = 50.0
    cancel = get_manager().async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x02", -90, start + 5, HCI1_SOURCE_ADDRESS)

    _inject_event_payload(address, b"\x02", -90, start + 6, HCI1_SOURCE_ADDRESS)
    service_info = get_manager().async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == HCI1_SOURCE_ADDRESS
    assert service_info.time == start + 6
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_repeat_takes_over_from_silent_owner(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """Repeats are held only while the owner's advertisement is recent."""
    address = "44:44:33:11:23:57"
    start = 50.0
    cancel = get_manager().async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x02", -90, start + 5, HCI1_SOURCE_ADDRESS)

    # The owner goes silent while the strong scanner keeps hearing the same
    # payload often enough that it never counts as new
    for offset in (6, 9, 12):
        _inject_event_payload(
            address, b"\x02", -50, start + offset, HCI0_SOURCE_ADDRESS
        )
        service_info = get_manager().async_last_service_info(address, False)
        assert service_info is not None
        assert service_info.source == HCI1_SOURCE_ADDRESS

    # Once the owner's advertisement is older than the window, the normal
    # rules apply and the much stronger scanner takes over
    _inject_event_payload(
        address,
        b"\x02",
        -50,
        start + 5 + EVENT_DRIVEN_REPEAT_SECONDS,
        HCI0_SOURCE_ADDRESS,
    )
    service_info = get_manager().async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == HCI0_SOURCE_ADDRESS
    assert service_info.time == start + 5 + EVENT_DRIVEN_REPEAT_SECONDS
    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
@pytest.mark.parametrize("owner_gone", ["stopped", "unregistered"])
async def test_event_driven_repeat_takes_over_when_owner_is_gone(
    register_hci0_scanner: None,
    owner_gone: str,
) -> None:
    """A repeat from another scanner wins when the owner no longer scans."""
    address = "44:44:33:11:23:56"
    start = 50.0
    manager = get_manager()
    weak_source = "AA:BB:CC:DD:EE:22"
    weak_scanner = FakeScanner(weak_source, "hci2")
    weak_scanner.connectable = True
    cancel_scanner = manager.async_register_scanner(weak_scanner, connection_slots=5)
    cancel = manager.async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x02", -90, start + 5, weak_source)

    if owner_gone == "stopped":
        weak_scanner.scanning = False
    else:
        cancel_scanner()

    _inject_event_payload(address, b"\x02", -50, start + 6, HCI0_SOURCE_ADDRESS)
    service_info = manager.async_last_service_info(address, False)
    assert service_info is not None
    assert service_info.source == HCI0_SOURCE_ADDRESS
    cancel()
    if owner_gone == "stopped":
        cancel_scanner()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_event_driven_registrations_are_counted(
    register_hci0_scanner: None,
    register_hci1_scanner: None,
) -> None:
    """The address stays event-driven until every registration is removed."""
    address = "44:44:33:11:23:52"
    start = 50.0
    manager = get_manager()
    cancel_first = manager.async_register_event_driven(address)
    cancel_second = manager.async_register_event_driven(address)
    _inject_event_payload(address, b"\x01", -50, start, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x01", -90, start + 0.1, HCI1_SOURCE_ADDRESS)

    cancel_first()
    # Calling a callback again leaves the other registration in place
    cancel_first()
    _inject_event_payload(address, b"\x02", -90, start + 5, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x02"

    cancel_second()
    cancel_second()
    assert address not in manager._event_driven
    assert address not in manager._event_driven_registrations
    _inject_event_payload(address, b"\x03", -50, start + 10, HCI0_SOURCE_ADDRESS)
    _inject_event_payload(address, b"\x04", -90, start + 15, HCI1_SOURCE_ADDRESS)
    assert _last_payload(address) == b"\x03"


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_apple_proximity_pairing_not_filtered(
    register_hci0_scanner: None,
) -> None:
    """Apple proximity pairing (0x07) adverts pass the Apple noise filter."""
    manager = get_manager()
    address = "44:44:33:11:23:48"
    device = generate_ble_device(address, "airpods")
    seen: list[BluetoothServiceInfoBleak] = []
    cancel = manager.async_register_advertisement_callback(seen.append, address)

    noise = generate_advertisement_data(
        manufacturer_data={76: b"\x01\x00"}, service_uuids=[]
    )
    inject_advertisement_with_source(device, noise, "hci0")
    assert not seen
    assert address not in manager._all_history

    proximity_pairing = generate_advertisement_data(
        manufacturer_data={76: b"\x07\x19" + bytes(25)}, service_uuids=[]
    )
    inject_advertisement_with_source(device, proximity_pairing, "hci0")
    assert len(seen) == 1
    assert address in manager._all_history
    cancel()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_same_source_manufacturer_data_order(
    register_hci0_scanner: None,
) -> None:
    """
    A new dict from the same scanner is dispatched only if its order changed.

    Bleak scanners build a new dict for every advertisement, so an equal dict
    in the same order is a repeat, while an earlier company ID that moved is a
    returning reading.
    """
    manager = get_manager()
    address = "44:44:33:11:23:49"
    device = generate_ble_device(address, "tp357")

    def _inject(manufacturer_data: dict[int, bytes]) -> None:
        inject_advertisement_with_source(
            device,
            generate_advertisement_data(manufacturer_data=manufacturer_data),
            "hci0",
        )

    seen: list[BluetoothServiceInfoBleak] = []
    with patch.object(manager, "_subclass_discover_info", seen.append):
        _inject({0x01C2: b"\x01", 0x02C2: b"\x01", 0x0A: b"\x02"})
        _inject({0x01C2: b"\x01", 0x02C2: b"\x01", 0x0A: b"\x02"})
        assert len(seen) == 1
        _inject({0x02C2: b"\x01", 0x01C2: b"\x01", 0x0A: b"\x02"})
        assert len(seen) == 2
