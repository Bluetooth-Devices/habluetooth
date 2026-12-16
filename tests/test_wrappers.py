"""Tests for bluetooth wrappers."""

from __future__ import annotations

import asyncio
import gc
import logging
import sys
from contextlib import contextmanager, suppress
from typing import TYPE_CHECKING, Any, ClassVar
from unittest.mock import AsyncMock, MagicMock, Mock, patch
from unittest.mock import call as mock_call

import bleak
import pytest
import pytest_asyncio
from bleak.backends import BleakBackend
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.descriptor import BleakGATTDescriptor
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import Allocations

from habluetooth import HaBluetoothConnector
from habluetooth import get_manager as _get_manager
from habluetooth.channels.bluez import make_bluez_details
from habluetooth.const import (
    BDADDR_LE_PUBLIC,
    BDADDR_LE_RANDOM,
    CLIENT_DISCONNECT_TIMEOUT,
)
from habluetooth.usage import (
    install_multiple_bleak_catcher,
    uninstall_multiple_bleak_catcher,
)
from habluetooth.wrappers import (
    FILTER_UUIDS,
    HaBleakClientWrapper,
    HaBleakScannerWrapper,
    _get_device_address_type,
)

from . import (
    HCI0_SOURCE_ADDRESS,
    InjectableRemoteScanner,
    generate_advertisement_data,
    generate_ble_device,
    inject_advertisement,
    patch_discovered_devices,
)

if TYPE_CHECKING:
    from collections.abc import (
        AsyncGenerator,
        Awaitable,
        Callable,
        Coroutine,
        Generator,
    )

    from bleak.backends.scanner import AdvertisementData

    from habluetooth.manager import BluetoothManager

    ConnectedClient = tuple[
        bleak.BleakClient, dict[str, Any], dict[str, Callable[[], None]]
    ]


@contextmanager
def mock_shutdown(manager: BluetoothManager) -> Generator[None, None, None]:
    """Mock shutdown of the HomeAssistantBluetoothManager."""
    manager.shutdown = True
    yield
    manager.shutdown = False


class FakeScanner(InjectableRemoteScanner):
    """Wrappers-test scanner that empties _details for routing tests."""

    def __init__(
        self,
        scanner_id: str,
        name: str,
        connector: Any,
        connectable: bool,
    ) -> None:
        """Initialize the scanner."""
        super().__init__(scanner_id, name, connector, connectable)
        self._details: dict[str, str | HaBluetoothConnector] = {}

    def __repr__(self) -> str:
        """Return the representation."""
        return f"FakeScanner({self.name})"


class BaseFakeBleakClient:
    """Base class for fake bleak clients."""

    def __init__(self, address_or_ble_device: BLEDevice | str, **kwargs: Any) -> None:
        """Initialize the fake bleak client."""
        self._device_path = "/dev/test"
        self._device = address_or_ble_device
        assert isinstance(address_or_ble_device, BLEDevice)
        self._address = address_or_ble_device.address

    async def disconnect(self, *args, **kwargs):
        """Disconnect."""

    async def get_services(self, *args, **kwargs):
        """Get services."""
        return []


class FakeBleakClient(BaseFakeBleakClient):
    """Fake bleak client."""

    async def connect(self, *args, **kwargs):
        """Connect."""
        return True

    @property
    def is_connected(self):
        return False


class FakeBleakClientFailsToConnect(BaseFakeBleakClient):
    """Fake bleak client that fails to connect."""

    async def connect(self, *args, **kwargs):
        """Connect."""
        return

    @property
    def is_connected(self):
        return False


class FakeBleakClientRaisesOnConnect(BaseFakeBleakClient):
    """Fake bleak client that raises on connect."""

    async def connect(self, *args, **kwargs):
        """Connect."""
        msg = "Test exception"
        raise ConnectionError(msg)


class FakeBleakClientCancelledOnConnect(BaseFakeBleakClient):
    """Fake bleak client that raises CancelledError on connect."""

    async def connect(self, *args, **kwargs):
        """Connect."""
        raise asyncio.CancelledError


def _generate_ble_device_and_adv_data(
    interface: str, mac: str, rssi: int
) -> tuple[BLEDevice, AdvertisementData]:
    """Generate a BLE device with adv data."""
    return (
        generate_ble_device(
            mac,
            "any",
            delegate="",
            details={"path": f"/org/bluez/{interface}/dev_{mac}"},
        ),
        generate_advertisement_data(rssi=rssi),
    )


def _make_detection_recorder() -> tuple[
    list[tuple[BLEDevice, AdvertisementData]],
    Callable[[BLEDevice, AdvertisementData], None],
]:
    """Return ``(recorded, callback)``; callback appends ``(device, adv)``."""
    recorded: list[tuple[BLEDevice, AdvertisementData]] = []

    def _record(device: BLEDevice, advertisement_data: AdvertisementData) -> None:
        recorded.append((device, advertisement_data))

    return recorded, _record


def _make_async_detection_recorder() -> tuple[
    list[tuple[BLEDevice, AdvertisementData]],
    Callable[[BLEDevice, AdvertisementData], Awaitable[None]],
]:
    """Async variant of :func:`_make_detection_recorder`."""
    recorded: list[tuple[BLEDevice, AdvertisementData]] = []

    async def _record(device: BLEDevice, advertisement_data: AdvertisementData) -> None:
        recorded.append((device, advertisement_data))

    return recorded, _record


@pytest.fixture(name="install_bleak_catcher")
def install_bleak_catcher_fixture():
    """Fixture that installs the bleak catcher."""
    install_multiple_bleak_catcher()
    yield
    uninstall_multiple_bleak_catcher()


@pytest.fixture(name="mock_platform_client")
def mock_platform_client_fixture():
    """Fixture that mocks the platform client."""
    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClient,
    ):
        yield


@pytest.fixture(name="mock_platform_client_that_fails_to_connect")
def mock_platform_client_that_fails_to_connect_fixture():
    """Fixture that mocks the platform client that fails to connect."""
    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientFailsToConnect,
    ):
        yield


@pytest.fixture(name="mock_platform_client_that_raises_on_connect")
def mock_platform_client_that_raises_on_connect_fixture():
    """Fixture that mocks the platform client that fails to connect."""
    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientRaisesOnConnect,
    ):
        yield


@pytest.fixture(name="mock_platform_client_that_cancels_on_connect")
def mock_platform_client_that_cancels_on_connect_fixture():
    """Fixture that mocks the platform client that raises CancelledError."""
    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientCancelledOnConnect,
    ):
        yield


def _generate_scanners_with_fake_devices():
    """Generate scanners with fake devices."""
    manager = _get_manager()
    hci0_device_advs = {}
    for i in range(10):
        device, adv_data = _generate_ble_device_and_adv_data(
            "hci0", f"00:00:00:00:00:{i:02x}", rssi=-60
        )
        hci0_device_advs[device.address] = (device, adv_data)
    hci1_device_advs = {}
    for i in range(10):
        device, adv_data = _generate_ble_device_and_adv_data(
            "hci1", f"00:00:00:00:00:{i:02x}", rssi=-80
        )
        hci1_device_advs[device.address] = (device, adv_data)

    scanner_hci0 = FakeScanner("00:00:00:00:00:01", "hci0", None, True)
    scanner_hci1 = FakeScanner("00:00:00:00:00:02", "hci1", None, True)

    for device, adv_data in hci0_device_advs.values():
        scanner_hci0.inject_advertisement(device, adv_data)

    for device, adv_data in hci1_device_advs.values():
        scanner_hci1.inject_advertisement(device, adv_data)

    cancel_hci0 = manager.async_register_scanner(scanner_hci0, connection_slots=2)
    cancel_hci1 = manager.async_register_scanner(scanner_hci1, connection_slots=1)

    return hci0_device_advs, cancel_hci0, cancel_hci1


@pytest_asyncio.fixture
async def connected_client(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> AsyncGenerator[ConnectedClient, None]:
    """A client connected through hci0 plus the scanner cancel callbacks."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    with patch.object(FakeBleakClient, "is_connected", return_value=True):
        client = bleak.BleakClient(hci0_device_advs["00:00:00:00:00:01"][0])
        await client.connect()
        yield client, hci0_device_advs, {"hci0": cancel_hci0, "hci1": cancel_hci1}
    cancel_hci0()
    cancel_hci1()


async def _settle_disconnects() -> None:
    """Wait for the manager's background tasks to finish."""
    await asyncio.gather(*_get_manager()._background_tasks, return_exceptions=True)
    await asyncio.sleep(0)


async def _hang() -> None:
    await asyncio.Event().wait()


@pytest.mark.asyncio
@pytest.mark.parametrize(("removed", "disconnects"), [("hci0", 1), ("hci1", 0)])
async def test_unregister_scanner_disconnects_only_its_clients(
    connected_client: ConnectedClient, removed: str, disconnects: int
) -> None:
    """Removing a scanner disconnects its clients and nobody else's."""
    _, _, cancel = connected_client
    with patch.object(
        FakeBleakClient, "disconnect", new_callable=AsyncMock
    ) as disconnect_mock:
        cancel[removed]()
        await _settle_disconnects()
    assert disconnect_mock.call_count == disconnects


@pytest.mark.asyncio
async def test_disconnected_client_is_not_disconnected_again(
    connected_client: ConnectedClient,
) -> None:
    """A client that already disconnected is no longer tracked."""
    client, _, cancel = connected_client
    scanner = client._connected_scanner
    with patch.object(FakeBleakClient, "is_connected", False):
        await client.disconnect()
    assert client not in scanner._clients
    with patch.object(
        FakeBleakClient, "disconnect", new_callable=AsyncMock
    ) as disconnect_mock:
        cancel["hci0"]()
        await _settle_disconnects()
    assert disconnect_mock.call_count == 0


@pytest.mark.asyncio
async def test_client_tracking_does_not_keep_client_alive(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Tracked clients are held weakly so a dropped client cannot leak."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    with patch.object(FakeBleakClient, "is_connected", return_value=True):
        client = bleak.BleakClient(hci0_device_advs["00:00:00:00:00:01"][0])
        await client.connect()
        scanner = client._connected_scanner
        assert len(scanner._clients) == 1
        del client
        gc.collect()
        assert len(scanner._clients) == 0
    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.parametrize("reconnected_elsewhere", [False, True])
async def test_disconnect_error_on_unregister_is_logged_not_raised(
    connected_client: ConnectedClient,
    caplog: pytest.LogCaptureFixture,
    reconnected_elsewhere: bool,
) -> None:
    """A failed disconnect is logged; give up re-checks identity first."""
    client, _, cancel = connected_client

    async def _fail_mid_disconnect(*args: Any, **kwargs: Any) -> None:
        if reconnected_elsewhere:
            # The client moves on while its disconnect is failing; the
            # handler must not give up the fresh backend.
            client._connected_scanner = MagicMock()
        msg = "nope"
        raise BleakError(msg)

    with patch.object(
        FakeBleakClient,
        "disconnect",
        new_callable=AsyncMock,
        side_effect=_fail_mid_disconnect,
    ):
        cancel["hci0"]()
        await _settle_disconnects()
        assert (client._backend is None) is not reconnected_elsewhere
        if not reconnected_elsewhere:
            assert client._connected_scanner is None
    assert "from removed scanner" in caplog.text


@pytest.mark.asyncio
async def test_client_reconnected_elsewhere_is_not_disconnected(
    connected_client: ConnectedClient,
) -> None:
    """A client that moved to another scanner survives the old one's removal."""
    client, _, cancel = connected_client
    other_scanner = MagicMock()
    with (
        patch.object(client, "_connected_scanner", other_scanner),
        patch.object(
            FakeBleakClient, "disconnect", new_callable=AsyncMock
        ) as disconnect_mock,
    ):
        cancel["hci0"]()
        await _settle_disconnects()
    assert disconnect_mock.call_count == 0


@pytest.mark.asyncio
async def test_reconnect_untracks_from_previous_scanner(
    connected_client: ConnectedClient,
) -> None:
    """Reconnecting drops the stale entry on the previous scanner."""
    client, _, cancel = connected_client
    first_scanner = client._connected_scanner
    assert client in first_scanner._clients
    cancel["hci0"]()
    await _settle_disconnects()
    # The old link is gone; reconnect resolves to the remaining scanner.
    with patch.object(FakeBleakClient, "is_connected", False):
        await client.connect()
    second_scanner = client._connected_scanner
    assert second_scanner is not first_scanner
    assert client not in first_scanner._clients
    assert client in second_scanner._clients


@pytest.mark.asyncio
async def test_disconnect_timeout_on_unregister_is_logged(
    connected_client: ConnectedClient, caplog: pytest.LogCaptureFixture
) -> None:
    """A hanging disconnect is bounded and logged, not pending forever."""
    client, _, cancel = connected_client

    disconnected: list[bleak.BleakClient] = []
    with patch.object(
        FakeBleakClient, "set_disconnected_callback", Mock(), create=True
    ):
        client.set_disconnected_callback(disconnected.append)
    with (
        patch("habluetooth.manager.CLIENT_DISCONNECT_TIMEOUT", 0.0),
        patch.object(FakeBleakClient, "disconnect", side_effect=_hang),
    ):
        cancel["hci0"]()
        await _settle_disconnects()
        assert client._backend is None
        assert client._connected_scanner is None
        assert not client.is_connected
        await asyncio.sleep(0)
    assert disconnected == [client]
    assert "Timed out disconnecting client 00:00:00:00:00:01" in caplog.text


@pytest.mark.asyncio
async def test_stop_cancels_pending_disconnects(
    connected_client: ConnectedClient, caplog: pytest.LogCaptureFixture
) -> None:
    """async_stop cancels disconnect tasks still in flight."""
    _, _, cancel = connected_client
    manager = _get_manager()

    with patch.object(FakeBleakClient, "disconnect", side_effect=_hang):
        cancel["hci0"]()
        tasks = list(manager._background_tasks)
        assert tasks
        # Let the disconnect task start and block on the hung disconnect.
        await asyncio.sleep(0)
        manager.async_stop()
        await asyncio.wait(tasks, timeout=1)
    assert all(task.cancelled() for task in tasks)
    assert "Cancelling 1 background task(s) at stop" in caplog.text
    assert "Cancelled disconnecting 1 client(s)" in caplog.text


@pytest.mark.asyncio
async def test_manager_backend_timeout_is_not_misreported(
    connected_client: ConnectedClient, caplog: pytest.LogCaptureFixture
) -> None:
    """A backend raised TimeoutError logs as an error, not the deadline."""
    _, _, cancel = connected_client
    with patch.object(
        FakeBleakClient,
        "disconnect",
        new_callable=AsyncMock,
        side_effect=TimeoutError("backend"),
    ):
        cancel["hci0"]()
        await _settle_disconnects()
    assert "Error disconnecting client" in caplog.text
    assert "Timed out disconnecting client" not in caplog.text


@pytest.mark.asyncio
async def test_give_up_detaches_the_disconnected_callback(
    install_bleak_catcher: None,
) -> None:
    """Give up silences the orphaned backend's disconnected callback."""
    client = HaBleakClientWrapper(generate_ble_device("00:00:00:00:00:0E", "x"))
    backend: Any = Mock()
    client._backend = backend
    client._give_up()
    backend.set_disconnected_callback.assert_called_once_with(None)
    assert client._backend is None
    assert client._connected_scanner is None
    # Idempotent with no backend left.
    client._give_up()
    backend.set_disconnected_callback.assert_called_once_with(None)


@pytest.mark.asyncio
async def test_give_up_survives_a_backend_that_refuses_to_detach(
    install_bleak_catcher: None, caplog: pytest.LogCaptureFixture
) -> None:
    """A backend that refuses to detach is logged, not fatal."""
    client = HaBleakClientWrapper(generate_ble_device("00:00:00:00:00:0E", "x"))
    refusing: Any = Mock()
    refusing.set_disconnected_callback.side_effect = ValueError("no")
    client._backend = refusing
    client._give_up()
    assert client._backend is None
    assert "could not detach the disconnected callback" in caplog.text
    assert caplog.records[-1].levelname == "WARNING"


@pytest.mark.asyncio
async def test_abort_detaches_the_callback_before_disconnecting(
    install_bleak_catcher: None,
) -> None:
    """A clean abort cannot fire the consumer callback mid connect."""
    client = HaBleakClientWrapper(generate_ble_device("00:00:00:00:00:0E", "x"))
    backend: Any = Mock()
    backend.disconnect = AsyncMock()
    backend.is_connected = False
    client._backend = backend
    aborted = False
    try:
        await client._async_abort_unregistered_mid_connect(MagicMock())
    except BleakError as err:
        aborted = "unregistered during connect" in str(err)
    assert aborted
    assert backend.mock_calls[0] == mock_call.set_disconnected_callback(None)
    assert mock_call.disconnect() in backend.mock_calls


@pytest.mark.asyncio
@pytest.mark.parametrize(("link_up", "notified"), [(True, True), (False, False)])
async def test_give_up_notifies_only_when_the_link_was_up(
    install_bleak_catcher: None, link_up: bool, notified: bool
) -> None:
    """The consumer hears about a give up once, not twice."""
    client = HaBleakClientWrapper(generate_ble_device("00:00:00:00:00:0E", "x"))
    disconnected: list[bleak.BleakClient] = []
    client.set_disconnected_callback(disconnected.append)
    backend: Any = Mock()
    backend.is_connected = link_up
    client._backend = backend
    client._give_up(notify=True)
    await asyncio.sleep(0)
    assert (disconnected == [client]) is notified


@pytest.mark.asyncio
async def test_failed_disconnect_with_link_down_untracks(
    connected_client: ConnectedClient,
) -> None:
    """A raising disconnect still untracks when the link actually dropped."""
    client, _, _ = connected_client
    scanner = client._connected_scanner
    with (
        patch.object(FakeBleakClient, "is_connected", False),
        patch.object(
            FakeBleakClient,
            "disconnect",
            new_callable=AsyncMock,
            side_effect=BleakError("nope"),
        ),
        pytest.raises(BleakError),
    ):
        await client.disconnect()
    assert client not in scanner._clients
    assert client._connected_scanner is None


@pytest.mark.asyncio
async def test_failed_disconnect_keeps_client_tracked(
    connected_client: ConnectedClient,
) -> None:
    """A disconnect that raises with the link still up keeps the client tracked."""
    client, _, _ = connected_client
    scanner = client._connected_scanner
    with (
        patch.object(
            FakeBleakClient,
            "disconnect",
            new_callable=AsyncMock,
            side_effect=BleakError("nope"),
        ),
        pytest.raises(BleakError),
    ):
        await client.disconnect()
    assert client in scanner._clients


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("disconnect_effect", "zero_timeout", "expected_exc", "log_fragment"),
    [
        (None, False, BleakError, None),
        (BleakError("nope"), False, BleakError, "error disconnecting after scanner"),
        (
            TimeoutError("backend"),
            False,
            BleakError,
            "error disconnecting after scanner",
        ),
        (
            asyncio.CancelledError,
            False,
            asyncio.CancelledError,
            "cancelled disconnecting after scanner",
        ),
        (_hang, True, BleakError, "timed out disconnecting after scanner"),
    ],
    ids=["clean", "error", "backend_timeout", "cancelled", "timeout"],
)
async def test_connect_in_flight_when_scanner_unregisters(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
    caplog: pytest.LogCaptureFixture,
    disconnect_effect: Any,
    zero_timeout: bool,
    expected_exc: type[BaseException],
    log_fragment: str | None,
) -> None:
    """A connect that finishes after its scanner unregistered is torn down."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    original_connect = FakeBleakClient.connect

    async def _connect_and_unregister(
        self: FakeBleakClient, *args: Any, **kwargs: Any
    ) -> None:
        await original_connect(self, *args, **kwargs)
        # The scanner goes away while the connect is still in flight.
        cancel_hci0()

    timeout = 0.0 if zero_timeout else CLIENT_DISCONNECT_TIMEOUT
    with (
        patch("habluetooth.wrappers.CLIENT_DISCONNECT_TIMEOUT", timeout),
        patch.object(FakeBleakClient, "is_connected", return_value=True),
        patch.object(FakeBleakClient, "connect", _connect_and_unregister),
        patch.object(
            FakeBleakClient,
            "disconnect",
            new_callable=AsyncMock,
            side_effect=disconnect_effect,
        ) as disconnect_mock,
    ):
        client = bleak.BleakClient(hci0_device_advs["00:00:00:00:00:01"][0])
        with pytest.raises(expected_exc):
            await client.connect()
        assert client._backend is None
    assert disconnect_mock.call_count == 1
    if log_fragment is not None:
        assert log_fragment in caplog.text
    cancel_hci1()


@pytest.mark.asyncio
async def test_dropped_link_is_not_disconnected_on_unregister(
    connected_client: ConnectedClient, caplog: pytest.LogCaptureFixture
) -> None:
    """A client whose link already dropped is untracked, not disconnected."""
    client, _, cancel = connected_client
    with (
        patch.object(FakeBleakClient, "is_connected", False),
        patch.object(
            FakeBleakClient, "disconnect", new_callable=AsyncMock
        ) as disconnect_mock,
    ):
        cancel["hci0"]()
        await _settle_disconnects()
        assert client._connected_scanner is None
    assert disconnect_mock.call_count == 0
    assert "already down; not disconnecting" in caplog.text


@pytest.mark.asyncio
async def test_track_moves_client_between_scanners(
    connected_client: ConnectedClient,
) -> None:
    """Tracking follows the client when it roams to another scanner."""
    client, _, _ = connected_client
    manager = _get_manager()
    first = client._connected_scanner
    second = next(s for s in manager._sources.values() if s is not first)
    client._track(second, client._connected_device)
    assert client not in first._clients
    assert client in second._clients
    assert client._connected_scanner is second


@pytest.mark.asyncio
async def test_no_disconnects_scheduled_after_stop(
    connected_client: ConnectedClient, caplog: pytest.LogCaptureFixture
) -> None:
    """A scanner unregistering after async_stop schedules nothing."""
    _, _, cancel = connected_client
    manager = _get_manager()
    manager.async_stop()
    cancel["hci0"]()
    assert not manager._background_tasks
    assert "Shutdown; not disconnecting 1 client(s)" in caplog.text


@pytest.mark.asyncio
async def test_background_task_exception_is_logged(
    two_adapters: None,
    enable_bluetooth: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An exception escaping a background task is logged, not lost."""
    manager = _get_manager()

    async def _boom() -> None:
        msg = "boom"
        raise ValueError(msg)

    manager._async_add_background_task(_boom(), "boom task")
    await _settle_disconnects()
    assert "Background task boom task failed" in caplog.text


@pytest.mark.asyncio
async def test_disconnect_untracks_even_if_backend_still_reports_connected(
    connected_client: ConnectedClient,
) -> None:
    """A clean disconnect untracks even when the backend clears state late."""
    client, _, _ = connected_client
    scanner = client._connected_scanner
    # The fixture pins is_connected True, simulating a backend that only
    # clears its state asynchronously; the clean return must still untrack.
    with patch.object(FakeBleakClient, "disconnect", new_callable=AsyncMock):
        await client.disconnect()
    assert client not in scanner._clients
    assert client._connected_scanner is None


@pytest.mark.asyncio
@pytest.mark.parametrize("reconnected_elsewhere", [False, True])
async def test_base_exception_from_disconnect_gives_up_client(
    connected_client: ConnectedClient,
    caplog: pytest.LogCaptureFixture,
    reconnected_elsewhere: bool,
) -> None:
    """A BaseException escaping a child is logged; give up re-checks identity."""
    client, _, cancel = connected_client

    async def _cancel_mid_disconnect(*args: Any, **kwargs: Any) -> None:
        if reconnected_elsewhere:
            # The client moves on while the gather is still settling; the
            # late results pass must not give it up.
            client._connected_scanner = MagicMock()
        raise asyncio.CancelledError

    with patch.object(
        FakeBleakClient,
        "disconnect",
        new_callable=AsyncMock,
        side_effect=_cancel_mid_disconnect,
    ):
        cancel["hci0"]()
        await _settle_disconnects()
        assert (client._backend is None) is not reconnected_elsewhere
    assert "Unexpected error disconnecting client" in caplog.text


@pytest.mark.asyncio
async def test_set_connection_params_disconnected_is_quiet(
    connected_client: ConnectedClient, caplog: pytest.LogCaptureFixture
) -> None:
    """No upgrade-the-backend warning for a client that is not connected."""
    client, _, _ = connected_client
    with patch.object(FakeBleakClient, "is_connected", False):
        await client.disconnect()
        await client.set_connection_params(6, 6, 0, 1000)
    assert "Upgrade the backend library" not in caplog.text
    assert "not setting connection params" in caplog.text


@pytest.mark.asyncio
async def test_disconnect_without_backend_untracks_stale_pointers(
    connected_client: ConnectedClient,
) -> None:
    """Disconnect with no backend clears pointers left by a failed teardown."""
    client, _, _ = connected_client
    scanner = client._connected_scanner
    assert client in scanner._clients
    with patch.object(FakeBleakClient, "is_connected", False):
        client._backend = None
        await client.disconnect()
    assert client not in scanner._clients
    assert client._connected_scanner is None
    assert client._connected_device is None


@pytest.mark.asyncio
async def test_disconnect_without_connected_scanner(
    install_bleak_catcher: None,
) -> None:
    """Disconnect with a backend but no recorded scanner is a no-op untrack."""
    client = HaBleakClientWrapper(generate_ble_device("00:00:00:00:00:0F", "x"))
    client._backend = FakeBleakClient(generate_ble_device("00:00:00:00:00:0F", "x"))
    assert client._connected_scanner is None
    await client.disconnect()


@pytest.mark.asyncio
async def test_disconnect_keeps_other_clients_tracked(
    connected_client: ConnectedClient,
) -> None:
    """Untracking one client leaves the scanner's other clients tracked."""
    first, hci0_device_advs, _ = connected_client
    second = bleak.BleakClient(hci0_device_advs["00:00:00:00:00:02"][0])
    await second.connect()
    scanner = first._connected_scanner
    assert len(scanner._clients) == 2
    with patch.object(FakeBleakClient, "is_connected", False):
        await first.disconnect()
    assert set(scanner._clients) == {second}


@pytest.mark.asyncio
async def test_test_switch_adapters_when_out_of_slots(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Ensure we try another scanner when one runs out of slots."""
    manager = _get_manager()
    # hci0 has an rssi of -60, hci1 has an rssi of -80
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    # hci0 has 2 slots, hci1 has 1 slot
    with (
        patch.object(manager.slot_manager, "release_slot") as release_slot_mock,
        patch.object(
            manager.slot_manager, "allocate_slot", return_value=True
        ) as allocate_slot_mock,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        with patch.object(FakeBleakClient, "is_connected", return_value=True):
            client = bleak.BleakClient(ble_device)
            await client.connect()
        assert allocate_slot_mock.call_count == 1
        assert release_slot_mock.call_count == 0

    # All adapters are out of slots
    with (
        patch.object(manager.slot_manager, "release_slot") as release_slot_mock,
        patch.object(
            manager.slot_manager, "allocate_slot", return_value=False
        ) as allocate_slot_mock,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:02"][0]
        client = bleak.BleakClient(ble_device)
        with pytest.raises(
            bleak.exc.BleakError,
            match=(
                r"No backend with an available connection slot that can reach "
                r"address .* was found:.*connectable=True"
            ),
        ):
            await client.connect()
        assert allocate_slot_mock.call_count == 2
        assert release_slot_mock.call_count == 0

    # When hci0 runs out of slots, we should try hci1
    def _allocate_slot_mock(ble_device: BLEDevice) -> bool:
        return "hci1" in ble_device.details["path"]

    with (
        patch.object(manager.slot_manager, "release_slot") as release_slot_mock,
        patch.object(  # type: ignore[assignment]
            manager.slot_manager, "allocate_slot", _allocate_slot_mock
        ) as allocate_slot_mock,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:03"][0]
        with patch.object(FakeBleakClient, "is_connected", return_value=True):
            client = bleak.BleakClient(ble_device)
            await client.connect()
        assert release_slot_mock.call_count == 0

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_no_backend_error_survives_diagnostics_failure(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """A failing diagnostics builder must not mask the no-backend BleakError."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    with (
        patch.object(manager.slot_manager, "allocate_slot", return_value=False),
        patch.object(
            manager,
            "async_address_reachability_diagnostics",
            side_effect=RuntimeError("boom"),
        ),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:02"][0]
        client = bleak.BleakClient(ble_device)
        with pytest.raises(
            bleak.exc.BleakError,
            match=(
                r"No backend with an available connection slot that can reach "
                r"address .* was found$"
            ),
        ):
            await client.connect()

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_backend_id_property(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Ensure BleakClient.backend_id is readable before and after connect."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
    client = bleak.BleakClient(ble_device)
    # Before connect(), backend_id must be readable (regression for #399).
    assert client.backend_id == ""
    with patch.object(FakeBleakClient, "is_connected", return_value=True):
        await client.connect()
    # After connect(), backend_id reflects the selected backend.
    assert client.backend_id
    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_release_slot_on_connect_failure(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client_that_raises_on_connect: None,
) -> None:
    """Ensure the slot gets released on connection failure."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    # hci0 has 2 slots, hci1 has 1 slot
    with (
        patch.object(manager.slot_manager, "release_slot") as release_slot_mock,
        patch.object(
            manager.slot_manager, "allocate_slot", return_value=True
        ) as allocate_slot_mock,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        with pytest.raises(ConnectionError):
            await client.connect()
        assert allocate_slot_mock.call_count == 1
        assert release_slot_mock.call_count == 1

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_release_slot_on_connect_exception(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client_that_raises_on_connect: None,
) -> None:
    """Ensure the slot gets released on connection exception."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    # hci0 has 2 slots, hci1 has 1 slot
    with (
        patch.object(manager.slot_manager, "release_slot") as release_slot_mock,
        patch.object(
            manager.slot_manager, "allocate_slot", return_value=True
        ) as allocate_slot_mock,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        with pytest.raises(ConnectionError) as exc_info:
            await client.connect()
        assert str(exc_info.value) == "Test exception"
        assert allocate_slot_mock.call_count == 1
        assert release_slot_mock.call_count == 1

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_release_slot_and_clear_backend_on_cancelled(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client_that_cancels_on_connect: None,
) -> None:
    """Ensure CancelledError still releases the slot and clears _backend."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    with (
        patch.object(manager.slot_manager, "release_slot") as release_slot_mock,
        patch.object(
            manager.slot_manager, "allocate_slot", return_value=True
        ) as allocate_slot_mock,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        with pytest.raises(asyncio.CancelledError):
            await client.connect()
        assert allocate_slot_mock.call_count == 1
        assert release_slot_mock.call_count == 1
        # Regression: CancelledError used to leave _backend set because the
        # cleanup ran in `except Exception` rather than `finally`.
        assert client._backend is None

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_remote_scanner_connect_failure_skips_local_slot_release(
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """
    Ensure remote-scanner connect failure clears _backend without slot release.

    Covers the not-taken branch of ``if not wrapped_backend.source:`` in
    ``HaBleakClientWrapper.connect()``. When the chosen backend belongs to a
    remote (proxy) scanner, ``wrapped_backend.source`` is truthy and
    ``manager.async_release_connection_slot`` must not run — slot accounting
    for proxies is owned by the firmware and reported via
    ``async_on_allocation_changed``.
    """
    manager = _get_manager()

    fake_connector = HaBluetoothConnector(
        client=FakeBleakClientRaisesOnConnect,
        source="remote_scanner",
        can_connect=lambda: True,
    )
    remote_scanner = FakeScanner(
        "remote_scanner", "ESPHome Device", fake_connector, True
    )
    cancel_remote = manager.async_register_scanner(remote_scanner)

    device = generate_ble_device(
        "AA:BB:CC:DD:EE:FF", "Test Device", {"source": "remote_scanner"}
    )
    adv_data = generate_advertisement_data(local_name="Test Device", rssi=-50)
    remote_scanner.inject_advertisement(device, adv_data)
    await asyncio.sleep(0)

    with (
        patch.object(manager.slot_manager, "release_slot") as release_slot_mock,
        patch.object(
            manager.slot_manager, "allocate_slot", return_value=True
        ) as allocate_slot_mock,
    ):
        client = bleak.BleakClient("AA:BB:CC:DD:EE:FF")
        with pytest.raises(ConnectionError):
            await client.connect()
        # Local-adapter slot manager must not be touched on the remote path.
        assert allocate_slot_mock.call_count == 0
        assert release_slot_mock.call_count == 0
        # Backend is cleared on every failure path.
        assert client._backend is None
        # _finished_connecting still runs, so the in-progress counter is empty.
        assert remote_scanner._connect_in_progress == {}

    cancel_remote()


@pytest.mark.asyncio
async def test_switch_adapters_on_failure(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure we try the next best adapter after a failure."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
    client = bleak.BleakClient(ble_device)

    class FakeBleakClientFailsHCI0Only(BaseFakeBleakClient):
        """Fake bleak client that fails to connect on hci0."""

        async def connect(self, *args: Any, **kwargs: Any) -> None:
            """Connect."""
            assert isinstance(self._device, BLEDevice)
            if "/hci0/" in self._device.details["path"]:
                msg = "Failed to connect on hci0"
                raise BleakError(msg)

        @property
        def is_connected(self) -> bool:
            return True

    class FakeBleakClientFailsHCI1Only(BaseFakeBleakClient):
        """Fake bleak client that fails to connect on hci1."""

        async def connect(self, *args: Any, **kwargs: Any) -> None:
            """Connect."""
            assert isinstance(self._device, BLEDevice)
            if "/hci1/" in self._device.details["path"]:
                msg = "Failed to connect on hci1"
                raise BleakError(msg)

        @property
        def is_connected(self) -> bool:
            return True

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientFailsHCI0Only,
    ):
        # Should try to connect to hci0 first
        with pytest.raises(BleakError):
            await client.connect()
        assert not client.is_connected
        # Should try to connect with hci0 again
        with pytest.raises(BleakError):
            await client.connect()
        assert not client.is_connected

        # After two tries we should switch to hci1
        await client.connect()
        assert client.is_connected

        # ..and we remember that hci1 works as long as the client doesn't change
        await client.connect()
        assert client.is_connected

        # If we replace the client, we should remember hci0 is failing
        client = bleak.BleakClient(ble_device)

        await client.connect()
        assert client.is_connected

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientFailsHCI1Only,
    ):
        # Should try to connect to hci1 first
        await client.connect()
        assert client.is_connected
        # Should work with hci0 on next attempt
        await client.connect()
        assert client.is_connected
        # Next attempt should also use hci0
        await client.connect()
        assert client.is_connected

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_switch_adapters_on_connecting(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure we try the next best adapter after a failure."""
    # hci0 has an rssi of -60, hci1 has an rssi of -80
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
    client = bleak.BleakClient(ble_device)

    class FakeBleakClientSlowHCI0Connnect(BaseFakeBleakClient):
        """Fake bleak client that connects instantly on hci1 and slow on hci0."""

        valid = False

        async def connect(self, *args: Any, **kwargs: Any) -> None:
            """Connect."""
            assert isinstance(self._device, BLEDevice)
            if "/hci0/" in self._device.details["path"]:
                await asyncio.sleep(0.4)
                self.valid = True
            else:
                self.valid = True

        @property
        def is_connected(self) -> bool:
            return self.valid

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientSlowHCI0Connnect,
    ):
        task = asyncio.create_task(client.connect())
        await asyncio.sleep(0.1)
        assert not task.done()

        task2 = asyncio.create_task(client.connect())
        await asyncio.sleep(0.1)
        assert task2.done()
        await task2
        assert client.is_connected

        task3 = asyncio.create_task(client.connect())
        await asyncio.sleep(0.1)
        assert task3.done()
        await task3
        assert client.is_connected

        await task
        assert client.is_connected

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth", "install_bleak_catcher")
async def test_single_adapter_connection_history(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test connection history failure count."""
    manager = _get_manager()
    scanner_hci0 = FakeScanner(HCI0_SOURCE_ADDRESS, "hci0", None, True)
    unsub_hci0 = manager.async_register_scanner(scanner_hci0, connection_slots=2)
    ble_device, adv_data = _generate_ble_device_and_adv_data(
        "hci0", "00:00:00:00:00:11", rssi=-60
    )
    scanner_hci0.inject_advertisement(ble_device, adv_data)
    service_info = manager.async_last_service_info(
        ble_device.address, connectable=False
    )
    assert service_info is not None
    assert service_info.source == HCI0_SOURCE_ADDRESS

    client = bleak.BleakClient(ble_device)

    class FakeBleakClientFastConnect(BaseFakeBleakClient):
        """Fake bleak client that connects instantly on hci1 and slow on hci0."""

        valid = False

        async def connect(self, *args: Any, **kwargs: Any) -> None:
            """Connect."""
            assert isinstance(self._device, BLEDevice)
            self.valid = "/hci0/" in self._device.details["path"]

        @property
        def is_connected(self) -> bool:
            return self.valid

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientFastConnect,
    ):
        await client.connect()
    unsub_hci0()


@pytest.mark.asyncio
async def test_passing_subclassed_str_as_address(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure the client wrapper can handle a subclassed str as the address."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    class SubclassedStr(str):
        __slots__ = ()

    address = SubclassedStr("00:00:00:00:00:01")
    client = bleak.BleakClient(address)

    class FakeBleakClient(BaseFakeBleakClient):
        """Fake bleak client."""

        async def connect(self, *args, **kwargs):
            """Connect."""
            return

        @property
        def is_connected(self) -> bool:
            return True

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClient,
    ):
        await client.connect()

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_find_device_by_address(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure the client wrapper can handle a subclassed str as the address."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    device = await bleak.BleakScanner.find_device_by_address("00:00:00:00:00:01")
    assert device.address == "00:00:00:00:00:01"
    device = await bleak.BleakScanner().find_device_by_address("00:00:00:00:00:01")
    assert device.address == "00:00:00:00:00:01"


@pytest.mark.asyncio
async def test_find_device_by_filter(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure find_device_by_filter finds a device matching the filter."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    device = await bleak.BleakScanner.find_device_by_filter(
        lambda d, ad: d.address == "00:00:00:00:00:01"
    )
    assert device is not None
    assert device.address == "00:00:00:00:00:01"


@pytest.mark.asyncio
async def test_find_device_by_filter_no_match(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure find_device_by_filter returns None when no device matches."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    device = await bleak.BleakScanner.find_device_by_filter(
        lambda d, ad: d.address == "DE:AD:BE:EF:00:00"
    )
    assert device is None


@pytest.mark.asyncio
async def test_find_device_by_name(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure find_device_by_name finds a device matching the name."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    device = await bleak.BleakScanner.find_device_by_name("any")
    assert device is not None


@pytest.mark.asyncio
async def test_find_device_by_name_no_match(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure find_device_by_name returns None when no device matches."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    device = await bleak.BleakScanner.find_device_by_name("nonexistent")
    assert device is None


@pytest.mark.asyncio
async def test_async_context_manager(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure HaBleakScannerWrapper supports async context manager protocol."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    async with bleak.BleakScanner() as scanner:
        assert scanner.discovered_devices


@pytest.mark.asyncio
async def test_discovered_devices_and_advertisement_data(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure discovered_devices_and_advertisement_data works."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    scanner = bleak.BleakScanner()
    result = scanner.discovered_devices_and_advertisement_data
    assert "00:00:00:00:00:01" in result
    device, adv_data = result["00:00:00:00:00:01"]
    assert device.address == "00:00:00:00:00:01"
    assert adv_data is not None


@pytest.mark.asyncio
async def test_advertisement_data_iterator(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure advertisement_data async iterator yields devices."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    scanner = bleak.BleakScanner()
    devices_found: dict[str, tuple[BLEDevice, AdvertisementData]] = {}
    async for device, adv_data in scanner.advertisement_data():
        devices_found[device.address] = (device, adv_data)
        if "00:00:00:00:00:01" in devices_found:
            break
    assert "00:00:00:00:00:01" in devices_found
    assert devices_found["00:00:00:00:00:01"][1] is not None


@pytest.mark.asyncio
async def test_discover(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Ensure the discover is implemented."""
    _, _cancel_hci0, _cancel_hci1 = _generate_scanners_with_fake_devices()
    devices = await bleak.BleakScanner.discover()
    assert any(device.address == "00:00:00:00:00:01" for device in devices)
    devices_adv = await bleak.BleakScanner.discover(return_adv=True)
    assert "00:00:00:00:00:01" in devices_adv


@pytest.mark.asyncio
async def test_raise_after_shutdown(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client_that_raises_on_connect: None,
) -> None:
    """Ensure the slot gets released on connection exception."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    # hci0 has 2 slots, hci1 has 1 slot
    with mock_shutdown(manager):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        with pytest.raises(BleakError, match="shutdown"):
            await client.connect()
    cancel_hci0()
    cancel_hci1()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_wrapped_instance_with_filter(
    register_hci0_scanner: None,
) -> None:
    """Test wrapped instance with a filter as if it was normal BleakScanner."""
    detected, _device_detected = _make_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    switchbot_adv_2 = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x84"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    empty_device = generate_ble_device("11:22:33:44:55:66", "empty")
    empty_adv = generate_advertisement_data(local_name="empty")

    assert _get_manager() is not None
    scanner = HaBleakScannerWrapper(
        detection_callback=_device_detected,
        filters={"UUIDs": ["cba20d00-224d-11e6-9fb8-0002a5d5c51b"]},
    )
    await scanner.start()

    inject_advertisement(switchbot_device, switchbot_adv_2)
    await asyncio.sleep(0)

    discovered = await scanner.discover(timeout=0)
    assert len(discovered) == 1
    assert discovered == [switchbot_device]
    assert len(detected) == 1

    with patch_discovered_devices([]):
        discovered = await scanner.discover(timeout=0)
        assert len(discovered) == 0
        assert discovered == []

    inject_advertisement(switchbot_device, switchbot_adv)
    assert len(detected) == 2

    # The filter we created in the wrapped scanner with should be respected
    # and we should not get another callback
    inject_advertisement(empty_device, empty_adv)
    assert len(detected) == 2


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_register_detection_callback_deprecated(
    register_hci0_scanner: None,
) -> None:
    """Test the deprecated register_detection_callback still works and warns."""
    detected, _device_detected = _make_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )

    assert _get_manager() is not None
    scanner = HaBleakScannerWrapper(
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
    )

    with pytest.warns(DeprecationWarning, match="register_detection_callback"):
        cancel = scanner.register_detection_callback(_device_detected)

    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    assert len(detected) == 1

    cancel()
    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    assert len(detected) == 1


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_wrapped_instance_with_service_uuids(
    register_hci0_scanner: None,
) -> None:
    """Test wrapped instance with a service_uuids list as normal BleakScanner."""
    detected, _device_detected = _make_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    switchbot_adv_2 = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x84"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    empty_device = generate_ble_device("11:22:33:44:55:66", "empty")
    empty_adv = generate_advertisement_data(local_name="empty")

    assert _get_manager() is not None
    _scanner = HaBleakScannerWrapper(
        detection_callback=_device_detected,
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
    )
    await _scanner.start()

    inject_advertisement(switchbot_device, switchbot_adv)
    inject_advertisement(switchbot_device, switchbot_adv_2)

    await asyncio.sleep(0)

    assert len(detected) == 2

    # The UUIDs list we created in the wrapped scanner with should be respected
    # and we should not get another callback
    inject_advertisement(empty_device, empty_adv)
    assert len(detected) == 2


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_callback_not_registered_until_start(
    register_hci0_scanner: None,
) -> None:
    """Detections are only delivered between start() and stop()."""
    detected, _device_detected = _make_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )

    assert _get_manager() is not None
    scanner = HaBleakScannerWrapper(
        detection_callback=_device_detected,
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
    )

    # Before start() no callbacks should fire even though a callback was
    # provided to the constructor.
    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    assert len(detected) == 0

    # After start() detections are delivered.
    await scanner.start()
    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    assert len(detected) == 1

    # After stop() the callback is deregistered and no longer fires.
    await scanner.stop()
    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    assert len(detected) == 1

    # start() again re-registers the callback.
    await scanner.start()
    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    assert len(detected) == 2


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_set_scanning_filter_reregisters_when_started(
    register_hci0_scanner: None,
) -> None:
    """set_scanning_filter re-registers and applies the new filter when started."""
    detected, _device_detected = _make_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    empty_device = generate_ble_device("11:22:33:44:55:66", "empty")
    empty_adv = generate_advertisement_data(local_name="empty")

    assert _get_manager() is not None
    # No initial filter, so the started scanner matches everything.
    scanner = HaBleakScannerWrapper(detection_callback=_device_detected)
    await scanner.start()

    inject_advertisement(switchbot_device, switchbot_adv)
    inject_advertisement(empty_device, empty_adv)
    await asyncio.sleep(0)
    assert len(detected) == 2

    # An effective filter change while started re-registers the callback with
    # the new filter, so only matching advertisements are delivered afterwards.
    scanner.set_scanning_filter(service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"])
    inject_advertisement(switchbot_device, switchbot_adv)
    inject_advertisement(empty_device, empty_adv)
    await asyncio.sleep(0)
    assert len(detected) == 3


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_start_without_detection_callback(
    register_hci0_scanner: None,
) -> None:
    """start() is a no-op when no detection callback was provided."""
    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(local_name="wohand")

    assert _get_manager() is not None
    scanner = HaBleakScannerWrapper()

    # start() reaches the detection-callback setup path but no callback was
    # registered, so it short-circuits without raising and nothing is delivered.
    await scanner.start()
    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    await scanner.stop()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_wrapped_instance_with_service_uuids_with_coro_callback(
    register_hci0_scanner: None,
) -> None:
    """
    Test wrapped instance with a service_uuids list as normal BleakScanner.

    Verify that coro callbacks are supported.
    """
    detected, _device_detected = _make_async_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    switchbot_adv_2 = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x84"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    empty_device = generate_ble_device("11:22:33:44:55:66", "empty")
    empty_adv = generate_advertisement_data(local_name="empty")

    assert _get_manager() is not None
    _scanner = HaBleakScannerWrapper(
        detection_callback=_device_detected,
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
    )
    await _scanner.start()

    inject_advertisement(switchbot_device, switchbot_adv)
    inject_advertisement(switchbot_device, switchbot_adv_2)

    await asyncio.sleep(0)

    assert len(detected) == 2

    # The UUIDs list we created in the wrapped scanner with should be respected
    # and we should not get another callback
    inject_advertisement(empty_device, empty_adv)
    assert len(detected) == 2


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_wrapped_instance_with_broken_callbacks(
    register_hci0_scanner: None,
) -> None:
    """Test broken callbacks do not cause the scanner to fail."""
    detected: list[tuple[BLEDevice, AdvertisementData]] = []

    def _device_detected(
        device: BLEDevice, advertisement_data: AdvertisementData
    ) -> None:
        """Handle a detected device."""
        if detected:
            raise ValueError
        detected.append((device, advertisement_data))

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )

    assert _get_manager() is not None
    _scanner = HaBleakScannerWrapper(
        detection_callback=_device_detected,
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
    )
    await _scanner.start()

    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    inject_advertisement(switchbot_device, switchbot_adv)
    await asyncio.sleep(0)
    assert len(detected) == 1


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_wrapped_instance_changes_uuids(
    register_hci0_scanner: None,
) -> None:
    """Test consumers can use the wrapped instance can change the uuids later."""
    detected, _device_detected = _make_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:45", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    switchbot_adv_2 = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x84"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    empty_device = generate_ble_device("11:22:33:44:55:66", "empty")
    empty_adv = generate_advertisement_data(local_name="empty")

    assert _get_manager() is not None
    _scanner = HaBleakScannerWrapper(
        detection_callback=_device_detected,
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
    )
    await _scanner.start()

    inject_advertisement(switchbot_device, switchbot_adv)
    inject_advertisement(switchbot_device, switchbot_adv_2)
    await asyncio.sleep(0)

    assert len(detected) == 2

    # The UUIDs list we created in the wrapped scanner with should be respected
    # and we should not get another callback
    inject_advertisement(empty_device, empty_adv)
    assert len(detected) == 2


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_wrapped_instance_changes_filters(
    register_hci0_scanner: None,
) -> None:
    """Test consumers can use the wrapped instance can change the filter later."""
    detected, _device_detected = _make_detection_recorder()

    switchbot_device = generate_ble_device("44:44:33:11:23:42", "wohand")
    switchbot_adv = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x85"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    switchbot_adv_2 = generate_advertisement_data(
        local_name="wohand",
        service_uuids=["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
        manufacturer_data={89: b"\xd8.\xad\xcd\r\x84"},
        service_data={"00000d00-0000-1000-8000-00805f9b34fb": b"H\x10c"},
    )
    empty_device = generate_ble_device("11:22:33:44:55:62", "empty")
    empty_adv = generate_advertisement_data(local_name="empty")

    assert _get_manager() is not None
    _scanner = HaBleakScannerWrapper(
        detection_callback=_device_detected,
        filters={"UUIDs": ["cba20d00-224d-11e6-9fb8-0002a5d5c51b"]},
    )
    await _scanner.start()

    inject_advertisement(switchbot_device, switchbot_adv)
    inject_advertisement(switchbot_device, switchbot_adv_2)

    await asyncio.sleep(0)

    assert len(detected) == 2

    # The UUIDs list we created in the wrapped scanner with should be respected
    # and we should not get another callback
    inject_advertisement(empty_device, empty_adv)
    assert len(detected) == 2


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_wrapped_instance_unsupported_filter(
    register_hci0_scanner: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test we want when their filter is ineffective."""
    assert _get_manager() is not None
    scanner = HaBleakScannerWrapper()
    scanner.set_scanning_filter(
        filters={
            "unsupported": ["cba20d00-224d-11e6-9fb8-0002a5d5c51b"],
            "DuplicateData": True,
        }
    )
    assert "Only UUIDs filters are supported" in caplog.text


@pytest.mark.asyncio
async def test_client_with_services_parameter(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Test that services parameter is passed correctly to the backend."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]

    test_services = [
        "00001800-0000-1000-8000-00805f9b34fb",
        "00001801-0000-1000-8000-00805f9b34fb",
    ]

    # Track what services were passed to the backend
    services_passed_to_backend = None

    class FakeBleakClientTracksServices(BaseFakeBleakClient):
        """Fake bleak client that tracks services parameter."""

        def __init__(
            self, address_or_ble_device: BLEDevice | str, **kwargs: Any
        ) -> None:
            """Initialize and capture services."""
            super().__init__(address_or_ble_device, **kwargs)
            nonlocal services_passed_to_backend
            services_passed_to_backend = kwargs.get("services")

        async def connect(self, *args, **kwargs):
            """Connect."""
            return True

        @property
        def is_connected(self):
            return True

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientTracksServices,
    ):
        client = bleak.BleakClient(ble_device, services=test_services)
        await client.connect()

        # Verify services were normalized and passed as a set
        assert services_passed_to_backend is not None
        assert isinstance(services_passed_to_backend, set)
        assert services_passed_to_backend == {
            "00001800-0000-1000-8000-00805f9b34fb",
            "00001801-0000-1000-8000-00805f9b34fb",
        }

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_client_with_pair_parameter(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Test that pair parameter is set correctly on the wrapper."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]

    # Test default pair=False
    client = bleak.BleakClient(ble_device)
    assert client._pair_before_connect is False

    # Test pair=True
    client = bleak.BleakClient(ble_device, pair=True)
    assert client._pair_before_connect is True

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_client_services_normalization(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Test that service UUIDs are normalized correctly."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]

    # Test with short UUIDs that need normalization
    test_services = ["1800", "1801", "CBA20D00-224D-11E6-9FB8-0002A5D5C51B"]

    services_passed_to_backend = None

    class FakeBleakClientTracksServices(BaseFakeBleakClient):
        """Fake bleak client that tracks services parameter."""

        def __init__(
            self, address_or_ble_device: BLEDevice | str, **kwargs: Any
        ) -> None:
            """Initialize and capture services."""
            super().__init__(address_or_ble_device, **kwargs)
            nonlocal services_passed_to_backend
            services_passed_to_backend = kwargs.get("services")

        async def connect(self, *args, **kwargs):
            """Connect."""
            return True

        @property
        def is_connected(self):
            return True

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientTracksServices,
    ):
        client = bleak.BleakClient(ble_device, services=test_services)
        await client.connect()

        # Verify services were normalized
        assert services_passed_to_backend is not None
        assert isinstance(services_passed_to_backend, set)
        assert services_passed_to_backend == {
            "00001800-0000-1000-8000-00805f9b34fb",
            "00001801-0000-1000-8000-00805f9b34fb",
            "cba20d00-224d-11e6-9fb8-0002a5d5c51b",  # Should be lowercased
        }

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_client_with_none_services(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Test that None services parameter is handled correctly."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]

    services_passed_to_backend = "not_set"

    class FakeBleakClientTracksServices(BaseFakeBleakClient):
        """Fake bleak client that tracks services parameter."""

        def __init__(
            self, address_or_ble_device: BLEDevice | str, **kwargs: Any
        ) -> None:
            """Initialize and capture services."""
            super().__init__(address_or_ble_device, **kwargs)
            nonlocal services_passed_to_backend
            services_passed_to_backend = kwargs.get("services", "not_set")

        async def connect(self, *args, **kwargs):
            """Connect."""
            return True

        @property
        def is_connected(self):
            return True

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientTracksServices,
    ):
        # Test with no services parameter (default None)
        client = bleak.BleakClient(ble_device)
        await client.connect()
        assert services_passed_to_backend is None

    # Reset the captured value
    services_passed_to_backend = "not_set"  # type: ignore[unreachable]

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientTracksServices,
    ):
        # Test with explicit None
        client = bleak.BleakClient(ble_device, services=None)
        await client.connect()
        assert services_passed_to_backend is None

    cancel_hci0()
    cancel_hci1()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_passive_only_scanner_error_message() -> None:
    """Test error message when all scanners are passive-only (like Shelly)."""
    manager = _get_manager()
    # Register a passive-only scanner (connectable=False)
    scanner = FakeScanner(
        "passive_scanner_1", "shelly_plus1pm_e86bea01020c", None, False
    )
    cancel = manager.async_register_scanner(scanner)

    # Inject an advertisement from this passive scanner
    device = generate_ble_device(
        "00:00:00:00:00:01", "Test Device", {"source": "passive_scanner_1"}
    )
    adv_data = generate_advertisement_data(
        local_name="Test Device",
        service_uuids=[],
        rssi=-50,
    )
    scanner.inject_advertisement(device, adv_data)
    await asyncio.sleep(0)  # Let the advertisement be processed

    # Try to connect - should fail with our custom error message
    client = bleak.BleakClient("00:00:00:00:00:01")
    with pytest.raises(
        BleakError,
        match=r"00:00:00:00:00:01: No connectable Bluetooth adapters\. "
        r"Shelly devices are passive-only and cannot connect\. "
        r"Need local Bluetooth adapter or ESPHome proxy\. "
        r"Available: shelly_plus1pm_e86bea01020c \(passive_scanner_1\)",
    ):
        await client.connect()

    cancel()


@pytest.mark.usefixtures("enable_bluetooth")
@pytest.mark.asyncio
async def test_passive_scanner_with_active_scanner() -> None:
    """Test normal error when there's a mix of passive and active scanners."""
    manager = _get_manager()
    # Register a passive-only scanner
    passive_scanner = FakeScanner("passive_scanner", "shelly_device", None, False)
    cancel_passive = manager.async_register_scanner(passive_scanner)

    # Register an active scanner with no available slots
    active_scanner = FakeScanner("active_scanner", "esphome_device", None, True)
    cancel_active = manager.async_register_scanner(active_scanner)

    # Inject advertisements from both scanners
    device1 = generate_ble_device(
        "00:00:00:00:00:02", "Test Device", {"source": "passive_scanner"}
    )
    device2 = generate_ble_device(
        "00:00:00:00:00:02", "Test Device", {"source": "active_scanner"}
    )
    adv_data = generate_advertisement_data(
        local_name="Test Device",
        service_uuids=[],
        rssi=-50,
    )
    passive_scanner.inject_advertisement(device1, adv_data)
    active_scanner.inject_advertisement(device2, adv_data)
    await asyncio.sleep(0)  # Let the advertisements be processed

    # Mock the slot allocation to fail (simulating no available slots)
    with patch.object(manager.slot_manager, "allocate_slot", return_value=False):
        # Should get the normal "no available slot" error, not the passive-only error
        client = bleak.BleakClient("00:00:00:00:00:02")
        with pytest.raises(
            BleakError,
            match=(
                "No backend with an available connection slot that can reach "
                "address 00:00:00:00:00:02 was found"
            ),
        ):
            await client.connect()

    cancel_passive()
    cancel_active()


@pytest.mark.asyncio
async def test_connection_params_loading_with_bluez_mgmt(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that connection parameters are loaded when mgmt API is available."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    # Mock the bluez mgmt controller
    mock_mgmt_ctl = Mock()
    mock_mgmt_ctl.load_conn_params.return_value = True

    class FakeBleakClientTracksConnect(BaseFakeBleakClient):
        """Fake bleak client that tracks connect."""

        connected = False

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            # Simulate service discovery
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    # Test with debug logging enabled
    with (
        caplog.at_level(logging.DEBUG),
        patch.object(manager, "get_bluez_mgmt_ctl", return_value=mock_mgmt_ctl),
        patch(
            "habluetooth.wrappers.get_platform_client_backend_type",
            return_value=FakeBleakClientTracksConnect,
        ),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        await client.connect()

        # Verify load_conn_params was called twice (fast before connect, medium after)
        assert mock_mgmt_ctl.load_conn_params.call_count == 2

        # First call should be for FAST params
        first_call = mock_mgmt_ctl.load_conn_params.call_args_list[0]
        assert first_call[0][0] == 0  # adapter_idx
        assert first_call[0][1] == "00:00:00:00:00:01"  # address
        assert first_call[0][2] == 1  # BDADDR_LE_PUBLIC (default)
        assert first_call[0][3].value == "fast"  # ConnectParams.FAST

        # Second call should be for MEDIUM params
        second_call = mock_mgmt_ctl.load_conn_params.call_args_list[1]
        assert second_call[0][0] == 0  # adapter_idx
        assert second_call[0][1] == "00:00:00:00:00:01"  # address
        assert second_call[0][2] == 1  # BDADDR_LE_PUBLIC
        assert second_call[0][3].value == "medium"  # ConnectParams.MEDIUM

        # Verify debug logging
        assert "Loaded ConnectParams.FAST connection parameters" in caplog.text
        assert "Loaded ConnectParams.MEDIUM connection parameters" in caplog.text

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_connection_params_not_loaded_without_mgmt(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that connection parameters are not loaded when mgmt API is unavailable."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    class FakeBleakClientTracksConnect(BaseFakeBleakClient):
        """Fake bleak client that tracks connect."""

        connected = False

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    with (
        caplog.at_level(logging.DEBUG),
        patch.object(manager, "get_bluez_mgmt_ctl", return_value=None),
        patch(
            "habluetooth.wrappers.get_platform_client_backend_type",
            return_value=FakeBleakClientTracksConnect,
        ),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        await client.connect()

        # Verify no connection parameters were loaded
        assert "connection parameters" not in caplog.text

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_get_device_address_type_random(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Test _get_device_address_type returns BDADDR_LE_RANDOM for random address."""
    _hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    # Create a device with random address type
    device = generate_ble_device(
        "00:00:00:00:00:02",
        "Test Device",
        {
            "path": "/org/bluez/hci0/dev_00_00_00_00_00_02",
            "props": {"AddressType": "random"},
        },
    )

    assert _get_device_address_type(device) == BDADDR_LE_RANDOM

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_get_device_address_type_public(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Test _get_device_address_type returns BDADDR_LE_PUBLIC for public address."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    # Create a device with public address type (default)
    device = hci0_device_advs["00:00:00:00:00:01"][0]

    assert _get_device_address_type(device) == BDADDR_LE_PUBLIC

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_connection_params_loading_fails_silently(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that connection still succeeds even if loading params fails."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    # Mock the bluez mgmt controller to fail loading params
    mock_mgmt_ctl = Mock()
    mock_mgmt_ctl.load_conn_params.return_value = False

    class FakeBleakClientTracksConnect(BaseFakeBleakClient):
        """Fake bleak client that tracks connect."""

        connected = False

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    with (
        caplog.at_level(logging.DEBUG),
        patch.object(manager, "get_bluez_mgmt_ctl", return_value=mock_mgmt_ctl),
        patch(
            "habluetooth.wrappers.get_platform_client_backend_type",
            return_value=FakeBleakClientTracksConnect,
        ),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        # Connection should succeed even though param loading failed
        await client.connect()

        # Verify load_conn_params was called
        assert mock_mgmt_ctl.load_conn_params.call_count == 2

        # But no success message should be logged
        assert "Loaded" not in caplog.text

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_connection_params_no_adapter_idx(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that connection params are not loaded if scanner has no adapter_idx."""
    manager = _get_manager()

    # Mock the bluez mgmt controller
    mock_mgmt_ctl = Mock()
    mock_mgmt_ctl.load_conn_params.return_value = True

    class FakeBleakClientTracksConnect(BaseFakeBleakClient):
        """Fake bleak client that tracks connect."""

        connected = False

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    # Create a fake connector for the remote scanner
    fake_connector = HaBluetoothConnector(
        client=FakeBleakClientTracksConnect, source="any", can_connect=lambda: True
    )

    # Create a scanner without adapter_idx (e.g., remote scanner)
    remote_scanner = FakeScanner(
        "remote_scanner", "ESPHome Device", fake_connector, True
    )
    cancel_remote = manager.async_register_scanner(remote_scanner)

    # Inject advertisement
    device = generate_ble_device(
        "00:00:00:00:00:03", "Test Device", {"source": "remote_scanner"}
    )
    adv_data = generate_advertisement_data(
        local_name="Test Device",
        service_uuids=[],
        rssi=-50,
    )
    remote_scanner.inject_advertisement(device, adv_data)
    await asyncio.sleep(0)

    # Remote scanner should already have adapter_idx returning None
    with (
        caplog.at_level(logging.DEBUG),
        patch.object(manager, "get_bluez_mgmt_ctl", return_value=mock_mgmt_ctl),
    ):
        client = bleak.BleakClient("00:00:00:00:00:03")
        await client.connect()

        # Verify load_conn_params was NOT called since adapter_idx is None
        assert mock_mgmt_ctl.load_conn_params.call_count == 0

    cancel_remote()


@pytest.mark.asyncio
async def test_connection_path_selection_tolerates_none_rssi() -> None:
    """A device advertising with rssi=None must not crash connect()."""
    manager = _get_manager()

    class FakeBleakClientNoConnect(BaseFakeBleakClient):
        """Fake bleak client that refuses to connect."""

        async def connect(self, *args, **kwargs):
            """Don't actually connect."""
            msg = "Test - connection not needed"
            raise BleakError(msg)

    connector1 = HaBluetoothConnector(
        client=FakeBleakClientNoConnect, source="scanner1", can_connect=lambda: True
    )
    connector2 = HaBluetoothConnector(
        client=FakeBleakClientNoConnect, source="scanner2", can_connect=lambda: True
    )

    class NoneRssiScanner(FakeScanner):
        """Scanner whose discovery view reports no signal strength."""

        def get_discovered_device_advertisement_data(
            self, address: str
        ) -> tuple[BLEDevice, AdvertisementData] | None:
            """Return the discovered device with an rssi-less advertisement."""
            if (
                device_adv := super().get_discovered_device_advertisement_data(address)
            ) is None:
                return None
            device, adv = device_adv
            return device, adv._replace(rssi=None)

    scanner1 = NoneRssiScanner("scanner1", "Scanner 1", connector1, True)
    scanner2 = FakeScanner("scanner2", "Scanner 2", connector2, True)

    cancel1 = manager.async_register_scanner(scanner1)
    cancel2 = manager.async_register_scanner(scanner2)

    # scanner1 reports no signal strength (rssi=None); scanner2 has a real rssi.
    device1 = generate_ble_device(
        "00:00:00:00:00:01", "Test Device", {"source": "scanner1"}
    )
    scanner1.inject_advertisement(
        device1, generate_advertisement_data(local_name="Test Device", rssi=-70)
    )
    device2 = generate_ble_device(
        "00:00:00:00:00:01", "Test Device", {"source": "scanner2"}
    )
    scanner2.inject_advertisement(
        device2, generate_advertisement_data(local_name="Test Device", rssi=-65)
    )

    await asyncio.sleep(0)

    # Before the fix this raised TypeError when sorting None against an int.
    client = bleak.BleakClient("00:00:00:00:00:01")
    with suppress(BleakError):
        await client.connect()

    cancel1()
    cancel2()


@pytest.mark.asyncio
async def test_connection_path_scoring_with_slots_and_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test connection path scoring and logging reflects slot availability."""
    manager = _get_manager()

    class FakeBleakClientNoConnect(BaseFakeBleakClient):
        """Fake bleak client that doesn't connect."""

        async def connect(self, *args, **kwargs):
            """Don't actually connect."""
            msg = "Test - connection not needed"
            raise BleakError(msg)

    # Create fake connectors
    fake_connector_1 = HaBluetoothConnector(
        client=FakeBleakClientNoConnect, source="scanner1", can_connect=lambda: True
    )
    fake_connector_2 = HaBluetoothConnector(
        client=FakeBleakClientNoConnect, source="scanner2", can_connect=lambda: True
    )
    fake_connector_3 = HaBluetoothConnector(
        client=FakeBleakClientNoConnect, source="scanner3", can_connect=lambda: True
    )

    # Create scanners with different sources
    scanner1 = FakeScanner("scanner1", "Scanner 1", fake_connector_1, True)
    scanner2 = FakeScanner("scanner2", "Scanner 2", fake_connector_2, True)
    scanner3 = FakeScanner("scanner3", "Scanner 3", fake_connector_3, True)

    # Mock get_allocations for each scanner using patch.object
    with (
        patch.object(
            scanner1,
            "get_allocations",
            return_value=Allocations(
                adapter="scanner1",
                slots=3,
                free=1,  # Only 1 slot free - should get penalty
                allocated=["AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02"],
            ),
        ),
        patch.object(
            scanner2,
            "get_allocations",
            return_value=Allocations(
                adapter="scanner2",
                slots=3,
                free=2,  # 2 slots free - no penalty
                allocated=["AA:BB:CC:DD:EE:03"],
            ),
        ),
        patch.object(
            scanner3,
            "get_allocations",
            return_value=Allocations(
                adapter="scanner3",
                slots=3,
                free=3,  # All slots free - no penalty
                allocated=[],
            ),
        ),
    ):
        cancel1 = manager.async_register_scanner(scanner1)
        cancel2 = manager.async_register_scanner(scanner2)
        cancel3 = manager.async_register_scanner(scanner3)

        # Inject advertisements with different RSSI values
        device1 = generate_ble_device(
            "00:00:00:00:00:01", "Test Device", {"source": "scanner1"}
        )
        adv_data1 = generate_advertisement_data(local_name="Test Device", rssi=-60)
        scanner1.inject_advertisement(device1, adv_data1)

        device2 = generate_ble_device(
            "00:00:00:00:00:01", "Test Device", {"source": "scanner2"}
        )
        adv_data2 = generate_advertisement_data(local_name="Test Device", rssi=-65)
        scanner2.inject_advertisement(device2, adv_data2)

        device3 = generate_ble_device(
            "00:00:00:00:00:01", "Test Device", {"source": "scanner3"}
        )
        adv_data3 = generate_advertisement_data(local_name="Test Device", rssi=-70)
        scanner3.inject_advertisement(device3, adv_data3)

        await asyncio.sleep(0)

        # Try to connect with logging enabled
        with caplog.at_level(logging.INFO):
            client = bleak.BleakClient("00:00:00:00:00:01")
            with suppress(BleakError):
                await client.connect()

        # Check that the log contains the connection paths with correct scoring
        log_text = caplog.text
        assert "Found 3 connection path(s)" in log_text

        # Extract the log line with connection paths
        for line in caplog.text.splitlines():
            if "Found 3 connection path(s)" in line:
                # rssi_diff = best_rssi - second_best_rssi = -60 - (-65) = 5
                # Scanner 1 has best RSSI (-60) but only 1 slot free, so with penalty:
                # score = -60 - (5 * 0.76) = -63.8
                assert "Scanner 1" in line
                assert "(slots=1/3 free)" in line
                assert "(score=-63.8)" in line

                # Scanner 2 has RSSI -65 with 2 slots free, no penalty, so
                # the score is just -65.
                assert "Scanner 2" in line
                assert "(slots=2/3 free)" in line
                # Check for both -65 and -65.0
                assert ("(score=-65)" in line) or ("(score=-65.0)" in line)

                # Scanner 3 has RSSI -70 with all slots free, no penalty, so
                # the score is just -70.
                assert "Scanner 3" in line
                assert "(slots=3/3 free)" in line
                # Check for both -70 and -70.0
                assert ("(score=-70)" in line) or ("(score=-70.0)" in line)

                # Verify order: Scanner 1 should be first (best score -63.8),
                # then Scanner 2 (-65), then Scanner 3 (-70)
                scanner1_pos = line.find("Scanner 1")
                scanner2_pos = line.find("Scanner 2")
                scanner3_pos = line.find("Scanner 3")

                assert scanner1_pos < scanner2_pos < scanner3_pos, (
                    f"Expected Scanner 1 before Scanner 2 before Scanner 3, "
                    f"but got positions {scanner1_pos}, {scanner2_pos}, {scanner3_pos}"
                )
                break
        else:
            pytest.fail("Could not find connection path log line")

        cancel1()
        cancel2()
        cancel3()


@pytest.mark.asyncio
async def test_connection_path_scoring_no_slots_available(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that scanners with no free slots are excluded."""
    manager = _get_manager()

    class FakeBleakClientNoConnect(BaseFakeBleakClient):
        """Fake bleak client that doesn't connect."""

        async def connect(self, *args, **kwargs):
            """Don't actually connect."""
            msg = "Test - connection not needed"
            raise BleakError(msg)

    # Create fake connectors
    fake_connector_1 = HaBluetoothConnector(
        client=FakeBleakClientNoConnect, source="scanner1", can_connect=lambda: True
    )
    fake_connector_2 = HaBluetoothConnector(
        client=FakeBleakClientNoConnect, source="scanner2", can_connect=lambda: True
    )

    # Create scanners
    scanner1 = FakeScanner("scanner1", "Scanner 1", fake_connector_1, True)
    scanner2 = FakeScanner("scanner2", "Scanner 2", fake_connector_2, True)

    # Mock get_allocations - scanner1 has no free slots
    with (
        patch.object(
            scanner1,
            "get_allocations",
            return_value=Allocations(
                adapter="scanner1",
                slots=3,
                free=0,  # No slots available - should be excluded
                allocated=[
                    "AA:BB:CC:DD:EE:01",
                    "AA:BB:CC:DD:EE:02",
                    "AA:BB:CC:DD:EE:03",
                ],
            ),
        ),
        patch.object(
            scanner2,
            "get_allocations",
            return_value=Allocations(
                adapter="scanner2",
                slots=3,
                free=3,
                allocated=[],  # All slots free
            ),
        ),
    ):
        cancel1 = manager.async_register_scanner(scanner1)
        cancel2 = manager.async_register_scanner(scanner2)

        # Inject advertisements
        device1 = generate_ble_device(
            "00:00:00:00:00:02", "Test Device", {"source": "scanner1"}
        )
        adv_data1 = generate_advertisement_data(
            local_name="Test Device", rssi=-50
        )  # Better RSSI
        scanner1.inject_advertisement(device1, adv_data1)

        device2 = generate_ble_device(
            "00:00:00:00:00:02", "Test Device", {"source": "scanner2"}
        )
        adv_data2 = generate_advertisement_data(
            local_name="Test Device", rssi=-70
        )  # Worse RSSI
        scanner2.inject_advertisement(device2, adv_data2)

        await asyncio.sleep(0)

        # Try to connect with logging enabled
        with caplog.at_level(logging.INFO):
            client = bleak.BleakClient("00:00:00:00:00:02")
            with suppress(BleakError):
                await client.connect()

        # Check that only scanner2 is in the connection paths
        log_text = caplog.text
        assert (
            "Found 1 connection path(s)" in log_text
            or "Found 2 connection path(s)" in log_text
        )

        # If both are shown, scanner1 should have bad score (NO_RSSI_VALUE = -127)
        for line in caplog.text.splitlines():
            if "connection path(s)" in line:
                if "Scanner 1" in line:
                    # Scanner 1 should show 0 free slots and bad score
                    assert "(slots=0/3 free)" in line
                    assert "(score=-127)" in line  # NO_RSSI_VALUE

                # Scanner 2 should be present with normal score
                assert "Scanner 2" in line
                assert "(slots=3/3 free)" in line
                # Check for both -70 and -70.0
                assert ("(score=-70)" in line) or ("(score=-70.0)" in line)
                break

        cancel1()
        cancel2()


@pytest.mark.asyncio
async def test_thundering_herd_connection_slots() -> None:  # noqa: C901
    """
    Test thundering herd scenario with limited connection slots.

    Simulates 7 devices trying to connect simultaneously to 3 proxies:
    - Proxy 1 & 2: Good signal (-60 RSSI), 3 slots each
    - Proxy 3: Bad signal (-95 RSSI), 3 slots each

    Expected behavior:
    - First 6 devices should connect to proxy1 and proxy2 (3 each)
    - 7th device should connect to proxy3 (bad signal) when others are full
    """
    manager = _get_manager()

    # Track which backend each device connected to
    connection_tracker = {}

    class FakeBleakClientThunderingHerd(BaseFakeBleakClient):
        """Fake bleak client for thundering herd test."""

        def __init__(self, address_or_ble_device, *args, **kwargs):
            """Initialize with tracking."""
            super().__init__(address_or_ble_device, *args, **kwargs)
            self._connected = False
            # Track the device and source
            if isinstance(address_or_ble_device, BLEDevice):
                self._address = address_or_ble_device.address
                self._source = address_or_ble_device.details.get("source")
            else:
                self._address = str(address_or_ble_device)
                self._source = None

        async def connect(self, *args, **kwargs):
            """Simulate connection and record which backend was used."""
            # Small delay to simulate connection time
            await asyncio.sleep(0.01)
            self._connected = True
            # Record which backend this device connected to
            if self._address and self._source:
                connection_tracker[self._address] = self._source
            return True

        @property
        def is_connected(self) -> bool:
            """Return connection state."""
            return self._connected

    # Create fake connectors for 3 proxies
    fake_connector_1 = HaBluetoothConnector(
        client=FakeBleakClientThunderingHerd,
        source="proxy1",
        can_connect=lambda: True,
    )
    fake_connector_2 = HaBluetoothConnector(
        client=FakeBleakClientThunderingHerd,
        source="proxy2",
        can_connect=lambda: True,
    )
    fake_connector_3 = HaBluetoothConnector(
        client=FakeBleakClientThunderingHerd,
        source="proxy3",
        can_connect=lambda: True,
    )

    # Create 3 scanners (proxies) with 3 connection slots each
    proxy1 = FakeScanner("proxy1", "Proxy 1 (Good)", fake_connector_1, True)
    proxy2 = FakeScanner("proxy2", "Proxy 2 (Good)", fake_connector_2, True)
    proxy3 = FakeScanner("proxy3", "Proxy 3 (Bad)", fake_connector_3, True)

    # Track actual slot allocations dynamically
    proxy_allocations: dict[str, set[str]] = {
        "proxy1": set(),
        "proxy2": set(),
        "proxy3": set(),
    }

    def get_proxy_allocations(proxy_name: str) -> Allocations:
        """Get allocations for a specific proxy."""
        allocated = proxy_allocations[proxy_name]
        return Allocations(
            adapter=proxy_name,
            slots=3,
            free=3 - len(allocated),
            allocated=list(allocated),
        )

    # Mock methods to track allocations
    def make_add_connecting(proxy_name: str) -> Callable[[str], None]:
        def _add_connecting(addr: str) -> None:
            proxy_allocations[proxy_name].add(addr)

        return _add_connecting

    def make_finished_connecting(proxy_name: str) -> Callable[[str, bool], None]:
        def _finished_connecting(addr: str, success: bool) -> None:
            if not success:
                proxy_allocations[proxy_name].discard(addr)

        return _finished_connecting

    # Mock get_allocations and connection tracking
    with (
        patch.object(
            proxy1, "get_allocations", lambda: get_proxy_allocations("proxy1")
        ),
        patch.object(
            proxy2, "get_allocations", lambda: get_proxy_allocations("proxy2")
        ),
        patch.object(
            proxy3, "get_allocations", lambda: get_proxy_allocations("proxy3")
        ),
        patch.object(proxy1, "_add_connecting", make_add_connecting("proxy1")),
        patch.object(proxy2, "_add_connecting", make_add_connecting("proxy2")),
        patch.object(proxy3, "_add_connecting", make_add_connecting("proxy3")),
        patch.object(
            proxy1, "_finished_connecting", make_finished_connecting("proxy1")
        ),
        patch.object(
            proxy2, "_finished_connecting", make_finished_connecting("proxy2")
        ),
        patch.object(
            proxy3, "_finished_connecting", make_finished_connecting("proxy3")
        ),
    ):
        cancel1 = manager.async_register_scanner(proxy1)
        cancel2 = manager.async_register_scanner(proxy2)
        cancel3 = manager.async_register_scanner(proxy3)

        # Create 7 devices to connect
        device_addresses = [f"AA:BB:CC:DD:EE:0{i}" for i in range(1, 8)]

        # Inject advertisements for all devices on all proxies
        for i, address in enumerate(device_addresses, 1):
            # Good signal on proxy1
            device1 = generate_ble_device(address, f"Device {i}", {"source": "proxy1"})
            adv_data1 = generate_advertisement_data(local_name=f"Device {i}", rssi=-60)
            proxy1.inject_advertisement(device1, adv_data1)

            # Good signal on proxy2 (exactly same as proxy1)
            device2 = generate_ble_device(address, f"Device {i}", {"source": "proxy2"})
            adv_data2 = generate_advertisement_data(local_name=f"Device {i}", rssi=-60)
            proxy2.inject_advertisement(device2, adv_data2)

            # Bad signal on proxy3
            device3 = generate_ble_device(address, f"Device {i}", {"source": "proxy3"})
            adv_data3 = generate_advertisement_data(local_name=f"Device {i}", rssi=-95)
            proxy3.inject_advertisement(device3, adv_data3)

        await asyncio.sleep(0)

        # Clear the connection tracker before starting
        connection_tracker.clear()

        async def connect_device(address: str) -> tuple[str, str | None]:
            """Try to connect to a device."""
            client = bleak.BleakClient(address)
            try:
                await client.connect()
                # The connection tracker should have recorded which backend was used
                return address, connection_tracker.get(address, "unknown")
            except BleakError:
                # Connection failed (no available backend)
                return address, None

        # Simulate thundering herd - all devices try to connect at once
        tasks = [connect_device(addr) for addr in device_addresses]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        connection_results = {}
        for result in results:
            if isinstance(result, tuple):
                address, proxy = result
                connection_results[address] = proxy

        # Count connections per proxy
        proxy1_connections = [
            addr for addr, p in connection_results.items() if p == "proxy1"
        ]
        proxy2_connections = [
            addr for addr, p in connection_results.items() if p == "proxy2"
        ]
        proxy3_connections = [
            addr for addr, p in connection_results.items() if p == "proxy3"
        ]
        failed_connections = [
            addr for addr, p in connection_results.items() if p is None
        ]

        # Verify constraints
        # 1. No proxy should exceed its slot limit
        assert len(proxy1_connections) <= 3, (
            f"Proxy1 exceeded slot limit: {len(proxy1_connections)} > 3"
        )
        assert len(proxy2_connections) <= 3, (
            f"Proxy2 exceeded slot limit: {len(proxy2_connections)} > 3"
        )
        assert len(proxy3_connections) <= 3, (
            f"Proxy3 exceeded slot limit: {len(proxy3_connections)} > 3"
        )

        # 2. Good signal proxies should be preferred and fill up first
        good_proxy_total = len(proxy1_connections) + len(proxy2_connections)
        assert good_proxy_total == 6, (
            f"Expected exactly 6 connections on good proxies, got {good_proxy_total}"
        )

        # 3. All 7 devices should connect (6 to good proxies, 1 to bad proxy)
        total_connected = (
            len(proxy1_connections) + len(proxy2_connections) + len(proxy3_connections)
        )
        assert total_connected == 7, (
            f"Expected all 7 devices to connect, but only {total_connected} did"
        )

        # 4. The 7th device should go to proxy3 since good ones are full
        assert len(proxy3_connections) == 1, (
            f"Expected exactly 1 connection on proxy3, got {len(proxy3_connections)}"
        )

        # 5. Verify good distribution across proxy1 and proxy2
        # Both should have roughly equal load (3 connections each)
        assert len(proxy1_connections) == 3, (
            f"Expected proxy1 to have 3 connections, got {len(proxy1_connections)}"
        )
        assert len(proxy2_connections) == 3, (
            f"Expected proxy2 to have 3 connections, got {len(proxy2_connections)}"
        )

        # 6. No connections should fail
        assert len(failed_connections) == 0, (
            f"Expected no failed connections, but {len(failed_connections)} failed"
        )

        # Clean up
        cancel1()
        cancel2()
        cancel3()


@pytest.mark.asyncio
async def test_backend_name_from_tuple(
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Test that backend name is extracted from tuple (bleak 2.0.0+)."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, _ = _generate_scanners_with_fake_devices()

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=(FakeBleakClient, "TestBackend"),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)

        # Access the wrapped backend through the client
        # The backend name should be extracted from the tuple
        wrapped_backend = client._async_get_best_available_backend_and_device(manager)
        assert wrapped_backend.backend_name == "TestBackend"
        assert wrapped_backend.client == FakeBleakClient

    cancel_hci0()


@pytest.mark.asyncio
async def test_backend_name_from_class(
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
) -> None:
    """Test that backend name is derived from class name (pre-bleak 2.0.0)."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, _ = _generate_scanners_with_fake_devices()

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClient,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)

        # Access the wrapped backend through the client
        # The backend name should be derived from the class name
        wrapped_backend = client._async_get_best_available_backend_and_device(manager)
        assert wrapped_backend.backend_name == "type"
        assert wrapped_backend.client == FakeBleakClient

    cancel_hci0()


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="dbus_fast (BlueZ backend) does not import on Windows",
)
@pytest.mark.asyncio
async def test_connect_uses_real_bluez_backend_signature(
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """
    Ensure backend kwargs satisfy the real bleak BlueZ signature.

    Regression: kwargs passed to the backend client must satisfy the
    real bleak backend signature, not just FakeBleakClient's ``**kwargs``.

    bleak 3.0 made ``bluez`` a required keyword-only arg on
    ``BleakClientBlueZDBus.__init__``; because HaBleakClientWrapper bypasses
    ``BleakClient.__init__`` and constructs the backend directly, the default
    supplied by the high-level constructor never reaches the backend. The
    rest of the suite mocks the platform backend with FakeBleakClient (which
    accepts ``**kwargs``) so signature drift slips through. This test wires
    in the real BlueZ backend class so a future required kwarg fails here.
    """
    from bleak.backends.bluezdbus.client import (  # noqa: PLC0415
        BleakClientBlueZDBus,
    )

    hci0_device_advs, cancel_hci0, _ = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]

    with (
        patch(
            "habluetooth.wrappers.get_platform_client_backend_type",
            return_value=BleakClientBlueZDBus,
        ),
        patch.object(BleakClientBlueZDBus, "connect", AsyncMock(return_value=True)),
        patch.object(BleakClientBlueZDBus, "is_connected", True),
        patch.object(BleakClientBlueZDBus, "disconnect", AsyncMock(return_value=True)),
    ):
        client = bleak.BleakClient(ble_device)
        await client.connect()
        assert isinstance(client._backend, BleakClientBlueZDBus)
        await client.disconnect()

    cancel_hci0()


@pytest.mark.asyncio
async def test_backend_name_in_logs(
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that backend name appears in debug logs."""
    caplog.set_level(logging.DEBUG)

    hci0_device_advs, cancel_hci0, _ = _generate_scanners_with_fake_devices()

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=(FakeBleakClient, "TestBackend"),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        with patch.object(FakeBleakClient, "is_connected", return_value=True):
            client = bleak.BleakClient(ble_device)
            await client.connect()

        # Check that the backend name appears in the logs
        assert any(
            "[TestBackend]" in record.message
            for record in caplog.records
            if "Connecting via" in record.message
        ), f"Backend name not found in logs: {[r.message for r in caplog.records]}"
        assert any(
            "[TestBackend]" in record.message
            for record in caplog.records
            if "Connected via" in record.message
        ), f"Backend name not found in logs: {[r.message for r in caplog.records]}"

        await client.disconnect()

    cancel_hci0()


@pytest.mark.asyncio
async def test_set_connection_params_with_backend(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that set_connection_params delegates to backend when it has the method."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    class FakeBleakClientWithConnParams(BaseFakeBleakClient):
        """Fake bleak client that supports set_connection_params."""

        connected = False
        set_connection_params = AsyncMock()

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientWithConnParams,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        await client.connect()

        await client.set_connection_params(800, 800, 0, 300)

        FakeBleakClientWithConnParams.set_connection_params.assert_called_once_with(
            800, 800, 0, 300
        )

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_set_connection_params_with_bluez_mgmt(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that set_connection_params routes to mgmt_ctl when no backend method."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    mock_mgmt_ctl = Mock()
    mock_mgmt_ctl.load_conn_params.return_value = True

    class FakeBleakClientTracksConnect(BaseFakeBleakClient):
        """Fake bleak client that tracks connect."""

        connected = False

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    with (
        patch.object(manager, "get_bluez_mgmt_ctl", return_value=mock_mgmt_ctl),
        patch(
            "habluetooth.wrappers.get_platform_client_backend_type",
            return_value=FakeBleakClientTracksConnect,
        ),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        await client.connect()

        # Reset mock to isolate set_connection_params call from connect-time calls
        mock_mgmt_ctl.reset_mock()

        await client.set_connection_params(800, 800, 0, 300)

        mock_mgmt_ctl.load_conn_params_explicit.assert_called_once_with(
            0,  # adapter_idx for hci0
            "00:00:00:00:00:01",  # address
            1,  # BDADDR_LE_PUBLIC (default)
            800,
            800,
            0,
            300,
        )

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_set_connection_params_no_mgmt_no_backend(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test set_connection_params no-ops without mgmt or backend."""
    manager = _get_manager()
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    class FakeBleakClientTracksConnect(BaseFakeBleakClient):
        """Fake bleak client that tracks connect."""

        connected = False

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    with (
        patch.object(manager, "get_bluez_mgmt_ctl", return_value=None),
        patch(
            "habluetooth.wrappers.get_platform_client_backend_type",
            return_value=FakeBleakClientTracksConnect,
        ),
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        await client.connect()

        # Should not raise any error
        await client.set_connection_params(800, 800, 0, 300)

    assert "does not support setting connection parameters" in caplog.text

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_clear_cache_with_backend(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Test clear_cache delegates to the backend when it supports clear_cache."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    class FakeBleakClientWithClearCache(BaseFakeBleakClient):
        """Fake bleak client that supports clear_cache."""

        connected = False
        clear_cache = AsyncMock(return_value=True)

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientWithClearCache,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        await client.connect()

        assert await client.clear_cache() is True
        FakeBleakClientWithClearCache.clear_cache.assert_called_once_with()

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_clear_cache_without_backend(
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Test clear_cache falls back to the library helper without a backend."""
    client = bleak.BleakClient("00:00:00:00:00:01")

    with patch(
        "habluetooth.wrappers.clear_cache",
        AsyncMock(return_value=True),
    ) as mock_clear_cache:
        assert await client.clear_cache() is True

    mock_clear_cache.assert_awaited_once_with("00:00:00:00:00:01")


@pytest.mark.asyncio
async def test_set_disconnected_callback_with_backend(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Test set_disconnected_callback forwards to the backend once connected."""
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    class FakeBleakClientTracksDisconnectCb(BaseFakeBleakClient):
        """Fake bleak client that records set_disconnected_callback."""

        connected = False
        set_disconnected_callback = Mock()

        async def connect(self, *args, **kwargs):
            """Connect."""
            self.connected = True
            await asyncio.sleep(0)

        @property
        def is_connected(self) -> bool:
            return self.connected

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=FakeBleakClientTracksDisconnectCb,
    ):
        ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
        client = bleak.BleakClient(ble_device)
        await client.connect()

        callback = Mock()
        client.set_disconnected_callback(callback)

        FakeBleakClientTracksDisconnectCb.set_disconnected_callback.assert_called_once()

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
async def test_disconnect_without_backend(
    enable_bluetooth: None,
    install_bleak_catcher: None,
) -> None:
    """Test disconnect is a no-op when no backend has been connected."""
    client = bleak.BleakClient("00:00:00:00:00:01")

    # Should return cleanly without raising even though connect() never ran.
    assert await client.disconnect() is None


@pytest.mark.usefixtures("enable_bluetooth")
def test_set_scanning_filter_applies_uuid_filter(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test set_scanning_filter stores an effective UUID filter change."""
    scanner = HaBleakScannerWrapper()
    uuid = "cba20d00-224d-11e6-9fb8-0002a5d5c51b"

    # A real UUID filter is an effective change (_map_filters returns True),
    # but the scanner is not started, so set_scanning_filter short-circuits on
    # the _started guard and only stores the mapped filter.
    scanner.set_scanning_filter(service_uuids=[uuid])

    assert scanner._mapped_filters == {FILTER_UUIDS: {uuid}}
    assert "Only UUIDs filters are supported" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_set_connection_params_no_backend_no_scanner_noop(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    set_connection_params is a silent no-op before any backend is chosen.

    Before connect() runs there is no backend, no connected scanner/device, and
    no mgmt path, so the call must return without raising and without emitting
    the unsupported-backend warning (that warning is only for a connected
    backend that lacks the capability).
    """
    client = bleak.BleakClient("00:00:00:00:00:01")

    await client.set_connection_params(800, 800, 0, 300)

    assert "does not support setting connection parameters" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_set_disconnected_callback_without_backend() -> None:
    """
    set_disconnected_callback stores the callback before a backend exists.

    Called prior to connect(), there is no backend to forward to, so the wrapper
    must accept and retain the callback without raising.
    """
    client = bleak.BleakClient("00:00:00:00:00:01")
    callback = Mock()

    # Must not raise even though connect() never ran.
    client.set_disconnected_callback(callback)

    # The callback is retained for later (pre-backend) use.
    assert client._HaBleakClientWrapper__disconnected_callback is callback


@pytest.mark.asyncio
async def test_connect_as_retry_client_skips_warning(
    two_adapters: None,
    enable_bluetooth: None,
    install_bleak_catcher: None,
    mock_platform_client: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    A retry-client connect skips the bleak-retry-connector warning.

    Passing ``_is_retry_client=True`` marks the wrapper as driven by
    bleak-retry-connector's establish_connection, so the "called without
    bleak-retry-connector" guidance warning must not fire. Pinning the logger
    above DEBUG also exercises the non-debug connect path (the debug-only
    description lookup and connect/connected log lines are skipped).
    """
    hci0_device_advs, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    ble_device = hci0_device_advs["00:00:00:00:00:01"][0]
    client = bleak.BleakClient(ble_device, _is_retry_client=True)

    wrappers_logger = logging.getLogger("habluetooth.wrappers")
    previous_level = wrappers_logger.level
    wrappers_logger.setLevel(logging.INFO)
    try:
        with patch.object(FakeBleakClient, "is_connected", return_value=True):
            await client.connect()
            assert client.is_connected
    finally:
        wrappers_logger.setLevel(previous_level)

    assert "without bleak-retry-connector" not in caplog.text

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("enable_bluetooth")
async def test_connect_no_scanners_raises_no_backend() -> None:
    """
    connect() raises the generic no-backend error when no scanners exist.

    With no scanners registered at all, the passive-only diagnostic branch is
    skipped (it only applies when scanners exist but none are connectable) and
    the wrapper falls through to the generic no-available-slot error.
    """
    client = bleak.BleakClient("00:00:00:00:00:01")

    with pytest.raises(
        BleakError,
        match=(
            "No backend with an available connection slot that can reach "
            "address 00:00:00:00:00:01 was found"
        ),
    ):
        await client.connect()


class FakeBlueZClient(BaseFakeBleakClient):
    """Fake BlueZ backend that holds a D-Bus connection until disconnect()."""

    instances: ClassVar[list[FakeBlueZClient]]
    release_error: BaseException | None = None

    def __init__(self, address_or_ble_device: BLEDevice | str, **kwargs: Any) -> None:
        """Initialize the fake BlueZ client."""
        super().__init__(address_or_ble_device, **kwargs)
        self._disconnected_callback = kwargs.get("disconnected_callback")
        self._connected = False
        self.bus_open = False
        self.bus_closed = asyncio.Event()
        # Set once a GATT call is waiting on BlueZ, so tests drop it mid-call.
        self.in_call = asyncio.Event()
        # Model python -O: bleak's bus assert is gone and None.call raises.
        self.optimized = False
        self.disconnect_calls = 0
        # Service discovery done; GATT calls pass the attribute objects.
        self.services = Mock()
        type(self).instances.append(self)

    def set_disconnected_callback(self, callback: Any, **kwargs: Any) -> None:
        """Set the disconnected callback."""
        self._disconnected_callback = callback

    async def connect(self, *args: Any, **kwargs: Any) -> None:
        """Connect, opening a private bus."""
        self.bus_open = True
        self._connected = True

    @property
    def is_connected(self) -> bool:
        return self._connected

    def drop(self) -> None:
        """Simulate the peer dropping the link; the bus stays open."""
        self._connected = False
        if self._disconnected_callback is not None:
            self._disconnected_callback()

    async def _poll(self) -> bytearray:
        """Poll like bleak's BlueZ GATT calls: retry on InProgress, assert the bus."""
        if not self._connected:
            msg = "Not connected"
            raise BleakError(msg)
        while True:
            if not self.bus_open and self.optimized:
                bus: Any = None
                bus.call()  # AttributeError on None, as bleak raises under -O
            assert self.bus_open  # bleak asserts self._bus between polls
            if not self.is_connected:
                # BlueZ answers a poll for a gone device with an error reply.
                msg = "org.bluez.Error.NotConnected"
                raise BleakError(msg)
            # InProgress: bleak sleeps and polls again. Resume only once the
            # bus is released so tests control the race without timers.
            self.in_call.set()
            await self.bus_closed.wait()

    async def read_gatt_char(self, *args: Any, **kwargs: Any) -> bytearray:
        """Read like bleak's BlueZ backend."""
        return await self._poll()

    async def write_gatt_char(self, *args: Any, **kwargs: Any) -> None:
        """Write like bleak's BlueZ backend."""
        await self._poll()

    async def read_gatt_descriptor(self, *args: Any, **kwargs: Any) -> bytearray:
        """Read a descriptor like bleak's BlueZ backend."""
        return await self._poll()

    async def write_gatt_descriptor(self, *args: Any, **kwargs: Any) -> None:
        """Write a descriptor like bleak's BlueZ backend."""
        await self._poll()

    async def _await_reply(self) -> None:
        """Await one D-Bus reply like bleak's notify calls; EOFError on close."""
        if not self._connected:
            msg = "Not connected"
            raise BleakError(msg)
        assert self.bus_open  # bleak asserts self._bus before its only await
        self.in_call.set()
        await self.bus_closed.wait()  # the reply is pending until the bus closes
        raise EOFError  # dbus-fast fails pending replies when the bus closes

    async def start_notify(self, *args: Any, **kwargs: Any) -> None:
        """Start notify like bleak's BlueZ backend."""
        await self._await_reply()

    async def stop_notify(self, *args: Any, **kwargs: Any) -> None:
        """Stop notify like bleak's BlueZ backend."""
        await self._await_reply()

    async def disconnect(self, *args: Any, **kwargs: Any) -> None:
        """Disconnect the device if still up, then release the bus."""
        self.disconnect_calls += 1
        if not self.bus_open:
            return
        if self._connected:
            self.drop()
        if self.release_error is not None:
            raise self.release_error
        self.bus_open = False
        self.bus_closed.set()


@pytest.fixture(name="mock_bluez_client")
def mock_bluez_client_fixture() -> Generator[type[FakeBlueZClient], None, None]:
    """Mock the platform client as the BlueZ D-Bus backend."""

    class _FakeBlueZClient(FakeBlueZClient):
        instances: ClassVar[list[FakeBlueZClient]] = []

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=(_FakeBlueZClient, BleakBackend.BLUEZ_DBUS),
    ):
        yield _FakeBlueZClient


async def _run_pending_release() -> None:
    """Let a scheduled bus release run to completion."""
    for _ in range(3):
        await asyncio.sleep(0)


async def _connect_bluez_wrapper(
    disconnected_callback: Callable[[bleak.BleakClient], None] | None = None,
) -> bleak.BleakClient:
    """Connect a wrapper to the fake device on a local adapter."""
    client = bleak.BleakClient(
        "00:00:00:00:00:01", disconnected_callback=disconnected_callback
    )
    await client.connect()
    return client


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_bus_released_after_peer_disconnect(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A peer-initiated drop releases the backend's D-Bus connection."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    disconnected: list[bleak.BleakClient] = []
    client = await _connect_bluez_wrapper(disconnected.append)
    (backend,) = mock_bluez_client.instances
    assert backend.is_connected

    backend.drop()
    assert disconnected == [client]
    await _run_pending_release()
    assert not backend.bus_open
    assert backend.disconnect_calls == 1

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_bus_released_without_disconnected_callback(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """The bus is released even when the consumer set no callback."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances

    backend.drop()
    await _run_pending_release()
    assert not backend.bus_open

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_user_disconnect_does_not_release_twice(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A user disconnect tears down once; its callback schedules no release."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    disconnected: list[bleak.BleakClient] = []
    client = await _connect_bluez_wrapper(disconnected.append)
    (backend,) = mock_bluez_client.instances

    await client.disconnect()
    await _run_pending_release()
    assert disconnected == [client]
    assert not backend.bus_open
    assert backend.disconnect_calls == 1

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_reconnect_while_release_pending(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A reconnect before the release runs keeps the new backend's bus."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    old = mock_bluez_client.instances[0]

    old.drop()
    await client.connect()
    new = mock_bluez_client.instances[1]
    await _run_pending_release()
    assert not old.bus_open
    assert new.bus_open
    assert new.is_connected
    assert new.disconnect_calls == 0

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_bus_release_error_is_logged_at_debug(
    mock_bluez_client: type[FakeBlueZClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An error while releasing the dead bus is swallowed and logged at debug."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances
    backend.release_error = EOFError()

    with caplog.at_level(logging.DEBUG, logger="habluetooth.wrappers"):
        backend.drop()
        await _run_pending_release()
    assert backend.disconnect_calls == 1
    records = [
        r for r in caplog.records if "error releasing the D-Bus connection" in r.message
    ]
    assert len(records) == 1
    assert records[0].levelno == logging.DEBUG
    assert records[0].exc_info is not None

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_non_bluez_backend_not_released_on_drop() -> None:
    """Backends other than BlueZ D-Bus are left alone when the device drops."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()

    class _OtherClient(FakeBlueZClient):
        instances: ClassVar[list[FakeBlueZClient]] = []

    with patch(
        "habluetooth.wrappers.get_platform_client_backend_type",
        return_value=(_OtherClient, BleakBackend.CORE_BLUETOOTH),
    ):
        disconnected: list[bleak.BleakClient] = []
        client = await _connect_bluez_wrapper(disconnected.append)
    (backend,) = _OtherClient.instances

    backend.drop()
    await _run_pending_release()
    assert disconnected == [client]
    assert backend.bus_open
    assert backend.disconnect_calls == 0

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_disconnect_keeps_newer_disconnecting_backend(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A finishing disconnect does not clear a marker a newer one has set."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances
    newer_backend = Mock()
    original_disconnect = backend.disconnect

    async def _disconnect_overtaken(*args: Any, **kwargs: Any) -> None:
        # A later disconnect() of a newer backend starts while this one is
        # still in flight.
        client._disconnecting_backend = newer_backend
        await original_disconnect(*args, **kwargs)

    backend.disconnect = _disconnect_overtaken  # type: ignore[method-assign]
    await client.disconnect()
    assert client._disconnecting_backend is newer_backend

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_unexpected_release_error_is_logged_at_warning(
    mock_bluez_client: type[FakeBlueZClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unexpected error while releasing the bus is logged at warning."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances
    backend.release_error = RuntimeError("boom")

    with caplog.at_level(logging.DEBUG, logger="habluetooth.wrappers"):
        backend.drop()
        await _run_pending_release()
    records = [
        r for r in caplog.records if "error releasing the D-Bus connection" in r.message
    ]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    assert records[0].exc_info is not None

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_callback_during_connect_retry_does_not_release(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """
    A drop reported while connect() is still running does not release the bus.

    bleak fires the disconnected callback during its le-connection-abort-by-local
    retry, which reuses the same backend and its next D-Bus connection.
    """
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    disconnected: list[bleak.BleakClient] = []

    async def _connect_with_retry(
        self: FakeBlueZClient, *args: Any, **kwargs: Any
    ) -> None:
        self.bus_open = True
        self._connected = True
        self.drop()  # le-connection-abort-by-local: BlueZ reports the drop
        await _run_pending_release()  # let any scheduled release run mid-connect
        self.bus_open = True  # the retry's new bus
        self._connected = True

    with patch.object(mock_bluez_client, "connect", _connect_with_retry):
        client = await _connect_bluez_wrapper(disconnected.append)
    (backend,) = mock_bluez_client.instances

    # The consumer still hears about the drop, as before.
    assert disconnected == [client]
    retry_bus_open = backend.bus_open
    assert backend.disconnect_calls == 0
    assert retry_bus_open

    # Once connected, a real drop releases the bus.
    backend.drop()
    await _run_pending_release()
    assert disconnected == [client, client]
    assert backend.disconnect_calls == 1
    assert not backend.bus_open

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_set_disconnected_callback_keeps_release(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """Replacing the callback on a connected client keeps the bus release armed."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances
    disconnected: list[bleak.BleakClient] = []

    client.set_disconnected_callback(disconnected.append)
    backend.drop()
    await _run_pending_release()
    assert disconnected == [client]
    assert not backend.bus_open

    # On the dropped backend a new callback no longer arms a release.
    client.set_disconnected_callback(disconnected.append)
    backend.drop()
    await _run_pending_release()
    assert disconnected == [client, client]
    assert backend.disconnect_calls == 1

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_drop_before_release_armed_still_releases(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A drop at the end of connect(), before the release is armed, still frees it."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    disconnected: list[bleak.BleakClient] = []

    async def _connect_then_drop(
        self: FakeBlueZClient, *args: Any, **kwargs: Any
    ) -> None:
        self.bus_open = True
        self._connected = True
        self.drop()

    with patch.object(mock_bluez_client, "connect", _connect_then_drop):
        client = await _connect_bluez_wrapper(disconnected.append)
    (backend,) = mock_bluez_client.instances

    await _run_pending_release()
    assert disconnected == [client]
    assert backend.disconnect_calls == 1
    assert not backend.bus_open

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_no_release_after_manager_shutdown(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A drop after the manager stopped schedules nothing but still notifies."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    disconnected: list[bleak.BleakClient] = []
    client = await _connect_bluez_wrapper(disconnected.append)
    (backend,) = mock_bluez_client.instances

    with mock_shutdown(_get_manager()):
        backend.drop()
        await _run_pending_release()
    assert disconnected == [client]
    assert backend.disconnect_calls == 0
    assert backend.bus_open

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_failed_user_disconnect_after_drop_releases(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A user disconnect that raises after a concurrent drop still frees the bus."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances
    original_disconnect = backend.disconnect

    async def _drop_then_raise(*args: Any, **kwargs: Any) -> None:
        if backend.disconnect_calls == 0:
            backend.disconnect_calls += 1
            backend.drop()
            raise TimeoutError
        await original_disconnect(*args, **kwargs)

    backend.disconnect = _drop_then_raise  # type: ignore[method-assign]
    with pytest.raises(TimeoutError):
        await client.disconnect()
    await _run_pending_release()
    assert backend.disconnect_calls == 2
    assert not backend.bus_open

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_failed_user_disconnect_with_link_up_does_not_release(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """A user disconnect that raises with the link still up schedules no release."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances

    async def _raise(*args: Any, **kwargs: Any) -> None:
        backend.disconnect_calls += 1
        raise TimeoutError

    backend.disconnect = _raise  # type: ignore[method-assign]
    with pytest.raises(TimeoutError):
        await client.disconnect()
    await _run_pending_release()
    assert backend.disconnect_calls == 1
    assert backend.bus_open

    cancel_hci0()
    cancel_hci1()


def _gatt_char() -> Mock:
    """Return a writable characteristic the wrapper resolves as given."""
    char = Mock(spec=BleakGATTCharacteristic)
    char.properties = ["read", "write", "notify"]
    return char


def _gatt_descriptor() -> Mock:
    """Return a descriptor that is not the CCCD."""
    desc = Mock(spec=BleakGATTDescriptor)
    desc.uuid = "00002901-0000-1000-8000-00805f9b34fb"
    return desc


_GATT_CALLS: list[
    tuple[str, Callable[[bleak.BleakClient], Coroutine[Any, Any, Any]]]
] = [
    ("read_gatt_char", lambda client: client.read_gatt_char(_gatt_char())),
    ("write_gatt_char", lambda client: client.write_gatt_char(_gatt_char(), b"\x01")),
    (
        "read_gatt_descriptor",
        lambda client: client.read_gatt_descriptor(_gatt_descriptor()),
    ),
    (
        "write_gatt_descriptor",
        lambda client: client.write_gatt_descriptor(_gatt_descriptor(), b"\x01"),
    ),
    ("start_notify", lambda client: client.start_notify(_gatt_char(), Mock())),
    ("stop_notify", lambda client: client.stop_notify(_gatt_char())),
]


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
@pytest.mark.parametrize(
    "gatt_call", [pytest.param(call, id=name) for name, call in _GATT_CALLS]
)
async def test_bluez_drop_during_gatt_poll_fails_with_bleak_error(
    mock_bluez_client: type[FakeBlueZClient],
    gatt_call: Callable[[bleak.BleakClient], Coroutine[Any, Any, Any]],
) -> None:
    """A GATT call polling on a bus released under it fails with BleakError."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances

    call = asyncio.create_task(gatt_call(client))
    await backend.in_call.wait()  # the call is now waiting on BlueZ
    backend.drop()
    await _run_pending_release()  # released at once, under the waiting call
    assert not backend.bus_open
    with pytest.raises(BleakError, match="device disconnected") as exc_info:
        await call
    # Polling calls trip the bus assert; notify calls awaiting a reply get
    # EOFError when the bus closes.
    assert isinstance(exc_info.value.__cause__, AssertionError | EOFError)
    assert backend.disconnect_calls == 1

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_drop_during_gatt_poll_under_optimize(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """Under python -O the released bus fails with AttributeError; it is mapped."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances
    backend.optimized = True

    call = asyncio.create_task(client.read_gatt_char(_gatt_char()))
    await backend.in_call.wait()
    backend.drop()
    await _run_pending_release()

    with pytest.raises(BleakError, match="device disconnected") as exc_info:
        await call
    assert isinstance(exc_info.value.__cause__, AttributeError)
    assert exc_info.value.__cause__.obj is None

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_unrelated_assertion_error_propagates(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """An AssertionError from a backend that was not released is not masked."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances
    backend.bus_open = False  # trips the fake's assert without any release

    with pytest.raises(AssertionError):
        await client.read_gatt_char(_gatt_char())
    assert backend.disconnect_calls == 0

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_unrelated_attribute_error_after_release_propagates(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """An AttributeError that is not the released bus is not masked."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances

    async def _buggy() -> bytearray:
        backend.in_call.set()
        await backend.bus_closed.wait()
        msg = "typo"
        raise AttributeError(msg, name="typo", obj=object())

    backend._poll = _buggy  # type: ignore[method-assign]
    call = asyncio.create_task(client.read_gatt_char(_gatt_char()))
    await backend.in_call.wait()
    backend.drop()
    await _run_pending_release()

    with pytest.raises(AttributeError, match="typo"):
        await call

    cancel_hci0()
    cancel_hci1()


@pytest.mark.asyncio
@pytest.mark.usefixtures("two_adapters", "enable_bluetooth", "install_bleak_catcher")
async def test_bluez_gatt_call_on_connected_device_succeeds(
    mock_bluez_client: type[FakeBlueZClient],
) -> None:
    """GATT calls on a healthy link pass straight through to the backend."""
    _, cancel_hci0, cancel_hci1 = _generate_scanners_with_fake_devices()
    client = await _connect_bluez_wrapper()
    (backend,) = mock_bluez_client.instances

    async def _done(*args: Any, **kwargs: Any) -> bytearray:
        return bytearray(b"\x2a")

    backend._poll = _done  # type: ignore[method-assign]
    backend._await_reply = _done  # type: ignore[method-assign, assignment]
    for _, gatt_call in _GATT_CALLS:
        await gatt_call(client)
    assert await client.read_gatt_char(_gatt_char()) == bytearray(b"\x2a")

    cancel_hci0()
    cancel_hci1()


@pytest.mark.parametrize("address_type", [BDADDR_LE_PUBLIC, BDADDR_LE_RANDOM])
def test_get_device_address_type_from_mgmt_details(address_type: int) -> None:
    """Details built by the mgmt channel carry the advert's address type."""
    device = generate_ble_device(
        "00:00:00:00:00:03",
        "Test Device",
        make_bluez_details("00:00:00:00:00:03", "hci0", address_type),
    )
    assert _get_device_address_type(device) == address_type
