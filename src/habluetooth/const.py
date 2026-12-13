"""Constants."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from enum import Enum
from typing import Final

CALLBACK_TYPE = Callable[[], None]

SOURCE_LOCAL: Final = "local"

START_TIMEOUT = 15
STOP_TIMEOUT = 5

# The maximum time between advertisements for a device to be considered
# stale when the advertisement tracker cannot determine the interval.
#
# We have to set this quite high as we don't know
# when devices fall out of the ESPHome device (and other non-local scanners)'s
# stack like we do with BlueZ so its safer to assume its available
# since if it does go out of range and it is in range
# of another device the timeout is much shorter and it will
# switch over to using that adapter anyways.
#
FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS: Final = 60 * 15

# The maximum time between advertisements for a device to be considered
# stale when the advertisement tracker can determine the interval for
# connectable devices.
#
# BlueZ uses 180 seconds by default but we give it a bit more time
# to account for the esp32's bluetooth stack being a bit slower
# than BlueZ's.
CONNECTABLE_FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS: Final = 195

# When a different scanner's advertisement arrives after the owner's last
# advertisement is stale, the owner is handed off immediately only if the
# challenger is comparable-or-stronger (within ADV_RSSI_SWITCH_THRESHOLD of
# the owner). A materially weaker scanner must wait until the owner has been
# silent for stale_seconds * this factor (capped at
# FALLBACK_MAXIMUM_STALE_ADVERTISEMENT_SECONDS) before it can take over. This
# stops a far weaker proxy from stealing ownership on a single missed
# interval and surfacing a stale capture for scan-response-only sensors
# (e.g. Govee H5074) seen by many active proxies, while still letting a
# device that genuinely moved into weak-only coverage hand off.
DURABLY_GONE_STALE_FACTOR: Final = 2.5

# How many stale windows must elapse before the roaming rule (a
# comparable-or-stronger challenger of a weak owner) may take a stale
# device. Scanners duty-cycle their scan windows, so "the owner missed
# an advertisement" is a per-scanner reception lottery, not evidence
# the device moved; on a stationary network the first missed interval
# routinely parks ownership on a weak scanner that the strong owner
# then reclaims on the RSSI path, churning ownership with no data
# benefit. Requiring one and a half stale windows means the owner must
# effectively miss two reception opportunities before a roam, while a
# genuinely departed device still roams well before the durably-gone
# backstop (must stay below DURABLY_GONE_STALE_FACTOR or the roaming
# rule can never fire).
STALE_ROAM_FACTOR: Final = 1.5

# For an address registered as event-driven, a payload already heard from the
# address within this window is a repeat (often a copy another scanner
# delivered late), so it cannot take the device over from its current scanner.
EVENT_DRIVEN_REPEAT_SECONDS: Final = 10.0

# An owner whose last advertisement was at least this strong is treated as
# close/stationary: a brief reception gap is almost certainly RF/scan-response
# jitter rather than the device leaving, so a merely-comparable challenger
# (not ADV_RSSI_SWITCH_THRESHOLD stronger) must wait for durable absence
# before stealing ownership, instead of flapping the device on a single
# missed interval. A weaker owner keeps the normal comparable-on-stale
# handoff. Above the -100 owners used in the stale tests so they are
# unaffected, and below typical close-proxy readings.
STRONG_OWNER_STALE_RSSI: Final = -70

# Smoothing factor (EWMA alpha) for the per-(address, source) advertisement
# RSSI used to choose a device's owning scanner. Ownership switches on the
# smoothed value rather than a single sample, so a stationary device whose
# RSSI to a fixed proxy fades by multipath does not flap between proxies on
# momentary spikes; a genuine move still crosses once the average shifts.
# Smaller = steadier but slower to follow a real move. At 0.3 a single spike
# moves the smoothed value ~30% of the gap, so even a 30 dB spike shifts it
# under the 16 dB switch threshold.
RSSI_SMOOTHING_FACTOR: Final = 0.3


# We must recover before we hit the 180s mark
# where the device is removed from the stack
# or the devices will go unavailable. Since
# we only check every 30s, we need this number
# to be
# 180s Time when device is removed from stack
# - 30s check interval
# - 30s scanner restart time * 2
#
SCANNER_WATCHDOG_TIMEOUT: Final = 90
# How often to check if the scanner has reached
# the SCANNER_WATCHDOG_TIMEOUT without seeing anything
SCANNER_WATCHDOG_INTERVAL: Final = timedelta(seconds=30)

# Most company IDs kept in a device's merged manufacturer data; the least
# recently seen is dropped first.
MAX_MERGED_MANUFACTURER_IDS: Final = 16

# For scanners that send raw advertisements, merged service UUIDs, service data
# and company IDs are rebuilt this often from what was seen since the last
# rebuild, so a key not seen for between one and two intervals is dropped.
MERGED_ADVERTISEMENT_DATA_ROTATE_SECONDS: Final = 1800

# Bound for disconnecting a removed scanner's clients; a proxy that is gone
# may never answer, and a pending task would strongly reference the client.
CLIENT_DISCONNECT_TIMEOUT: Final = 10.0


UNAVAILABLE_TRACK_SECONDS: Final = 60 * 5


# AUTO scanning mode: each scanner gets its first sweep
# AUTO_INITIAL_SWEEP_DELAY after joining, then every
# AUTO_REDISCOVERY_INTERVAL, serialized across scanners.
AUTO_INITIAL_SWEEP_DELAY: Final = 60 * 4
AUTO_REDISCOVERY_INTERVAL: Final = 60 * 60 * 12
AUTO_REDISCOVERY_SWEEP_DURATION: Final = 15.0

# Per-callback scan_duration is clamped into this range. The floor
# matches the validation in async_register_active_scan; the ceiling is
# the longest single ACTIVE flip we'll ever do for one device tick.
AUTO_WINDOW_MIN_DURATION: Final = 5.0
AUTO_WINDOW_MAX_DURATION: Final = 35.0

# Per-device entries due within AUTO_COALESCE_LOOKAHEAD of now are
# pulled into the current window so staggered registrations sync up
# instead of triggering back-to-back active flips. Must exceed
# AUTO_WINDOW_MAX_DURATION so a window can never outlive its
# lookahead; the slop absorbs loop.time drift between bucket
# collection and window open under a blocked event loop.
AUTO_COALESCE_LOOKAHEAD_SLOP: Final = 5.0
AUTO_COALESCE_LOOKAHEAD: Final = AUTO_WINDOW_MAX_DURATION + AUTO_COALESCE_LOOKAHEAD_SLOP

# Minimum values accepted by async_register_active_scan. Anything
# shorter would just churn the radio without giving the device time to
# respond on its scan response.
MIN_ACTIVE_SCAN_INTERVAL: Final = 60.0
MIN_ACTIVE_SCAN_DURATION: Final = 5.0

# Defaults used by async_register_active_scan when the caller does
# not specify a cadence. One 10s active window every 5 minutes per
# device covers the typical temperature/humidity/battery sensor case
# without burning the proxy's radio or the sensor's battery; an
# integration that genuinely needs faster updates can pass a smaller
# scan_interval explicitly.
DEFAULT_ACTIVE_SCAN_INTERVAL: Final = 300.0
DEFAULT_ACTIVE_SCAN_DURATION: Final = 10.0

# Default duration for an on-demand sweep triggered by
# BluetoothManager.async_request_active_scan (HA config-flow discovery).
# 10s gives every device on the bus a chance to advertise during the
# window without holding the caller too long.
DEFAULT_ON_DEMAND_SWEEP_DURATION: Final = 10.0

# How long a rescue-scan episode waits for its triggered active window
# before re-triggering (issue #591). A stale handoff for a device that
# needs active scans is deferred until the owner (and the challenger)
# have had an active window; if none materialized within this long
# (scanner busy, dispatch lost, window declined), the next arbitration
# restarts the episode and re-triggers, so retries are spaced by this
# interval. Long enough for a slow window dispatch to land, short
# enough that the durably-gone backstop is not the only recovery.
RESCUE_SCAN_RETRY_SECONDS: Final = 30.0

# How long a rescue active window must have been running before a
# capture from the scanning side is trusted as an active capture.
# Once the radio has been actively scanning this long, an incoming
# advertisement cannot be a delayed passive capture that is still
# missing its scan response, so the deferred handoff can proceed
# without waiting for the full window to close. Every accept time
# (including "already ACTIVE and scanning" coverage) sits this far
# after coverage was confirmed, which doubles as a grace window: the
# owner always gets one chance to re-hear the device and invalidate
# the episode before any handoff, so a single missed advertising
# interval can never flap ownership. Derived from
# AUTO_WINDOW_MIN_DURATION so it can never exceed a window's length.
RESCUE_SCAN_ACCEPT_SECONDS: Final = AUTO_WINDOW_MIN_DURATION


FAILED_ADAPTER_MAC = "00:00:00:00:00:00"


ADV_RSSI_SWITCH_THRESHOLD: Final = 16
# The switch threshold for the rssi value
# to switch to a different adapter for advertisements
# Note that this does not affect the connection
# selection that uses RSSI_SWITCH_THRESHOLD from
# bleak_retry_connector

# Extra margin, on top of ADV_RSSI_SWITCH_THRESHOLD, that a challenger must beat
# the current owner by to RECLAIM ownership it was just demoted from, on the
# active RSSI path (both scanners reporting). This is asymmetric hysteresis:
# smoothing removes single-sample noise, but a heavily-multipathed stationary
# device whose smoothed RSSI to two proxies genuinely straddles the 16 dB line
# still oscillates, because each leg of the A->B->A ping-pong only needs 16 dB.
# Charging 16 + deadband only to the source that was just demoted widens the
# band its smoothed signal must swing back through to reclaim, killing that
# residual ping-pong, while a genuine one-way move (never the demoted source)
# still hands off at the plain 16 dB threshold and is not slowed. The stale-path
# "comparable" handoff deliberately does not use this; a silent owner should
# still be easy to replace.
ADV_RSSI_SWITCH_DEADBAND: Final = 6


# Connection parameter constants (units of 1.25ms for intervals)
# Fast connection parameters for initial connection and service discovery
FAST_MIN_CONN_INTERVAL: Final = 0x06  # 6 * 1.25ms = 7.5ms (BLE minimum)
FAST_MAX_CONN_INTERVAL: Final = 0x06  # 6 * 1.25ms = 7.5ms
FAST_CONN_LATENCY: Final = 0  # No latency for fast response
FAST_CONN_TIMEOUT: Final = 1000  # 1000 * 10ms = 10s

# Medium connection parameters for standard operation
# Balanced for stability with WiFi-based BLE proxies
MEDIUM_MIN_CONN_INTERVAL: Final = 0x07  # 7 * 1.25ms = 8.75ms
MEDIUM_MAX_CONN_INTERVAL: Final = 0x09  # 9 * 1.25ms = 11.25ms
MEDIUM_CONN_LATENCY: Final = 0  # No latency
MEDIUM_CONN_TIMEOUT: Final = 800  # 800 * 10ms = 8s

# FLAGS AD values a passive scan matches. Passive scanning, over BlueZ D-Bus
# or a mgmt advertisement monitor, only reports advertisements matching a
# pattern, and a monitor holds at most 16. Values seen in the wild:
# Bluetooth-Devices/habluetooth#31 (0x02) and #615.
PASSIVE_SCAN_FLAGS: Final = (0x02, 0x04, 0x05, 0x06, 0x18, 0x1A)

# Bluetooth address types
BDADDR_BREDR: Final = 0x00
BDADDR_LE_PUBLIC: Final = 0x01
BDADDR_LE_RANDOM: Final = 0x02


class ConnectParams(Enum):
    """Connection parameter presets."""

    FAST = "fast"
    MEDIUM = "medium"
