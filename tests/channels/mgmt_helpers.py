"""Build BlueZ mgmt messages and deliver them through the protocol's readers."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING
from unittest.mock import Mock

from habluetooth.channels.bluez import COMMAND_HEADER_PACK, BluetoothMGMTProtocol

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from habluetooth.base_scanner import BaseHaScanner

# cdef globals in bluez.pxd, so the compiled module does not export them.
DEVICE_FOUND = 0x0012
ADV_MONITOR_DEVICE_FOUND = 0x002F


def device_found_frame(
    address: str = "AA:BB:CC:DD:EE:FF",
    rssi: int = -60,
    ad_data: bytes = b"\x02\x01\x06",
    *,
    controller_idx: int = 0,
    address_type: int = 1,
    monitor_handle: int | None = None,
) -> bytes:
    """
    Build a DEVICE_FOUND message, or ADV_MONITOR_DEVICE_FOUND with a handle.

    Params are address (6, little endian), address type, rssi, flags (4),
    advertising data length (2) and the advertising data.
    """
    params = (
        bytes.fromhex(address.replace(":", ""))[::-1]
        + bytes((address_type, rssi & 0xFF))
        + b"\x00\x00\x00\x00"
        + len(ad_data).to_bytes(2, "little")
        + ad_data
    )
    event = DEVICE_FOUND
    if monitor_handle is not None:
        event = ADV_MONITOR_DEVICE_FOUND
        params = monitor_handle.to_bytes(2, "little") + params
    return COMMAND_HEADER_PACK(event, controller_idx, len(params)) + params


class FrameSocket:
    """A socket stand-in whose recv returns queued messages or raises them."""

    def __init__(self, messages: Iterable[bytes | BaseException] = ()) -> None:
        """Queue the results of the next recv calls."""
        self.messages: deque[bytes | BaseException] = deque(messages)
        self.recv_calls = 0
        self.closed = False

    def recv(self, bufsize: int) -> bytes:
        """Return the next queued message; raise BlockingIOError when empty."""
        self.recv_calls += 1
        if not self.messages:
            raise BlockingIOError
        message = self.messages.popleft()
        if isinstance(message, BaseException):
            raise message
        return message

    def fileno(self) -> int:
        """Return a placeholder fd; only a mock event loop ever sees it."""
        return -1 if self.closed else 7

    def close(self) -> None:
        """Mark the socket closed."""
        self.closed = True


def make_protocol(
    scanners: dict[int, BaseHaScanner] | None = None,
    *,
    on_connection_lost: Callable[[], None] | None = None,
    sock: object | None = None,
    pairing_handlers: dict[tuple[int, str], Callable[..., None]] | None = None,
) -> BluetoothMGMTProtocol:
    """Return a protocol with mock callbacks for anything not given."""
    return BluetoothMGMTProtocol(
        {} if scanners is None else scanners,
        Mock() if on_connection_lost is None else on_connection_lost,
        Mock(return_value=False),
        Mock() if sock is None else sock,  # type: ignore[arg-type]
        {} if pairing_handlers is None else pairing_handlers,
    )


def feed(protocol: BluetoothMGMTProtocol, *messages: bytes) -> None:
    """Deliver whole mgmt messages through the protocol's socket.recv reader."""
    sock = protocol._sock
    connected = protocol.connected
    protocol._sock = FrameSocket(messages)  # type: ignore[assignment]
    # The reader only runs while connected; it stops once a callback closes.
    protocol.connected = True
    try:
        protocol._read_ready_py()
    finally:
        protocol._sock = sock
        protocol.connected = connected


def start_socket_reader(protocol: BluetoothMGMTProtocol) -> Callable[[], None]:
    """Start reading as production does and return the reader it registered."""
    loop = Mock()
    protocol.start_reading(loop)
    reader: Callable[[], None] = loop.add_reader.call_args.args[1]
    return reader
