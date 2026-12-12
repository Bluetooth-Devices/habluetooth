# Readings carried in the company ID

## A reading that returns to an earlier value (#669)

ThermoPro (TP35x, TP359, TP393), Inkbird and SensorPush sensors put part of the reading in the 16-bit company ID,
so each new reading adds a company ID to the merged manufacturer data. Before
https://github.com/Bluetooth-Devices/habluetooth/pull/669 a reading that came back (21.2 → 21.3 → 21.2) was already
in the merged dict, the scanner reused the dict and the manager dropped the packet as unchanged, so the entity
stayed on the newer value until a reading it had never seen arrived.

Setup: an ESPHome Bluetooth proxy in range of one or more ThermoPro sensors, added to the throwaway Home Assistant;
confirm the `thermopro` discovery flows for them. Check a packet against the entity first:
`hacli.py SCRATCH raw ADDRESS` then `hacli.py SCRATCH states sensor.tp393_xxxx`. For the TP393 the frame is company
ID + payload, temperature the signed int16 at bytes 1-2 in tenths of a degree, humidity byte 3
(`c2 cf 00 2c 02 2c` is 20.7 °C, 44 %).

Flow:

1. Start the watcher in the background:
   `watch_company_id.py SCRATCH AA:BB:CC:DD:EE:FF=sensor.tp393_xxxx > watch.log`, and follow the whole log unfiltered:
   every line is an event, and the health lines (STALE, UNSETTLED, NOTFOUND, ERROR) say when a quiet stretch
   means nothing was compared.
2. Have a person hold the sensor in a hand for a minute, then put it down. Warming walks the temperature through
   new company IDs and cooling walks back through the same ones. Only the low byte of the temperature is in the
   company ID; humidity and battery are in the payload, so a returning temperature with a different humidity is a
   REVISIT, an ordinary value change that main also dispatches. The case the PR fixes is a RETURN: the same
   company ID and the same payload as the last time that ID was seen. Those come once the sensor settles and its
   readings wobble by a tenth of a degree at a steady humidity, usually within 30 minutes.
3. Pass: every settled RETURN line (one not marked unsettled) shows the entity at the packet's value and no MISMATCH
   appears. On a build without the
   fix a RETURN shows the entity still on the previous reading, followed by a MISMATCH 15 s later that only clears
   (RESYNC) when the sensor sends a payload the merged data does not hold yet.

Lessons: the macOS local scanner does not go through the merge, so only a proxy (or a Linux adapter with the mgmt
side channel) shows the bug; Bluetooth diagnostics' `raw_advertisement_data` is the reference because it updates on
every packet, including the ones the manager drops.

Results: https://github.com/Bluetooth-Devices/habluetooth/pull/669#issuecomment-7657602705 (the PR followed 2 exact
returns on a TP393 and a TP359; the 7.2.1 control left the TP393's entity on the previous value for 80 s).
