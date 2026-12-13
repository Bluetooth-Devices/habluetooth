
import cython

from ..base_scanner cimport BaseHaScanner
cdef bint TYPE_CHECKING
cdef bint _COMPILED
cdef bint _USE_C_RECV
cdef int _EAGAIN

cdef extern from *:
    """
    #include <errno.h>
    #ifdef _WIN32
    /* Mgmt sockets are Linux only; the reader never takes this path there. */
    static Py_ssize_t habluetooth_mgmt_recv(int fd, unsigned char *buf, Py_ssize_t len) {
        return -ENOSYS;
    }
    #else
    #include <sys/socket.h>
    /* Read one mgmt message without raising. Returns its size (0 is EOF),
       -EAGAIN when the queue is empty or the read was interrupted, or
       -errno for any other error. */
    static Py_ssize_t habluetooth_mgmt_recv(int fd, unsigned char *buf, Py_ssize_t len) {
        Py_ssize_t n = recv(fd, buf, (size_t)len, MSG_DONTWAIT);
        if (n >= 0) return n;
        if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) return -EAGAIN;
        return -errno;
    }
    #endif
    """
    Py_ssize_t _mgmt_recv "habluetooth_mgmt_recv"(int fd, unsigned char *buf, Py_ssize_t len)

cdef unsigned short DEVICE_FOUND
cdef unsigned short ADV_MONITOR_DEVICE_FOUND
cdef unsigned short MGMT_OP_GET_CONNECTIONS
cdef unsigned short MGMT_OP_LOAD_CONN_PARAM
cdef unsigned short MGMT_EV_CMD_COMPLETE
cdef unsigned short MGMT_EV_CMD_STATUS
cdef unsigned short MGMT_EV_NEW_LONG_TERM_KEY
cdef unsigned short MGMT_EV_USER_CONFIRM_REQUEST
cdef unsigned short MGMT_EV_USER_PASSKEY_REQUEST
cdef unsigned short MGMT_EV_AUTH_FAILED
cdef unsigned short MGMT_EV_DISCOVERING
cdef unsigned int _MAX_READS_PER_WAKEUP
cdef Py_ssize_t _MAX_CACHED_DEVICES
cdef unsigned char _BDADDR_LE_RANDOM
cdef unsigned int HEADER_SIZE
cdef Py_ssize_t _RECV_SIZE

cdef class BluetoothMGMTProtocol:

    cdef public bint connected
    cdef object _loop
    cdef dict _scanners
    cdef dict _pairing_handlers
    cdef object _on_connection_lost
    cdef object _is_shutting_down
    cdef dict _pending_commands
    cdef public object _sock
    cdef bytearray _recv_buffer
    cdef int _fd
    cdef dict _devices
    cdef bint _warned_malformed

    @cython.locals(cstr="unsigned char *", size="Py_ssize_t", fd="int", now="double")
    cpdef void _read_ready_c(self) except *

    @cython.locals(data=bytes, now="double")
    cpdef void _read_ready_py(self) except *

    cdef bint _handle_message(
        self, const unsigned char *header, Py_ssize_t size, double now
    ) except -1

    @cython.locals(param_len="int")
    cdef void _log_malformed(self, const unsigned char *header, Py_ssize_t size) except *

    @cython.locals(
        event_code="unsigned short",
        controller_idx="unsigned short",
        param_len="unsigned short",
        frame_end="unsigned int",
        rssi="short",
        parse_offset="unsigned short",
        address_type="unsigned char",
        address_str=str,
        scanner=BaseHaScanner,
        opcode="unsigned short",
        status="unsigned char",
        key="unsigned long long",
        i="unsigned int",
        adapter=str,
        device=tuple,
    )
    cdef void _process_frame(self, const unsigned char *header, double now) except *

    cdef void _handle_load_conn_param_response(
        self, unsigned char status, unsigned short controller_idx
    ) except *
