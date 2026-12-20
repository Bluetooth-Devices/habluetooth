import cython

from .advertisement_tracker cimport AdvertisementTracker
from .auto_scheduler cimport ActiveScanRequest, AutoScanScheduler
from .base_scanner cimport BaseHaScanner
from .models cimport BluetoothServiceInfoBleak

cdef int NO_RSSI_VALUE
cdef int ADV_RSSI_SWITCH_THRESHOLD
cdef double TRACKER_BUFFERING_WOBBLE_SECONDS
cdef double FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS
cdef double _DURABLY_GONE_STALE_FACTOR
cdef int _STRONG_OWNER_STALE_RSSI
cdef double _RSSI_SMOOTHING_FACTOR
cdef int _ADV_RSSI_SWITCH_DEADBAND
cdef double _RESCUE_SCAN_RETRY_SECONDS
cdef double _STALE_ROAM_FACTOR
cdef double _EVENT_DRIVEN_REPEAT_SECONDS
cdef frozenset _EMPTY_DEMOTED
cdef object FILTER_UUIDS
cdef object AdvertisementData
cdef object BLEDevice
cdef bint TYPE_CHECKING
cdef set APPLE_START_BYTES_WANTED

cdef unsigned char APPLE_IBEACON_START_BYTE
cdef unsigned char APPLE_HOMEKIT_START_BYTE
cdef unsigned char APPLE_PROXIMITY_PAIRING_START_BYTE
cdef unsigned char APPLE_HOMEKIT_NOTIFY_START_BYTE
cdef unsigned char APPLE_DEVICE_ID_START_BYTE
cdef unsigned char APPLE_FINDMY_START_BYTE

cdef object APPLE_MFR_ID

cdef bint _manufacturer_data_changed(dict new, dict old, bint same_source)

@cython.locals(uuids=set)
cdef _dispatch_bleak_callback(
    BleakCallback bleak_callback,
    object device,
    object advertisement_data
)

cdef int _EVENT_OLDER
cdef int _EVENT_PARTIAL
cdef int _EVENT_COMPLETE

@cython.locals(service_data=dict, manufacturer_data=dict, complete=bint)
cdef int _event_rank(
    BluetoothServiceInfoBleak service_info,
    dict event_items
)

cdef dict _event_items(BluetoothServiceInfoBleak service_info)

cdef class BleakCallback:

    cdef public object callback
    cdef public dict filters


cdef class BluetoothManager:

    cdef public object _cancel_unavailable_tracking
    cdef public set _background_tasks
    cdef public AdvertisementTracker _advertisement_tracker
    cdef public dict _fallback_intervals
    cdef public dict _intervals
    cdef public dict _unavailable_callbacks
    cdef public dict _connectable_unavailable_callbacks
    cdef public dict _advertisement_callbacks
    cdef public set _bleak_callbacks
    cdef public dict _all_history
    cdef public dict _connectable_history
    cdef public dict _smoothed_rssi
    cdef public dict _demoted_sources
    cdef public dict _event_driven
    cdef public dict _event_driven_registrations
    cdef public dict _event_latest
    cdef public dict _event_latest_sources
    cdef public dict _rescue_triggered
    cdef public dict _name_cache
    cdef public set _non_connectable_scanners
    cdef public set _connectable_scanners
    cdef public dict _adapters
    cdef public dict _sources
    cdef public object _bluetooth_adapters
    cdef public object slot_manager
    cdef public bint _debug
    cdef public bint shutdown
    cdef public object _loop
    cdef public object _adapter_refresh_future
    cdef public object _recovery_lock
    cdef public set _disappeared_callbacks
    cdef public dict _allocations_callbacks
    cdef public object _cancel_allocation_callbacks
    cdef public dict _adapter_sources
    cdef public dict _allocations
    cdef public dict _scanner_registration_callbacks
    cdef public dict _scanner_mode_change_callbacks
    cdef public set _warned_passive_active_scan
    cdef public object _subclass_discover_info
    cdef public bint has_advertising_side_channel
    cdef public dict _side_channel_scanners
    cdef public object _mgmt_ctl
    # _auto_scheduler stays untyped to avoid a typed cdef field that
    # triggers Cython's type-import path during manager init; the hot
    # path casts to AutoScanScheduler via cython.locals on
    # _scanner_adv_received so the call into on_advertisement is still
    # a direct vtable dispatch.
    cdef public object _auto_scheduler

    @cython.locals(
        stale_seconds=double,
        elapsed=double,
        old_rssi=double,
        switch_margin=int,
    )
    cdef bint _prefer_previous_adv_from_different_source(
        self,
        BluetoothServiceInfoBleak old,
        BluetoothServiceInfoBleak new,
        dict smoothed,
        double new_rssi,
        bint record_demotion
    )

    @cython.locals(durably_gone=double)
    cdef bint _stale_challenger_wins(
        self,
        BluetoothServiceInfoBleak old,
        BluetoothServiceInfoBleak new,
        double new_rssi,
        double old_rssi,
        double elapsed,
        double stale_seconds,
        bint record_demotion,
    )

    cdef void _end_rescue_episode(self, str address, bint record_demotion)

    cdef bint _rescue_stale_handoff(
        self,
        BluetoothServiceInfoBleak old,
        BluetoothServiceInfoBleak new,
        double elapsed,
        double stale_seconds,
    )

    @cython.locals(demoted=set)
    cdef void _record_demotion(
        self, str address, str new_source, str old_source
    )

    @cython.locals(scanner=BaseHaScanner)
    cdef bint _is_other_scanning_source(
        self,
        BluetoothServiceInfoBleak old_info,
        str source
    )

    cdef bint _hold_event_repeat(
        self,
        BluetoothServiceInfoBleak old_info,
        BluetoothServiceInfoBleak new_info
    )

    @cython.locals(bleak_callback=BleakCallback, old_rank=int)
    cdef void _async_connectable_event_copy(
        self,
        BluetoothServiceInfoBleak service_info,
        BluetoothServiceInfoBleak old_connectable,
        BluetoothServiceInfoBleak old_info,
        dict latest_event,
        int event_rank,
        dict smoothed,
        double new_rssi
    )

    @cython.locals(
        service_info=BluetoothServiceInfoBleak,
        bleak_callback=BleakCallback,
    )
    cdef void _async_announce_connectable_path(
        self,
        BluetoothServiceInfoBleak owner_info
    )

    cdef bint _should_keep_previous_adv(
        self,
        BluetoothServiceInfoBleak old_info,
        BluetoothServiceInfoBleak new_info,
        dict smoothed,
        double new_rssi,
        bint record_demotion
    )

    @cython.locals(
        cached=str,
        cached_cf=str,
        name_cf=str,
        cached_len=Py_ssize_t,
        name_len=Py_ssize_t,
    )
    cdef void _update_name_cache(self, str address, str name)

    cdef void _handle_name_cache_miss(
        self,
        BluetoothServiceInfoBleak service_info,
        str cached_name,
    )

    @cython.locals(scanner=BaseHaScanner, info=BluetoothServiceInfoBleak)
    cdef void _sync_scanner_names(self, str address, str name)

    cpdef void scanner_adv_received(self, BluetoothServiceInfoBleak service_info)

    @cython.locals(
        old_service_info=BluetoothServiceInfoBleak,
        old_connectable_service_info=BluetoothServiceInfoBleak,
        source=str,
        connectable=bint,
        apple_cstr="const unsigned char *",
        bleak_callback=BleakCallback,
        cached_name=str,
        auto_scheduler=AutoScanScheduler,
        smoothed_bucket=dict,
        prev_smoothed=object,
        prev_double=double,
        new_smoothed=double,
        rssi=int,
        new_event_payload=bint,
        event_repeat=bint,
        latest_event=dict,
        event_rank=int,
        latest_sources=set,
        new_items=dict,
        event_payloads=dict,
    )
    cdef void _scanner_adv_received(self, BluetoothServiceInfoBleak service_info)

    @cython.locals(now=double, cutoff=double, new_items=dict)
    cdef dict _new_event_items(
        self,
        dict last_heard,
        BluetoothServiceInfoBleak service_info,
    )

    cpdef _async_describe_source(self, BluetoothServiceInfoBleak service_info)

    cpdef void _unregister_source_callback(
        self,
        dict callbacks_dict,
        object source,
        object callback,
    ) except *

    cdef void _dispatch_advertisement_callbacks(
        self,
        set callbacks,
        BluetoothServiceInfoBleak service_info,
    ) except *

    cdef void _dispatch_source_callbacks(
        self,
        dict callbacks_dict,
        object source,
        object payload,
        str label,
    ) except *
