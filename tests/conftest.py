import socket
from collections.abc import AsyncGenerator, Callable, Generator, Iterable
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from bleak.backends.scanner import AdvertisementData, BLEDevice
from bleak_retry_connector import BleakSlotManager
from bluetooth_adapters import AdapterDetails, BluetoothAdapters

from habluetooth import (
    BaseHaRemoteScanner,
    BaseHaScanner,
    BluetoothManager,
    get_manager,
    set_manager,
)
from habluetooth import scanner_bleak as bluetooth_scanner


class FakeBluetoothAdapters(BluetoothAdapters):
    @property
    def adapters(self) -> dict[str, AdapterDetails]:
        return {}

    @property
    def default_adapter(self) -> str:
        return "hci0"


class FakeScannerMixin:
    def get_discovered_device_advertisement_data(
        self, address: str
    ) -> tuple[BLEDevice, AdvertisementData] | None:
        """Return the advertisement data for a discovered device."""
        return self.discovered_devices_and_advertisement_data.get(address)  # type: ignore[attr-defined]

    @property
    def discovered_addresses(self) -> Iterable[str]:
        """Return an iterable of discovered devices."""
        return self.discovered_devices_and_advertisement_data  # type: ignore[attr-defined]


class FakeScanner(FakeScannerMixin, BaseHaScanner):
    """Fake scanner."""

    @property
    def discovered_devices(self) -> list[BLEDevice]:
        """Return a list of discovered devices."""
        return []

    @property
    def discovered_devices_and_advertisement_data(
        self,
    ) -> dict[str, tuple[BLEDevice, AdvertisementData]]:
        """Return a list of discovered devices and their advertisement data."""
        return {}


class PatchableBluetoothManager(BluetoothManager):
    """Patchable Bluetooth Manager for testing."""


@pytest_asyncio.fixture(autouse=True)
async def manager() -> AsyncGenerator[None, None]:
    slot_manager = BleakSlotManager()
    bluetooth_adapters = FakeBluetoothAdapters()
    manager = PatchableBluetoothManager(bluetooth_adapters, slot_manager)
    set_manager(manager)
    await manager.async_setup()
    yield
    manager.async_stop()


@pytest_asyncio.fixture(name="enable_bluetooth")
async def mock_enable_bluetooth(
    mock_bleak_scanner_start: MagicMock,
    mock_bluetooth_adapters: None,
) -> AsyncGenerator[None, None]:
    """Fixture to mock starting the bleak scanner."""
    manager = get_manager()
    assert manager._bluetooth_adapters is not None
    await manager.async_setup()
    yield
    manager._all_history.clear()
    manager._connectable_history.clear()
    manager._name_cache.clear()
    manager._unavailable_callbacks.clear()
    manager._connectable_unavailable_callbacks.clear()
    manager._bleak_callbacks.clear()
    manager._fallback_intervals.clear()
    manager._intervals.clear()
    manager._adapter_sources.clear()
    manager._adapters.clear()
    manager._sources.clear()
    manager._allocations.clear()
    manager._non_connectable_scanners.clear()
    manager._connectable_scanners.clear()


@pytest.fixture(scope="session")
def mock_bluetooth_adapters() -> Generator[None, None, None]:
    """Fixture to mock bluetooth adapters."""
    with (
        patch("bluetooth_auto_recovery.recover_adapter"),
        patch("bluetooth_adapters.systems.platform.system", return_value="Linux"),
        patch("bluetooth_adapters.systems.linux.LinuxAdapters.refresh"),
        patch(
            "bluetooth_adapters.systems.linux.LinuxAdapters.adapters",
            {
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
            },
        ),
    ):
        yield


@pytest.fixture
def mock_bleak_scanner_start() -> Generator[MagicMock, None, None]:
    """Fixture to mock starting the bleak scanner."""
    bluetooth_scanner.OriginalBleakScanner.stop = AsyncMock()
    with (
        patch.object(
            bluetooth_scanner.OriginalBleakScanner,
            "start",
        ) as mock_bleak_scanner_start,
        patch.object(bluetooth_scanner, "HaScanner"),
    ):
        yield mock_bleak_scanner_start


@pytest.fixture(name="two_adapters")
def two_adapters_fixture():
    """Fixture that mocks two adapters on Linux."""
    with (
        patch(
            "habluetooth.scanner_bleak.platform.system",
            return_value="Linux",
        ),
        patch("bluetooth_adapters.systems.platform.system", return_value="Linux"),
        patch("bluetooth_adapters.systems.linux.LinuxAdapters.refresh"),
        patch(
            "bluetooth_adapters.systems.linux.LinuxAdapters.adapters",
            {
                "hci0": {
                    "address": "00:00:00:00:00:01",
                    "hw_version": "usb:v1D6Bp0246d053F",
                    "passive_scan": False,
                    "sw_version": "homeassistant",
                    "manufacturer": "ACME",
                    "product": "Bluetooth Adapter 5.0",
                    "product_id": "aa01",
                    "vendor_id": "cc01",
                    "connection_slots": 1,
                },
                "hci1": {
                    "address": "00:00:00:00:00:02",
                    "hw_version": "usb:v1D6Bp0246d053F",
                    "passive_scan": True,
                    "sw_version": "homeassistant",
                    "manufacturer": "ACME",
                    "product": "Bluetooth Adapter 5.0",
                    "product_id": "aa01",
                    "vendor_id": "cc01",
                    "connection_slots": 2,
                },
            },
        ),
    ):
        yield


@pytest.fixture(name="macos_adapter")
def macos_adapter() -> Generator[None, None, None]:
    """Fixture that mocks the macos adapter."""
    with (
        patch("bleak.get_platform_scanner_backend_type"),
        patch(
            "habluetooth.scanner_bleak.platform.system",
            return_value="Darwin",
        ),
        patch(
            "bluetooth_adapters.systems.platform.system",
            return_value="Darwin",
        ),
        patch("habluetooth.scanner_bleak.SYSTEM", "Darwin"),
    ):
        yield


@pytest.fixture
def register_hci0_scanner() -> Generator[None, None, None]:
    """Register an hci0 scanner."""
    hci0_scanner = FakeScanner("AA:BB:CC:DD:EE:00", "hci0")
    hci0_scanner.connectable = True
    manager = get_manager()
    cancel = manager.async_register_scanner(hci0_scanner, connection_slots=5)
    yield
    cancel()


@pytest.fixture
def register_hci1_scanner() -> Generator[None, None, None]:
    """Register an hci1 scanner."""
    hci1_scanner = FakeScanner("AA:BB:CC:DD:EE:11", "hci1")
    hci1_scanner.connectable = True
    manager = get_manager()
    cancel = manager.async_register_scanner(hci1_scanner, connection_slots=5)
    yield
    cancel()


@pytest.fixture
def register_non_connectable_scanner() -> Generator[None, None, None]:
    """Register an non connectable remote scanner."""
    remote_scanner = BaseHaRemoteScanner(
        "AA:BB:CC:DD:EE:FF", "non connectable", None, False
    )
    manager = get_manager()
    cancel = manager.async_register_scanner(remote_scanner)
    yield
    cancel()


class MockBluetoothManagerWithCallbacks(BluetoothManager):
    """Mock bluetooth manager that tracks scanner start callbacks."""

    def __init__(self, *args, **kwargs):
        """Initialize the mock manager."""
        super().__init__(*args, **kwargs)
        self.scanner_start_calls = []

    def on_scanner_start(self, scanner):
        """Track scanner start calls."""
        self.scanner_start_calls.append(scanner)
        super().on_scanner_start(scanner)


@pytest.fixture
def mock_manager_with_scanner_callbacks() -> Generator[
    MockBluetoothManagerWithCallbacks, None, None
]:
    """Provide a mock BluetoothManager that tracks scanner start callbacks."""
    mock_bluetooth_adapters = FakeBluetoothAdapters()
    manager = MockBluetoothManagerWithCallbacks(
        mock_bluetooth_adapters,
        slot_manager=MagicMock(),
    )

    # Save the original manager
    original_manager = get_manager()

    # Set our mock manager as the global manager
    set_manager(manager)

    try:
        yield manager
    finally:
        # Restore the original manager
        set_manager(original_manager)


@pytest_asyncio.fixture
async def async_mock_manager_with_scanner_callbacks() -> AsyncGenerator[
    MockBluetoothManagerWithCallbacks, None
]:
    """Provide an async mock BluetoothManager that tracks scanner start callbacks."""
    mock_bluetooth_adapters = FakeBluetoothAdapters()
    manager = MockBluetoothManagerWithCallbacks(
        mock_bluetooth_adapters,
        slot_manager=MagicMock(),
    )

    # Setup the manager
    await manager.async_setup()

    # Save the original manager
    original_manager = get_manager()

    # Set our mock manager as the global manager
    set_manager(manager)

    try:
        yield manager
    finally:
        # Restore the original manager
        set_manager(original_manager)


@pytest.fixture
def dgram_pair() -> Generator[
    Callable[[], tuple[socket.socket, socket.socket]], None, None
]:
    """Return a factory of AF_UNIX datagram socket pairs, all closed on teardown."""
    made: list[socket.socket] = []

    def _make() -> tuple[socket.socket, socket.socket]:
        ours, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        made.extend((ours, peer))
        return ours, peer

    try:
        yield _make
    finally:
        for sock in made:
            sock.close()
