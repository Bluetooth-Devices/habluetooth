"""Bleak wrappers for bluetooth."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import warnings
import weakref
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NoReturn, Self, overload

from bleak import BleakClient, BleakError, normalize_uuid_str
from bleak.backends import BleakBackend
from bleak.backends.client import BaseBleakClient, get_platform_client_backend_type
from bleak.backends.device import BLEDevice
from bleak_retry_connector import (
    ble_device_description,
    clear_cache,
    device_source,
)

from .central_manager import get_manager
from .const import (
    BDADDR_LE_PUBLIC,
    BDADDR_LE_RANDOM,
    CALLBACK_TYPE,
    CLIENT_DISCONNECT_TIMEOUT,
    ConnectParams,
)
from .models import BluetoothReachabilityIntent

FILTER_UUIDS: Final = "UUIDs"
_LOGGER = logging.getLogger(__name__)


def _get_device_address_type(device: BLEDevice) -> int:
    """
    Get the address type for a BLE device.

    Returns:
        BDADDR_LE_RANDOM if the device has a random address, BDADDR_LE_PUBLIC otherwise

    """
    details: dict[str, dict[str, Any]] = device.details
    return (
        BDADDR_LE_RANDOM
        if details.get("props", {}).get("AddressType") == "random"
        else BDADDR_LE_PUBLIC
    )


if TYPE_CHECKING:
    import uuid
    from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator

    from bleak.args import SizedBuffer
    from bleak.args.bluez import BlueZNotifyArgs
    from bleak.args.corebluetooth import CBStartNotifyArgs
    from bleak.backends.characteristic import BleakGATTCharacteristic
    from bleak.backends.descriptor import BleakGATTDescriptor
    from bleak.backends.scanner import (
        AdvertisementData,
        AdvertisementDataCallback,
        AdvertisementDataFilter,
    )

    from .base_scanner import BaseHaScanner
    from .manager import BluetoothManager


@dataclass(slots=True)
class _HaWrappedBleakBackend:
    """Wrap bleak backend to make it usable by Home Assistant."""

    device: BLEDevice
    scanner: BaseHaScanner
    client: type[BaseBleakClient]
    source: str | None
    backend_name: BleakBackend | str


class HaBleakScannerWrapper:
    """A wrapper that uses the single instance."""

    def __init__(
        self,
        *args: Any,
        detection_callback: AdvertisementDataCallback | None = None,
        service_uuids: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the BleakScanner."""
        self._detection_cancel: CALLBACK_TYPE | None = None
        self._mapped_filters: dict[str, set[str]] = {}
        self._advertisement_data_callback: AdvertisementDataCallback | None = None
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self._started = False
        remapped_kwargs = {
            "detection_callback": detection_callback,
            "service_uuids": service_uuids or [],
            **kwargs,
        }
        self._map_filters(*args, **remapped_kwargs)
        if detection_callback is not None:
            self._advertisement_data_callback = detection_callback
        # Callback registered in start(), torn down in stop().

    @classmethod
    async def find_device_by_address(
        cls, device_identifier: str, timeout: float = 10.0, **kwargs: Any
    ) -> BLEDevice | None:
        """Find a device by address."""
        manager = get_manager()
        return manager.async_ble_device_from_address(
            device_identifier, True
        ) or manager.async_ble_device_from_address(device_identifier, False)

    @classmethod
    async def find_device_by_name(
        cls, name: str, timeout: float = 10.0, **kwargs: Any
    ) -> BLEDevice | None:
        """Find a device by name."""
        return await cls.find_device_by_filter(
            lambda d, ad: ad.local_name == name,
            timeout=timeout,
            **kwargs,
        )

    @classmethod
    async def find_device_by_filter(
        cls,
        filterfunc: AdvertisementDataFilter,
        timeout: float = 10.0,
        **kwargs: Any,
    ) -> BLEDevice | None:
        """Find a device by filter."""
        manager = get_manager()
        for info in manager.async_discovered_service_info(False):
            if filterfunc(info.device, info.advertisement):
                return info.device
        return None

    @overload
    @classmethod
    async def discover(
        cls, timeout: float = 5.0, *, return_adv: Literal[False] = False, **kwargs: Any
    ) -> list[BLEDevice]: ...

    @overload
    @classmethod
    async def discover(
        cls, timeout: float = 5.0, *, return_adv: Literal[True], **kwargs: Any
    ) -> dict[str, tuple[BLEDevice, AdvertisementData]]: ...

    @classmethod
    async def discover(
        cls, timeout: float = 5.0, *, return_adv: bool = False, **kwargs: Any
    ) -> list[BLEDevice] | dict[str, tuple[BLEDevice, AdvertisementData]]:
        """Discover devices."""
        infos = get_manager().async_discovered_service_info(True)
        if return_adv:
            return {info.address: (info.device, info.advertisement) for info in infos}
        return [info.device for info in infos]

    async def stop(self, *args: Any, **kwargs: Any) -> None:
        """Stop scanning for devices."""
        self._started = False
        self._cancel_callback()

    async def start(self, *args: Any, **kwargs: Any) -> None:
        """Start scanning for devices."""
        self._started = True
        self._setup_detection_callback()

    async def __aenter__(self) -> Self:
        """Enter the context manager."""
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        """Exit the context manager."""
        await self.stop()

    def _map_filters(self, *args: Any, **kwargs: Any) -> bool:
        """Map the filters."""
        mapped_filters = {}
        if filters := kwargs.get("filters"):
            if filter_uuids := filters.get(FILTER_UUIDS):
                mapped_filters[FILTER_UUIDS] = set(filter_uuids)
            else:
                _LOGGER.warning("Only %s filters are supported", FILTER_UUIDS)
        if service_uuids := kwargs.get("service_uuids"):
            mapped_filters[FILTER_UUIDS] = set(service_uuids)
        if mapped_filters == self._mapped_filters:
            return False
        self._mapped_filters = mapped_filters
        return True

    def set_scanning_filter(self, *args: Any, **kwargs: Any) -> None:
        """Set the filters to use."""
        if self._map_filters(*args, **kwargs) and self._started:
            self._setup_detection_callback()

    def _cancel_callback(self) -> None:
        """Cancel callback."""
        if self._detection_cancel:
            self._detection_cancel()
            self._detection_cancel = None

    @property
    def discovered_devices(self) -> list[BLEDevice]:
        """Return a list of discovered devices."""
        return list(get_manager().async_discovered_devices(True))

    @property
    def discovered_devices_and_advertisement_data(
        self,
    ) -> dict[str, tuple[BLEDevice, AdvertisementData]]:
        """Return a dict of discovered devices and their advertisement data."""
        return {
            info.address: (info.device, info.advertisement)
            for info in get_manager().async_discovered_service_info(True)
        }

    def register_detection_callback(
        self, callback: AdvertisementDataCallback | None
    ) -> Callable[[], None]:
        """
        Register a detection callback (deprecated).

        bleak removed this method from ``BleakScanner``; it remains here only
        so integrations that have not yet migrated keep working. Pass
        ``detection_callback`` to the constructor instead. This shim will be
        removed in a future habluetooth release.
        """
        warnings.warn(
            "HaBleakScannerWrapper.register_detection_callback() is deprecated "
            "and will be removed in a future release; bleak already removed "
            "this method from BleakScanner. Pass detection_callback to the "
            "HaBleakScannerWrapper constructor instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        _LOGGER.warning(
            "HaBleakScannerWrapper.register_detection_callback() is deprecated "
            "and will be removed in a future release; bleak already removed "
            "this method from BleakScanner. Pass detection_callback to the "
            "HaBleakScannerWrapper constructor instead."
        )
        self._advertisement_data_callback = callback
        self._setup_detection_callback()
        return self._cancel_callback

    async def advertisement_data(
        self,
    ) -> AsyncGenerator[tuple[BLEDevice, AdvertisementData], None]:
        """Yield devices and advertisement data as they are discovered."""
        queue: asyncio.Queue[tuple[BLEDevice, AdvertisementData]] = asyncio.Queue()
        cancel = get_manager().async_register_bleak_callback(
            lambda bd, ad: queue.put_nowait((bd, ad)),
            self._mapped_filters,
        )
        try:
            while True:
                yield await queue.get()
        finally:
            cancel()

    def _setup_detection_callback(self) -> None:
        """Set up the detection callback."""
        if self._advertisement_data_callback is None:
            return
        callback = self._advertisement_data_callback
        self._cancel_callback()
        manager = get_manager()

        if not inspect.iscoroutinefunction(callback):
            detection_callback = callback
        else:

            def detection_callback(
                ble_device: BLEDevice, advertisement_data: AdvertisementData
            ) -> None:
                task = asyncio.create_task(callback(ble_device, advertisement_data))
                self._background_tasks.add(task)
                task.add_done_callback(self._background_tasks.discard)

        self._detection_cancel = manager.async_register_bleak_callback(
            detection_callback, self._mapped_filters
        )

    def __del__(self) -> None:
        """Delete the BleakScanner."""
        if self._detection_cancel:
            # Nothing to do if event loop is already closed
            with contextlib.suppress(RuntimeError):
                asyncio.get_running_loop().call_soon_threadsafe(self._detection_cancel)


class HaBleakClientWrapper(BleakClient):
    """
    Wrap the BleakClient to ensure it does not shutdown our scanner.

    If an address is passed into BleakClient instead of a BLEDevice,
    bleak will quietly start a new scanner under the hood to resolve
    the address. This can cause a conflict with our scanner. We need
    to handle translating the address to the BLEDevice in this case
    to avoid the whole stack from getting stuck in an in progress state
    when an integration does this.
    """

    def __init__(  # pylint: disable=super-init-not-called
        self,
        address_or_ble_device: str | BLEDevice,
        disconnected_callback: Callable[[BleakClient], None] | None = None,
        services: list[str] | None = None,
        *,
        timeout: float = 10.0,
        pair: bool = False,
        **kwargs: Any,
    ) -> None:
        """Initialize the BleakClient."""
        if isinstance(address_or_ble_device, BLEDevice):
            self.__address = address_or_ble_device.address
        else:
            # If we are passed an address we need to make sure
            # its not a subclassed str
            self.__address = str(address_or_ble_device)
        self.__disconnected_callback = disconnected_callback
        self.__manager = get_manager()
        self.__timeout = timeout
        self.__services = services
        self._backend: BaseBleakClient | None = None
        self._connected_scanner: BaseHaScanner | None = None
        self._connected_device: BLEDevice | None = None
        self._pair_before_connect = pair
        # Check if this client is being created through establish_connection
        # by checking for the '_is_retry_client' marker in kwargs
        self._is_retry_client = kwargs.pop("_is_retry_client", False)
        # bleak 2.0+ BleakClient.backend_id reads self._backend_id, but since
        # we skip super().__init__() it is never set. The real backend is not
        # chosen until connect(), so seed with "" and update there.
        self._backend_id: BleakBackend | str = ""
        # The backend a disconnect() call is tearing down, so its own
        # disconnected callback does not schedule a second teardown.
        self._disconnecting_backend: BaseBleakClient | None = None
        # BlueZ backends whose D-Bus connection was released after a drop.
        self._released_backends: weakref.WeakSet[BaseBleakClient] = weakref.WeakSet()

    @property
    def is_connected(self) -> bool:
        """Return True if the client is connected to a device."""
        return self._backend is not None and self._backend.is_connected

    async def clear_cache(self) -> bool:
        """Clear the GATT cache."""
        if self._backend is not None and hasattr(self._backend, "clear_cache"):
            return await self._backend.clear_cache()
        return await clear_cache(self.__address)

    async def set_connection_params(
        self,
        min_interval: int,
        max_interval: int,
        latency: int,
        timeout: int,
    ) -> None:
        """Set BLE connection parameters on a connected device."""
        if self._backend is not None and hasattr(
            self._backend, "set_connection_params"
        ):
            # The backend owns its own not-connected handling.
            await self._backend.set_connection_params(
                min_interval, max_interval, latency, timeout
            )
            return
        if not self.is_connected:
            _LOGGER.debug(
                "%s: not setting connection params; client is not connected",
                self.__address,
            )
            return
        # BlueZ local path - use mgmt API
        if (
            self._connected_scanner is not None
            and self._connected_device is not None
            and (adapter_idx := self._connected_scanner.adapter_idx) is not None
            and (mgmt_ctl := self.__manager.get_bluez_mgmt_ctl())
        ):
            mgmt_ctl.load_conn_params_explicit(
                adapter_idx,
                self._connected_device.address,
                _get_device_address_type(self._connected_device),
                min_interval,
                max_interval,
                latency,
                timeout,
            )
            return
        if self._backend is not None:
            _LOGGER.warning(
                "%s: Backend %s does not support setting connection"
                " parameters; Upgrade the backend library",
                self.__address,
                type(self._backend).__name__,
            )

    def set_disconnected_callback(
        self,
        callback: Callable[[BleakClient], None] | None,
        **kwargs: Any,
    ) -> None:
        """Set the disconnect callback."""
        self.__disconnected_callback = callback
        if backend := self._backend:
            backend.set_disconnected_callback(
                self._make_disconnected_callback(
                    callback, backend if backend.is_connected else None
                ),
                **kwargs,
            )

    def _make_disconnected_callback(
        self,
        callback: Callable[[BleakClient], None] | None,
        release_backend: BaseBleakClient | None = None,
    ) -> Callable[[], None] | None:
        """
        Make the disconnected callback.

        https://github.com/hbldh/bleak/pull/1256
        The disconnected callback needs to get the top level
        BleakClientWrapper instance, not the backend instance.

        The signature of the callback for the backend is:
            Callable[[], None]

        To make this work we need to wrap the callback in a partial
        that passes the BleakClientWrapper instance as the first
        argument.

        With release_backend, a local BlueZ backend also gets its D-Bus
        connection released when the device drops, see
        _on_bluez_disconnected. Pass it only once that backend's connect()
        has succeeded: bleak fires the callback during its internal
        le-connection-abort-by-local retry, which reuses the backend.
        """
        if release_backend is not None and self._backend_id == BleakBackend.BLUEZ_DBUS:
            return partial(self._on_bluez_disconnected, release_backend, callback)
        return None if callback is None else partial(callback, self)

    def _on_bluez_disconnected(
        self,
        backend: BaseBleakClient,
        callback: Callable[[BleakClient], None] | None,
    ) -> None:
        """
        Release the D-Bus connection of a BlueZ backend whose device dropped.

        Since hbldh/bleak#1923 the BlueZ backend only closes its private
        D-Bus connection in disconnect(). Callers like bleak-retry-connector
        make a new client on every reconnect and never disconnect the one
        that dropped, so each drop would leak a system bus connection along
        with the notify sessions BlueZ keeps for it, and every leaked
        session delivers each notification again after the next reconnect.
        """
        if backend is not self._disconnecting_backend:
            self._schedule_bluez_release(backend)
        if callback is not None:
            callback(self)

    def _schedule_bluez_release(self, backend: BaseBleakClient) -> None:
        """Schedule closing a dropped BlueZ backend's D-Bus connection."""
        if self.__manager.shutdown:
            # The manager already cancelled its background tasks; a task
            # scheduled now would outlive it. The bus goes with the process.
            _LOGGER.debug(
                "%s: shutdown; not releasing the D-Bus connection", self.__address
            )
            return
        self.__manager._async_add_background_task(
            self._async_release_bluez_bus(backend),
            f"{self.__address} release D-Bus connection",
        )

    async def _async_release_bluez_bus(self, backend: BaseBleakClient) -> None:
        """Close the D-Bus connection of a backend whose device is gone."""
        # Released right away: a delay would keep the dropped connection's
        # notify sessions alive across a quick reconnect, and BlueZ would
        # deliver each notification twice. GATT calls still polling on this
        # bus are mapped to BleakError by _released_bus_errors.
        self._released_backends.add(backend)
        try:
            # With the device gone this skips the D-Bus Disconnect call and
            # only closes the bus.
            await backend.disconnect()
        except (EOFError, BleakError):
            # A call still in flight on the dead bus fails with EOFError;
            # nothing is left to tear down either way.
            _LOGGER.debug(
                "%s: error releasing the D-Bus connection",
                self.__address,
                exc_info=True,
            )
        except Exception:  # pylint: disable=broad-except
            _LOGGER.warning(
                "%s: unexpected error releasing the D-Bus connection",
                self.__address,
                exc_info=True,
            )

    @contextlib.contextmanager
    def _released_bus_errors(self) -> Iterator[None]:
        """
        Map a GATT call that raced the release of its bus to BleakError.

        bleak's BlueZ GATT calls poll on InProgress and assert the bus
        between polls; when the device drops and the bus is released under
        them they would raise AssertionError (AttributeError under -O).
        Only errors from a backend this wrapper released are mapped.
        """
        backend = self._backend
        try:
            yield
        except (AssertionError, AttributeError) as err:
            if backend is not None and backend in self._released_backends:
                msg = f"{self.__address}: device disconnected"
                raise BleakError(msg) from err
            raise

    async def read_gatt_char(
        self,
        char_specifier: BleakGATTCharacteristic | int | str | uuid.UUID,
        *,
        use_cached: bool = False,
        **kwargs: Any,
    ) -> bytearray:
        """Read a GATT characteristic."""
        with self._released_bus_errors():
            return await super().read_gatt_char(
                char_specifier, use_cached=use_cached, **kwargs
            )

    async def write_gatt_char(
        self,
        char_specifier: BleakGATTCharacteristic | int | str | uuid.UUID,
        data: SizedBuffer,
        response: bool | None = None,
    ) -> None:
        """Write a GATT characteristic."""
        with self._released_bus_errors():
            await super().write_gatt_char(char_specifier, data, response)

    async def read_gatt_descriptor(
        self,
        desc_specifier: BleakGATTDescriptor | int,
        *,
        use_cached: bool = False,
        **kwargs: Any,
    ) -> bytearray:
        """Read a GATT descriptor."""
        with self._released_bus_errors():
            return await super().read_gatt_descriptor(
                desc_specifier, use_cached=use_cached, **kwargs
            )

    async def write_gatt_descriptor(
        self,
        desc_specifier: BleakGATTDescriptor | int,
        data: SizedBuffer,
    ) -> None:
        """Write a GATT descriptor."""
        with self._released_bus_errors():
            await super().write_gatt_descriptor(desc_specifier, data)

    async def start_notify(
        self,
        char_specifier: BleakGATTCharacteristic | int | str | uuid.UUID,
        callback: Callable[
            [BleakGATTCharacteristic, bytearray], Awaitable[None] | None
        ],
        *,
        bluez: BlueZNotifyArgs = {},  # noqa: B006
        cb: CBStartNotifyArgs = {},  # noqa: B006
        **kwargs: Any,
    ) -> None:
        """Start notifications on a GATT characteristic."""
        with self._released_bus_errors():
            await super().start_notify(
                char_specifier, callback, bluez=bluez, cb=cb, **kwargs
            )

    async def stop_notify(
        self, char_specifier: BleakGATTCharacteristic | int | str | uuid.UUID
    ) -> None:
        """Stop notifications on a GATT characteristic."""
        with self._released_bus_errors():
            await super().stop_notify(char_specifier)

    async def connect(self, **kwargs: Any) -> None:  # noqa: C901
        """Connect to the specified GATT server."""
        if self.is_connected:
            return

        # Warn if not using bleak-retry-connector's establish_connection
        if not self._is_retry_client:
            _LOGGER.warning(
                "%s: BleakClient.connect() called without bleak-retry-connector. "
                "For reliable connection establishment, use "
                "bleak_retry_connector.establish_connection(). "
                "See https://github.com/Bluetooth-Devices/bleak-retry-connector",
                self.__address,
            )

        manager = self.__manager
        if manager.shutdown:
            msg = "Bluetooth is already shutdown"
            raise BleakError(msg)
        if debug_logging := _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("%s: Looking for backend to connect", self.__address)
        wrapped_backend = self._async_get_best_available_backend_and_device(manager)
        device = wrapped_backend.device
        scanner = wrapped_backend.scanner
        self._backend_id = wrapped_backend.backend_name
        self._backend = backend = wrapped_backend.client(
            device,
            disconnected_callback=self._make_disconnected_callback(
                self.__disconnected_callback
            ),
            services=(
                None
                if self.__services is None
                else set(map(normalize_uuid_str, self.__services))
            ),
            timeout=self.__timeout,
            bluez={},
        )
        description = ""
        rssi = None
        if debug_logging:
            # Only lookup the description if we are going to log it
            description = ble_device_description(device)
            device_adv = scanner.get_discovered_device_advertisement_data(
                device.address
            )
            if TYPE_CHECKING:
                assert device_adv is not None
            adv = device_adv[1]
            rssi = adv.rssi
            backend_name = (
                f" [{wrapped_backend.backend_name}]"
                if wrapped_backend.backend_name
                else ""
            )
            _LOGGER.debug(
                "%s: Connecting via %s%s (last rssi: %s)",
                description,
                scanner.name,
                backend_name,
                rssi,
            )

        # Load fast connection parameters before connecting if mgmt API is available
        self._load_conn_params(
            scanner,
            device,
            ConnectParams.FAST,
            debug_logging,
            description,
        )

        connected = False
        address = device.address
        try:
            scanner._add_connecting(address)
            await super().connect(**kwargs)
            connected = True
        finally:
            scanner._finished_connecting(address, connected)
            if not connected:
                # Clear backend on any failure path (including BaseException
                # such as asyncio.CancelledError) so the wrapper does not hold
                # a partially-initialised backend.
                self._backend = None
            # Local adapters need an explicit slot release on failure;
            # remote scanners manage slot accounting on the proxy side.
            if not connected and not wrapped_backend.source:
                manager.async_release_connection_slot(device)

        # Load medium connection parameters after successful connection
        if connected:
            if self._backend_id == BleakBackend.BLUEZ_DBUS:
                # Arm the D-Bus release only now: bleak fires the callback
                # during its le-connection-abort-by-local retry in connect().
                backend.set_disconnected_callback(
                    self._make_disconnected_callback(
                        self.__disconnected_callback, backend
                    )
                )
                if not backend.is_connected:
                    # It dropped before the release was armed, so its
                    # callback has already fired without one.
                    self._schedule_bluez_release(backend)
            if manager.async_scanner_by_source(scanner.source) is not scanner:
                await self._async_abort_unregistered_mid_connect(scanner)
            self._track(scanner, device)
            self._load_conn_params(
                scanner,
                device,
                ConnectParams.MEDIUM,
                debug_logging,
                description,
            )

        if debug_logging:
            _LOGGER.debug(
                "%s: %s via %s%s (last rssi: %s)",
                description,
                "Connected" if connected else "Failed to connect",
                scanner.name,
                backend_name,
                rssi,
            )
        return

    def _load_conn_params(
        self,
        scanner: BaseHaScanner,
        device: BLEDevice,
        params: ConnectParams,
        debug_logging: bool,
        description: str,
    ) -> None:
        """Load connection parameters for a device."""
        if (
            (adapter_idx := scanner.adapter_idx) is not None
            and (mgmt_ctl := self.__manager.get_bluez_mgmt_ctl())
            and mgmt_ctl.load_conn_params(
                adapter_idx,
                device.address,
                _get_device_address_type(device),
                params,
            )
            and debug_logging
        ):
            _LOGGER.debug("%s: Loaded %s connection parameters", description, params)

    def _async_get_backend_for_ble_device(
        self, manager: BluetoothManager, scanner: BaseHaScanner, ble_device: BLEDevice
    ) -> _HaWrappedBleakBackend | None:
        """Get the backend for a BLEDevice."""
        if not (source := device_source(ble_device)):
            # If client is not defined in details
            # its the client for this platform
            if not manager.async_allocate_connection_slot(ble_device):
                return None
            backend = get_platform_client_backend_type()
            # bleak 2.0.0+ returns a tuple (backend_class, backend_id)
            if isinstance(backend, tuple):
                cls, backend_name = backend
            else:
                cls = backend
                backend_name = type(cls).__name__
            return _HaWrappedBleakBackend(
                ble_device, scanner, cls, source, backend_name
            )

        # Make sure the backend can connect to the device
        # as some backends have connection limits
        if not scanner.connector or not scanner.connector.can_connect():
            return None

        return _HaWrappedBleakBackend(
            ble_device,
            scanner,
            scanner.connector.client,
            source,
            type(scanner.connector.client).__name__,
        )

    def _async_get_best_available_backend_and_device(
        self, manager: BluetoothManager
    ) -> _HaWrappedBleakBackend:
        """
        Get a best available backend and device for the given address.

        This method will return the backend with the best rssi
        that has a free connection slot.
        """
        address = self.__address
        sorted_devices = sorted(
            manager.async_scanner_devices_by_address(self.__address, True),
            key=lambda x: x.advertisement.rssi,
            reverse=True,
        )
        rssi_diff = 0  # Default when there's only one device
        if len(sorted_devices) > 1:
            rssi_diff = (
                sorted_devices[0].advertisement.rssi
                - sorted_devices[1].advertisement.rssi
            )
            sorted_devices = sorted(
                sorted_devices,
                key=lambda device: device.score_connection_path(rssi_diff),
                reverse=True,
            )

        if sorted_devices and _LOGGER.isEnabledFor(logging.INFO):
            _LOGGER.info(
                "%s - %s: Found %s connection path(s), preferred order: %s",
                address,
                sorted_devices[0].ble_device.name,
                len(sorted_devices),
                ", ".join(
                    (
                        f"{device.scanner.name} "
                        f"(RSSI={device.advertisement.rssi}) "
                        f"(failures={device.scanner.connection_failures(address)}) "
                        f"(in_progress={device.scanner.connections_in_progress()}) "
                        + (
                            f"(slots={allocations.free}/{allocations.slots} free) "
                            if (allocations := device.scanner.get_allocations())
                            else ""
                        )
                        + f"(score={device.score_connection_path(rssi_diff)})"
                    )
                    for device in sorted_devices
                ),
            )

        for device in sorted_devices:
            if backend := self._async_get_backend_for_ble_device(
                manager, device.scanner, device.ble_device
            ):
                return backend

        # Check if all registered scanners are passive-only
        if scanners := manager.async_current_scanners():
            has_active_capable_scanner = any(
                scanner.connectable for scanner in scanners
            )

            if not has_active_capable_scanner:
                scanner_names = [scanner.name for scanner in scanners]
                msg = (
                    f"{address}: No connectable Bluetooth adapters. "
                    f"Shelly devices are passive-only and cannot connect. "
                    f"Need local Bluetooth adapter or ESPHome proxy. "
                    f"Available: {', '.join(scanner_names)}"
                )
                raise BleakError(msg)

        msg = (
            "No backend with an available connection slot that can reach address"
            f" {address} was found"
        )
        # Best-effort diagnostics; never let a diagnostics failure mask the
        # original "no backend" error we are about to raise.
        try:
            diagnostics = manager.async_address_reachability_diagnostics(
                address, BluetoothReachabilityIntent.CONNECTION
            )
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Error building reachability diagnostics for %s", address)
        else:
            msg = f"{msg}: {diagnostics}"
        raise BleakError(msg)

    def _track(self, scanner: BaseHaScanner, device: BLEDevice) -> None:
        """Record the connected path; the scanner set follows the pointer."""
        if (previous := self._connected_scanner) is not None and (
            previous is not scanner
        ):
            # Reconnect landed on a different scanner.
            previous._clients.discard(self)
        self._connected_scanner = scanner
        self._connected_device = device
        # Disconnected by the manager if the scanner is unregistered.
        scanner._clients.add(self)

    def _untrack(self) -> None:
        """Drop the connected path."""
        if (scanner := self._connected_scanner) is not None:
            scanner._clients.discard(self)
            self._connected_scanner = None
            self._connected_device = None

    def _untrack_if_down(self) -> None:
        """Drop the connected path unless the link may still be up."""
        if not self.is_connected:
            self._untrack()

    def _give_up(self, notify: bool = False) -> None:
        """
        Drop the backend and tracking for a link this wrapper no longer owns.

        When the teardown failed the link leaks to BlueZ (logged by the
        caller), but the wrapper must not keep reporting connected: the
        next establish_connection retry must re-resolve a backend instead
        of short circuiting on is_connected. With notify, the consumer's
        disconnected callback fires so integrations that wait for it
        schedule their reconnect.
        """
        was_up = self.is_connected
        self._detach_disconnected_callback()
        self._backend = None
        self._untrack()
        if (
            notify
            # The backend already fired the callback if the link was down.
            and was_up
            and (
                callback := self._make_disconnected_callback(
                    self.__disconnected_callback
                )
            )
            is not None
        ):
            asyncio.get_running_loop().call_soon(callback)

    def _detach_disconnected_callback(self) -> None:
        """
        Silence the backend's disconnected callback.

        An orphaned or aborting backend must not fire the consumer's
        callback: against a later reconnect when a leaked link drops, or
        for a connect that is about to raise.
        """
        if (backend := self._backend) is None:
            return
        try:
            backend.set_disconnected_callback(None)
        except Exception:  # pylint: disable=broad-except
            # A stale backend that later fires will reach the consumer.
            _LOGGER.warning(
                "%s: could not detach the disconnected callback",
                self.__address,
                exc_info=True,
            )

    async def _async_abort_unregistered_mid_connect(
        self, scanner: BaseHaScanner
    ) -> NoReturn:
        """
        Fail a connect whose scanner was unregistered while in flight.

        Tears the link down inline, without ever tracking it, so the
        wrapper reports disconnected and the caller can retry elsewhere.
        The slot needs no explicit release: it stays occupied while the
        link is up, and the slot manager's device watcher (or the
        adapter's removal) already covers the other exits.
        """
        # The caller learns about this through the BleakError; silence the
        # callback first or a clean teardown would fire it mid connect.
        self._detach_disconnected_callback()
        try:
            async with asyncio.timeout(CLIENT_DISCONNECT_TIMEOUT) as timed_out:
                await self.disconnect()
        except asyncio.CancelledError:
            _LOGGER.debug(
                "%s: cancelled disconnecting after scanner %s was"
                " unregistered mid connect",
                self.__address,
                scanner.name,
            )
            raise
        except Exception as exc:  # pylint: disable=broad-except
            if isinstance(exc, TimeoutError) and timed_out.expired():
                _LOGGER.warning(
                    "%s: timed out disconnecting after scanner %s was"
                    " unregistered mid connect",
                    self.__address,
                    scanner.name,
                )
            else:
                _LOGGER.exception(
                    "%s: error disconnecting after scanner %s was"
                    " unregistered mid connect",
                    self.__address,
                    scanner.name,
                )
        finally:
            # On every exit, including cancellation, the wrapper must not
            # keep a handle to the doomed link.
            self._give_up()
        msg = (
            f"{self.__address}: scanner {scanner.name} was unregistered during connect"
        )
        raise BleakError(msg)

    async def disconnect(self) -> None:
        """Disconnect from the device."""
        if self._backend is None:
            # No backend means not connected; drop any pointers left by an
            # earlier failed teardown.
            self._untrack()
            return
        self._disconnecting_backend = backend = self._backend
        try:
            await backend.disconnect()
        except BaseException:
            # A raise may leave the link up; keep the client tracked then so
            # scanner unregister can still tear it down.
            self._untrack_if_down()
            if self._backend_id == BleakBackend.BLUEZ_DBUS and not backend.is_connected:
                # A drop during this call had its release suppressed; make
                # sure the bus still goes. Releasing twice is a no-op.
                self._schedule_bluez_release(backend)
            raise
        finally:
            if self._disconnecting_backend is backend:
                self._disconnecting_backend = None
        self._untrack()
