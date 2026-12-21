# Changelog

## v10.0.1 (2026-12-21)

### Bug fixes


- Announce the first connectable path behind a non-connectable owner ([`f3b7d45`](https://github.com/Bluetooth-Devices/habluetooth/commit/f3b7d45444a20f17037c234c8c4694b734f4a3fa))


## v10.0.0 (2026-12-20)

### Features


- Report an adapter that moved to a new name after a reset ([`5679b2a`](https://github.com/Bluetooth-Devices/habluetooth/commit/5679b2ad83056a58906f259380cbe364b7ff8e82))


## v9.0.0 (2026-12-14)

### Bug fixes


- Drop merged advertisement keys a raw device stopped sending ([`0b09397`](https://github.com/Bluetooth-Devices/habluetooth/commit/0b09397b932c7d4e75330b7b964fc4e020d63a04))


## v8.1.3 (2026-12-14)

### Bug fixes


- Let a renamed device name replace a stale longer one ([`6f51a71`](https://github.com/Bluetooth-Devices/habluetooth/commit/6f51a71940fdf107e227ac9c7ee4db388dcc752b))


## v8.1.2 (2026-12-14)

### Bug fixes


- Drain the bluez mgmt socket fully on each read ([`f9cd7a5`](https://github.com/Bluetooth-Devices/habluetooth/commit/f9cd7a5ae2d139b07ba11bd8e2843da45a9621f5))


## v8.1.1 (2026-12-13)

### Bug fixes


- Release the bluez d-bus connection right after a drop ([`86172b8`](https://github.com/Bluetooth-Devices/habluetooth/commit/86172b88090120411ae8f8214a2479a7c89b8284))


- Treat enomem on load conn params as applied ([`3dd6bfe`](https://github.com/Bluetooth-Devices/habluetooth/commit/3dd6bfe642ceca26bab6f5e0afcc60c0aa41a15e))


- Give the mgmt passive monitor the flags patterns ([`bf624f5`](https://github.com/Bluetooth-Devices/habluetooth/commit/bf624f5b02f0e8d74d4a4112c55ab1f2a2bb98fe))


- Keep the le address type of mgmt advertisements ([`7cf7e70`](https://github.com/Bluetooth-Devices/habluetooth/commit/7cf7e7065e57f80befeda3ca4e27a67252cd7576))


- Start the next mgmt discovery window when the kernel ends one ([`2ed5a37`](https://github.com/Bluetooth-Devices/habluetooth/commit/2ed5a372ba955171292b6f39b5f7f64d073426f9))


- Release the bluez d-bus connection after an unexpected disconnect ([`509d920`](https://github.com/Bluetooth-Devices/habluetooth/commit/509d92080f909ff31cec9b7c6b8617b6b4701773))


## v8.1.0 (2026-12-13)

### Features


- Support bleak 3.1.0 ([`cd5bd1d`](https://github.com/Bluetooth-Devices/habluetooth/commit/cd5bd1de259fa32ff93b74f2ba10b3f545e84293))


### Bug fixes


- Keep passive or_patterns on scanners rebuilt during an active window ([`e21c782`](https://github.com/Bluetooth-Devices/habluetooth/commit/e21c782319817c97ce94df3843c6d299b80a74ab))


## v8.0.0 (2026-12-12)

### Bug fixes


- Keep merged manufacturer data newest last and bounded ([`2531f61`](https://github.com/Bluetooth-Devices/habluetooth/commit/2531f6162acd7067046cccfe56dae35570b03fa8))


### Testing


- Benchmark complex advertisements with a realistic number of company ids ([`edea829`](https://github.com/Bluetooth-Devices/habluetooth/commit/edea8299b5d27204a2a23c59afd3d476b9fb3344))


## v7.3.0 (2026-12-10)

### Features


- Include apple proximity pairing packets in wanted adverts ([`e051003`](https://github.com/Bluetooth-Devices/habluetooth/commit/e0510034addda3e8cd2c32114eac9246c308a66a))


## v7.2.2 (2026-11-30)

### Bug fixes


- Only report missing capabilities when mgmt returns permission denied ([`8502893`](https://github.com/Bluetooth-Devices/habluetooth/commit/850289376fd8621543d40ab5d283bc6739f8e6ea))


## v7.2.1 (2026-11-27)

### Bug fixes


- Keep newer event-driven data when another scanner repeats an older payload ([`786bea5`](https://github.com/Bluetooth-Devices/habluetooth/commit/786bea55bb91eb5306733d866420589c0430745a))


## v7.2.0 (2026-11-26)

### Features


- Take new payloads of event-driven devices from any scanner ([`898e8d2`](https://github.com/Bluetooth-Devices/habluetooth/commit/898e8d20977eaf1303bde9906c95675be2b76c46))


## v7.1.3 (2026-11-16)

### Bug fixes


- Only warn about missing bluetooth management permissions when an adapter exists ([`2ccc43e`](https://github.com/Bluetooth-Devices/habluetooth/commit/2ccc43eaffcb45530e252d4463c3ffd5fd257bf3))


## v7.1.2 (2026-09-22)

### Bug fixes


- Upload only the sdist from the release job ([`9a92a9f`](https://github.com/Bluetooth-Devices/habluetooth/commit/9a92a9f9e481a03ea9e14f557e3016ca16ab0e8e))


## v7.1.1 (2026-09-22)

### Bug fixes


- Build pure python distributions in the release job ([`b722453`](https://github.com/Bluetooth-Devices/habluetooth/commit/b7224536b399762db45daba1c4f6bde627856171))


## v7.1.0 (2026-09-22)

### Features


- Add per address advertisement callbacks that fire for every packet ([`6b0e4d8`](https://github.com/Bluetooth-Devices/habluetooth/commit/6b0e4d8775837a190b13d426a742b6e56a26557c))


## v7.0.0 (2026-09-09)

### Bug fixes


- Keep the device record when clearing advertisement history ([`1aeec36`](https://github.com/Bluetooth-Devices/habluetooth/commit/1aeec36a84e7399a38f8094e237f50ed030ad3f3))


## v6.26.11 (2026-08-30)

### Bug fixes


- Disconnect clients when their scanner is unregistered ([`bbe4fa1`](https://github.com/Bluetooth-Devices/habluetooth/commit/bbe4fa18dcef43ca5ccf33bd88b96e3a7d4f0935))


## v6.26.10 (2026-08-30)

### Bug fixes


- Only fall back to passive when the adapter supports it ([`a913449`](https://github.com/Bluetooth-Devices/habluetooth/commit/a913449f1d0eb258f8b49b8dfa7ebfeb81e2bb94))


## v6.26.9 (2026-08-30)

### Bug fixes


- Restore discoveries after an active window flip ([`8fab61c`](https://github.com/Bluetooth-Devices/habluetooth/commit/8fab61c39ea81e24b70023b760b4de6dcb01c89c))


- Say when a device is in history but cached by no scanner ([`c741414`](https://github.com/Bluetooth-Devices/habluetooth/commit/c741414edb6d0d899481ebf7d18c890b9444736b))


- Passive scanning misses devices whose flags are not general discoverable ([`c960fac`](https://github.com/Bluetooth-Devices/habluetooth/commit/c960facefbdd512d8164b4910a7f20f968db9d73))


## v6.26.8 (2026-08-30)

### Bug fixes


- Build with cython 3.3.0 by reconciling annotations with the pxd declarations ([`b7ea8cb`](https://github.com/Bluetooth-Devices/habluetooth/commit/b7ea8cbd383182e8cad6617201a148b4e257a1bb))


### Build system


- Pin cython below 3.3 ([`f099c61`](https://github.com/Bluetooth-Devices/habluetooth/commit/f099c619b38c386a913dcaf59df86fd9a45bd9ba))


## v6.26.7 (2026-08-19)

### Bug fixes


- Notify allocation callbacks when a scanner is unregistered ([`450450a`](https://github.com/Bluetooth-Devices/habluetooth/commit/450450a65c819ad1d0f7d2059a25fb921c2f74ba))


## v6.26.6 (2026-08-18)

### Bug fixes


- Decode mgmt rssi byte 0x80 as signed int8 -128 ([`adbc852`](https://github.com/Bluetooth-Devices/habluetooth/commit/adbc852b8de300500c7122f7cbf51708e6f9ea51))


## v6.26.5 (2026-07-04)

### Bug fixes


- Require one and a half stale windows before a roam handoff ([`d495968`](https://github.com/Bluetooth-Devices/habluetooth/commit/d4959685247283b52201f24d36ad896c9bec521a))


## v6.26.4 (2026-07-04)

### Bug fixes


- Damp stale handoffs per device class and give rescues an accept grace ([`65d3bb5`](https://github.com/Bluetooth-Devices/habluetooth/commit/65d3bb593352505e9352e731652e96dd256bef15))


## v6.26.3 (2026-07-04)

### Bug fixes


- Replace the paused owner hold with rescue active scans ([`c443fba`](https://github.com/Bluetooth-Devices/habluetooth/commit/c443fba16eb12ae1d89c5d2b4b72641090e90520))


## v6.26.2 (2026-07-01)

### Bug fixes


- Keep a device on its owner while the owner is paused for a connection ([`0de6a60`](https://github.com/Bluetooth-Devices/habluetooth/commit/0de6a60d992cb41e178682af19dc2294aa4aee8e))


## v6.26.1 (2026-07-01)

### Bug fixes


- Damp owner reclaim across all recent owners, not just the last ([`d54cec1`](https://github.com/Bluetooth-Devices/habluetooth/commit/d54cec1d2d7a56a2dbf18d9efe5aa131f74061d4))


## v6.26.0 (2026-06-25)

### Features


- Bond on connect, encrypt bonded reconnects, and auto-confirm just works pairing ([`4d42391`](https://github.com/Bluetooth-Devices/habluetooth/commit/4d42391ee00f02da417b2893a0b7f96c65ae6852))


### Documentation


- Correct the stale att transport docstring and note the bond list limitation ([`4c2a97f`](https://github.com/Bluetooth-Devices/habluetooth/commit/4c2a97fb51b5d4abfa8a25131812eced3603c9ae))


## v6.25.1 (2026-06-25)

### Bug fixes


- Don't fold missing rssi into the smoothed average ([`de0836e`](https://github.com/Bluetooth-Devices/habluetooth/commit/de0836eff87b849fc265b773be48b382c28d164a))


## v6.25.0 (2026-06-25)

### Features


- Add asymmetric rssi switch hysteresis to stop reclaim flapping ([`cc183ec`](https://github.com/Bluetooth-Devices/habluetooth/commit/cc183ecafb1631919a6a206453c281c9ca7e97e4))


## v6.24.0 (2026-06-24)

### Features


- Smooth per-source rssi for advertisement owner selection ([`82d53cc`](https://github.com/Bluetooth-Devices/habluetooth/commit/82d53ccfd87a4aefca3070b07f07acd81ebede2c))


## v6.23.1 (2026-06-24)

### Bug fixes


- Drop the notify handler when the stop_notify cccd write fails ([`a71b47a`](https://github.com/Bluetooth-Devices/habluetooth/commit/a71b47aba72a39520af33d890d306028d8510b20))


- Keep a strong owner against a comparable scanner on stale ([`26be118`](https://github.com/Bluetooth-Devices/habluetooth/commit/26be1189bdbc0bf2c7f0c6b152ab80388df1d90f))


## v6.23.0 (2026-06-24)

### Bug fixes


- Stop the mgmt scanner watchdog from resurrecting a stopped scanner ([`8f9e038`](https://github.com/Bluetooth-Devices/habluetooth/commit/8f9e038c6b6c56f69d32eba5355ba7949f84f8d9))


### Features


- Escalate l2cap security on demand to match bluetoothd ([`bd8cd6b`](https://github.com/Bluetooth-Devices/habluetooth/commit/bd8cd6b1a7eed432610086c998164bc173e2849c))


### Refactoring


- Dedupe mgmt command result checks in the bluez channel ([`24e6513`](https://github.com/Bluetooth-Devices/habluetooth/commit/24e6513585999badedefe534d14417cf401290ab))


## v6.22.0 (2026-06-24)

### Features


- Fall back to bleak when l2cap sockets are not permitted ([`58dcd60`](https://github.com/Bluetooth-Devices/habluetooth/commit/58dcd608a53551a6a3039a039a808a912d2303ea))


### Documentation


- Add home assistant integration guide for the mgmt scanner ([`a90a8d0`](https://github.com/Bluetooth-Devices/habluetooth/commit/a90a8d0f4164a220e98733c44ef15d21e5d5d13f))


## v6.21.0 (2026-06-24)

### Features


- Add mgmt passkey and confirmation pairing replies ([`84531ac`](https://github.com/Bluetooth-Devices/habluetooth/commit/84531acebac9378ec4447f559c9dd4d6676ab6f3))


## v6.20.0 (2026-06-24)

### Features


- Add bond key serialization and persistence hooks ([`f8a885d`](https://github.com/Bluetooth-Devices/habluetooth/commit/f8a885dedaac4533367d45a4614114c3a810b0db))


## v6.19.1 (2026-06-24)

### Bug fixes


- Require durable staleness before a weaker scanner takes ownership ([`e35842e`](https://github.com/Bluetooth-Devices/habluetooth/commit/e35842e10560aa046ad7933ea0dfd7b469164499))


## v6.19.0 (2026-06-24)

### Features


- Wire mgmt pairing and bond restore into the gatt client ([`9f81fff`](https://github.com/Bluetooth-Devices/habluetooth/commit/9f81fffdd91e2c523333802c8aacb8f11f496689))


### Testing


- Cover cross-source advertisement arbitration ([`b675c51`](https://github.com/Bluetooth-Devices/habluetooth/commit/b675c51e9e16f8a58057697bd2287a71d4e4e786))


## v6.18.0 (2026-06-24)

### Features


- Warn when active scan is requested with a passive-only scanner ([`557d5c9`](https://github.com/Bluetooth-Devices/habluetooth/commit/557d5c9ae2388adc745151c354241d5ed694df16))


## v6.17.0 (2026-06-24)

### Features


- Capture new long term key and auth failed mgmt events ([`70eb674`](https://github.com/Bluetooth-Devices/habluetooth/commit/70eb67406d46d2dc6e19b7a2d66eabe5982ea851))


## v6.16.0 (2026-06-24)

### Features


- Add mgmt load long term keys for bond restore ([`b108fb9`](https://github.com/Bluetooth-Devices/habluetooth/commit/b108fb914e6b1d00a312d2b9f9b43820af4e3383))


- Add last active window timing to diagnostics ([`b4c4769`](https://github.com/Bluetooth-Devices/habluetooth/commit/b4c47696d2b59b85edc443a5280c80e707b507b6))


## v6.15.0 (2026-06-23)

### Features


- Add mgmt pair, unpair, and disconnect commands ([`ff963bf`](https://github.com/Bluetooth-Devices/habluetooth/commit/ff963bff2e06067a11344e2ab7e1525b99f3a8d5))


## v6.14.0 (2026-06-23)

### Features


- Add mgmt-based local scanner and factory ([`2d83455`](https://github.com/Bluetooth-Devices/habluetooth/commit/2d83455c2b5c5253157539a786565a3b009e208f))


## v6.13.0 (2026-06-23)

### Features


- Raise the maximum auto active scan window to 35s ([`eb05581`](https://github.com/Bluetooth-Devices/habluetooth/commit/eb05581216a5e6e2f334885aed0d11d3af48f0e6))


## v6.12.0 (2026-06-23)

### Features


- Add l2cap gatt client backend ([`f660749`](https://github.com/Bluetooth-Devices/habluetooth/commit/f660749b3117c08a91c4b1759de537241891d261))


## v6.11.0 (2026-06-23)

### Features


- Add l2cap att socket transport ([`2432667`](https://github.com/Bluetooth-Devices/habluetooth/commit/24326672059b69650e8cb7b722c50c91fa69502e))


## v6.10.0 (2026-06-23)

### Features


- Add att/gatt protocol codec ([`040e999`](https://github.com/Bluetooth-Devices/habluetooth/commit/040e999eed8f3361ee7b742c6c7c84917b4e7c91))


### Refactoring


- Move raw bluez advertisement adaptation into the bluez channel ([`08dadb9`](https://github.com/Bluetooth-Devices/habluetooth/commit/08dadb9ddcb5558f9547d20e0fd58524f94dfe98))


## v6.9.0 (2026-06-22)

### Features


- Add mgmt discovery commands to bluez channel ([`d352cbf`](https://github.com/Bluetooth-Devices/habluetooth/commit/d352cbf928cfea3e28bc51212efa6f971e372ebe))


### Testing


- Implement default_adapter on fakebluetoothadapters ([`def01e0`](https://github.com/Bluetooth-Devices/habluetooth/commit/def01e0a81cac030816dfc7a55289f6831f85cf0))


- Benchmark connecting-fallback resolution path ([`ac56ebe`](https://github.com/Bluetooth-Devices/habluetooth/commit/ac56ebe641bfab0b6e7ea5528b18afb7785b3ac2))


- Cover wrapper connect/param edge branches ([`48ca1ec`](https://github.com/Bluetooth-Devices/habluetooth/commit/48ca1ece7e9b39fba0c4671bc79ee4c6063806f0))


### Refactoring


- Split scanner into scanner_bleak with import shim ([`24d6ef3`](https://github.com/Bluetooth-Devices/habluetooth/commit/24d6ef3ac74bbedb338d4bbea98aeea0e5d7203c))


## v6.8.3 (2026-06-07)

### Bug fixes


- Promote non-connectable advertisement when a registered connectable path exists ([`59171a8`](https://github.com/Bluetooth-Devices/habluetooth/commit/59171a89b18e7855c1b038e9d951a5975b003204))


### Testing


- Cover manager.py error-handling and edge branches ([`30cd335`](https://github.com/Bluetooth-Devices/habluetooth/commit/30cd335f13e9f1964f869da682bc8899b8bf23cf))


## v6.8.2 (2026-06-07)

### Bug fixes


- Register scanner detection callback on start, not init ([`3924b4c`](https://github.com/Bluetooth-Devices/habluetooth/commit/3924b4cc0b352ac1af23045fdb2f20ec023e3888))


### Testing


- Benchmark auto-scheduler on_advertisement ingestion path ([`8232243`](https://github.com/Bluetooth-Devices/habluetooth/commit/82322437ad58427d14c6842338bf3369b0075faf))


- Cover untested hableakclientwrapper public methods ([`ec71cd4`](https://github.com/Bluetooth-Devices/habluetooth/commit/ec71cd4f90af8be11142752094de130ff59fb527))


## v6.8.1 (2026-06-01)

### Bug fixes


- Show scanner name in reachability diagnostics via line ([`632e840`](https://github.com/Bluetooth-Devices/habluetooth/commit/632e84038f90610b4235f06b481ca22b68ee0893))


## v6.8.0 (2026-05-29)

### Features


- Add async_address_reachability_diagnostics for unreachable devices ([`2429ce8`](https://github.com/Bluetooth-Devices/habluetooth/commit/2429ce8ea7caa62652363decad115511a63b7eeb))


## v6.7.9 (2026-05-27)

### Performance improvements


- Per-worker owned-due-at view for o(owned) wakes ([`d50defb`](https://github.com/Bluetooth-Devices/habluetooth/commit/d50defb3dfc4563373b8beb8d38b0d14ce911644))


## v6.7.8 (2026-05-27)

### Bug fixes


- Propagate refresh errors to concurrent adapter refresh waiters ([`ba75c66`](https://github.com/Bluetooth-Devices/habluetooth/commit/ba75c6645326babfa42443c3ebc34fe0760ee3c1))


## v6.7.7 (2026-05-26)

### Performance improvements


- Materialize discovered_addresses once per cycle in _async_check_unavailable ([`e29434e`](https://github.com/Bluetooth-Devices/habluetooth/commit/e29434e1f363b08f200c9b4daf9deb9a676c732c))


## v6.7.6 (2026-05-26)

### Bug fixes


- Make scanner unregister idempotent ([`44722dd`](https://github.com/Bluetooth-Devices/habluetooth/commit/44722dd276c3054e8bb1cb87ddb67b9d4b2716f3))


### Testing


- Benchmarks for auto_scheduler per-worker owned-needs (#506) ([`5d4b90c`](https://github.com/Bluetooth-Devices/habluetooth/commit/5d4b90c16cab38047381800d90c88ea31df34fff))


## v6.7.5 (2026-05-26)

### Bug fixes


- Correct class name in _discovered_device_timestamps deprecation warning ([`ba8632d`](https://github.com/Bluetooth-Devices/habluetooth/commit/ba8632d21938d5fac8f902f0991fbec3bbabea2b))


### Testing


- Benchmarks for _async_check_unavailable (issue #505) ([`baff661`](https://github.com/Bluetooth-Devices/habluetooth/commit/baff66138f06229979d7f4ea563fdfa43e2f886d))


## v6.7.4 (2026-05-25)

### Bug fixes


- Report passive or active for local scanner current_mode under auto ([`e2bd7c4`](https://github.com/Bluetooth-Devices/habluetooth/commit/e2bd7c429661fd94657aee4980d3c63ee554a88a))


## v6.7.3 (2026-05-25)

### Bug fixes


- Bluez backend construction under bleak 3.x ([`05e2ff7`](https://github.com/Bluetooth-Devices/habluetooth/commit/05e2ff7f8ab5ed47bfb27984162009bf765bf14f))


## v6.7.2 (2026-05-24)

### Bug fixes


- Fast-return when on-demand sweep dispatches nothing ([`2f7316d`](https://github.com/Bluetooth-Devices/habluetooth/commit/2f7316d0b1d43052c255cb8429f9bc8ea8f9ea4b))


## v6.7.1 (2026-05-24)

### Bug fixes


- Address late review comments on async_request_active_scan ([`5ddc407`](https://github.com/Bluetooth-Devices/habluetooth/commit/5ddc40766b2be02999984b029edca2c3b82dcdc3))


- Coalesce near-future due entries into the current window ([`e556e32`](https://github.com/Bluetooth-Devices/habluetooth/commit/e556e32511ca041938f1ad6e152c5fd7bc8de52e))


## v6.7.0 (2026-05-23)

### Features


- Expose async_request_active_scan for on-demand discovery ([`96d9153`](https://github.com/Bluetooth-Devices/habluetooth/commit/96d9153ec47bcb3161b3f57d01758be2bf84a951))


## v6.6.1 (2026-05-23)

### Bug fixes


- Shorten initial sweep delay from 10m to 4m ([`0b24ff7`](https://github.com/Bluetooth-Devices/habluetooth/commit/0b24ff7fa1577ed0c29b4d91734257cd5d45d9dd))


## v6.6.0 (2026-05-23)

### Features


- Expose diagnostics for sweeps, windows, and watched devices ([`6a6e084`](https://github.com/Bluetooth-Devices/habluetooth/commit/6a6e08492954e7b624e435fb3cda96921b11f9a2))


## v6.5.0 (2026-05-23)

### Features


- Route active-window scans around a connecting scanner ([`2d1471d`](https://github.com/Bluetooth-Devices/habluetooth/commit/2d1471d297a395a44131495697df3d40ea12aa0f))


## v6.4.0 (2026-05-23)

### Features


- Log mgmt side channel state when watchdog fires ([`edad0e7`](https://github.com/Bluetooth-Devices/habluetooth/commit/edad0e7a35a5f2b6b21a3bd370f1fc7515df3e0c))


### Testing


- Collapse repeated detection-recorder closures into a helper ([`3f18867`](https://github.com/Bluetooth-Devices/habluetooth/commit/3f18867114ee927e6fff57e7c0771302aa1d0762))


- Extract injectableremotescanner base shared across test files ([`12f312d`](https://github.com/Bluetooth-Devices/habluetooth/commit/12f312d47c272c1695c25f3df3ce108a28c449af))


## v6.3.1 (2026-05-23)

### Bug fixes


- Narrow deserialize exception so shape mismatches don't hide bugs ([`89197d6`](https://github.com/Bluetooth-Devices/habluetooth/commit/89197d69bef50ea4b082900c5647a9ba65e39e80))


### Refactoring


- Extract _should_keep_previous_adv from hot path ([`c4c862f`](https://github.com/Bluetooth-Devices/habluetooth/commit/c4c862f39154f3d2fb79a0438bcecffcce9942de))


- Dedup source-keyed callback register/dispatch trios ([`d8df7b3`](https://github.com/Bluetooth-Devices/habluetooth/commit/d8df7b3fe6355833bfcfed98008b273cea25cbac))


### Testing


- Factor inline mockbleakscanner classes into a shared base ([`6c590d6`](https://github.com/Bluetooth-Devices/habluetooth/commit/6c590d6d0efcc2e6c36135d8200afc5c06371e01))


- Cover the lines codecov flagged on the auto-scan-mode merge ([`a561579`](https://github.com/Bluetooth-Devices/habluetooth/commit/a561579c4ed0fa630b447241e9ecf8adfafbd688))


## v6.3.0 (2026-05-22)

### Features


- Add auto scanning mode with on-demand active windows ([`89c374e`](https://github.com/Bluetooth-Devices/habluetooth/commit/89c374eda9f95f228e3b72d68988e514aa9a97ef))


### Testing


- Cover scanner.py error-path branches ([`4f870d5`](https://github.com/Bluetooth-Devices/habluetooth/commit/4f870d538e95a0039c0959d04a99a9b8f555096f))


- Bump pytest-timeout to 60s for benchmark suite ([`4abde2e`](https://github.com/Bluetooth-Devices/habluetooth/commit/4abde2e6214ea6562002eb6825b7357f7811185c))


- Add pytest-timeout with 5s default timeout ([`3d52e76`](https://github.com/Bluetooth-Devices/habluetooth/commit/3d52e76c118eb0a764341299d902dbe099eab235))


## v6.2.1 (2026-05-22)

### Bug fixes


- Scope cp314 wheel build to non free threaded abi ([`84162aa`](https://github.com/Bluetooth-Devices/habluetooth/commit/84162aa94b61cab70bdebec4dcbf1d0fd0204884))


## v6.2.0 (2026-05-22)

### Bug fixes


- Use release-bot app token so psr push bypasses main ruleset ([`4595999`](https://github.com/Bluetooth-Devices/habluetooth/commit/4595999cf92d51dfe21797dde2e2e4cd27f09246))


- Unify connect cleanup + phase 2 lifecycle audit findings (#340) ([`6578751`](https://github.com/Bluetooth-Devices/habluetooth/commit/6578751020aec5571e309b851f359157fdde9ba7))


### Testing


- Rename test_update_name_cache_* to test_seed_name_cache_* ([`29a8bca`](https://github.com/Bluetooth-Devices/habluetooth/commit/29a8bca04dc56855dd1a620d7b7d5c98ca121c21))


- Cover manager.py uncovered branches ([`47d4b71`](https://github.com/Bluetooth-Devices/habluetooth/commit/47d4b71899c7086b72de53f9aa1384836735ca99))


- Silence pytest collection and deprecated-shim warnings ([`6ae3eda`](https://github.com/Bluetooth-Devices/habluetooth/commit/6ae3eda86d6abd606aa4963b850373cb54ac61fd))


- Cover baseharemotescanner restore/diagnostics/mode no-ops ([`62e7be2`](https://github.com/Bluetooth-Devices/habluetooth/commit/62e7be200fc58c9a8ff6fc78a6c048741afa747e))


- Cover util and central_manager helpers ([`84b9d4d`](https://github.com/Bluetooth-Devices/habluetooth/commit/84b9d4dcb860a9905c9fa8f1132ec1e59b89ee20))


### Features


- Share device name cache across scanners ([`bb76920`](https://github.com/Bluetooth-Devices/habluetooth/commit/bb769205c7cb6172071f22a2a105a98447a53269))


- Track lifetime connect counters per scanner ([`416a438`](https://github.com/Bluetooth-Devices/habluetooth/commit/416a43867c1dc53c4d145a92fca7a4af4b2a380e))


- Surface connect-in-progress and failure counters in scanner diagnostics ([`32db633`](https://github.com/Bluetooth-Devices/habluetooth/commit/32db63362dfd8544e32423ad0c7924ea04048b26))


- Support bleak 3.0+ without deprecation warnings ([`6bfa77f`](https://github.com/Bluetooth-Devices/habluetooth/commit/6bfa77f13d15441c3a9ddb4eb886253630b5ce86))


### Performance improvements


- Parallelize cython extension compilation ([`a39c93b`](https://github.com/Bluetooth-Devices/habluetooth/commit/a39c93bb5d9ad331a6ac058fb980dd8d66a0cdb2))


### Documentation


- Add claude.md guide for ai assistants ([`b12f98a`](https://github.com/Bluetooth-Devices/habluetooth/commit/b12f98ac3a1cc275bc8844913c27cdbd30116c68))


## v6.1.0 (2026-04-19)

### Features


- Restore register_detection_callback as a deprecated shim ([`7fcc147`](https://github.com/Bluetooth-Devices/habluetooth/commit/7fcc147b7e00249c3489c8ce70eac7fd4725372c))


## v6.0.1 (2026-04-17)

### Bug fixes


- Initialize _backend_id so hableakclientwrapper.backend_id works ([`8919d40`](https://github.com/Bluetooth-Devices/habluetooth/commit/8919d402c967ddda3850a2a0f86e804a972af076))


## v6.0.0 (2026-04-04)

### Features


- Remove basebleakscanner inheritance and register_detection_callback ([`87b89f1`](https://github.com/Bluetooth-Devices/habluetooth/commit/87b89f158226c69d1ac2561bbd43d730b699c6b9))


## v5.14.0 (2026-04-04)

### Features


- Implement advertisement_data async iterator in hableakscannerwrapper ([`e6e3727`](https://github.com/Bluetooth-Devices/habluetooth/commit/e6e3727cc774efd6f8ddd1c1140c9ac42bdd6aee))


- Implement discovered_devices_and_advertisement_data in hableakscannerwrapper ([`7ecd2d8`](https://github.com/Bluetooth-Devices/habluetooth/commit/7ecd2d8a4ce5397d39b737cd7367217ee4e196d1))


## v5.13.0 (2026-04-04)

### Features


- Implement async context manager protocol in hableakscannerwrapper ([`c9341d2`](https://github.com/Bluetooth-Devices/habluetooth/commit/c9341d29f8f9335ede23908b450d3ba57a0db20d))


- Implement find_device_by_name in hableakscannerwrapper ([`151b71c`](https://github.com/Bluetooth-Devices/habluetooth/commit/151b71c56f62b9952be5a7a4e5899034795169e7))


## v5.12.0 (2026-04-04)

### Features


- Implement find_device_by_filter in hableakscannerwrapper ([`ac2e258`](https://github.com/Bluetooth-Devices/habluetooth/commit/ac2e2584271eff55615420f38fde2f0231f10320))


## v5.11.2 (2026-03-27)

### Bug fixes


- Ensure we don't call cleanup twice ([`fbbe17e`](https://github.com/Bluetooth-Devices/habluetooth/commit/fbbe17e13e63e6c914d8e58f07a0d14e3f914474))


## v5.11.1 (2026-03-22)

### Bug fixes


- Revert "feat: add python 3.14 support" ([`2cc4541`](https://github.com/Bluetooth-Devices/habluetooth/commit/2cc454145415da40001f181805c197c1035ca82a))


## v5.11.0 (2026-03-21)

### Features


- Add async_clear_advertisement_history to bluetoothmanager ([`1fb9e01`](https://github.com/Bluetooth-Devices/habluetooth/commit/1fb9e019dd358c9c352212d89ff0fdfeb7247972))


- Add python 3.14 support ([`cd51eb8`](https://github.com/Bluetooth-Devices/habluetooth/commit/cd51eb8c4074ab83697434b1178d4df0eec30a61))


## v5.10.3 (2026-03-21)

### Bug fixes


- Ensure bluez helper is cython compiled ([`8be8853`](https://github.com/Bluetooth-Devices/habluetooth/commit/8be885394247e4b045fe57ebec0b5f852cec255b))


## v5.10.2 (2026-03-15)

### Bug fixes


- Remove macos-13 from wheel build matrix ([`13166b2`](https://github.com/Bluetooth-Devices/habluetooth/commit/13166b2a00b776738f27097ae40742dc03b4364d))


## v5.10.1 (2026-03-15)

### Performance improvements


- Skip raw advertisement parsing when data unchanged ([`84e1b33`](https://github.com/Bluetooth-Devices/habluetooth/commit/84e1b33733732dbd788cc243a72dc49aa80df84e))


### Testing


- Add dedup coverage tests for scanner_adv_received ([`002f40e`](https://github.com/Bluetooth-Devices/habluetooth/commit/002f40e3860173fd846183bf0cf0db67078b0b80))


- Add bluez raw, bleak, and mgmt end-to-end advertisement benchmarks ([`f3684f7`](https://github.com/Bluetooth-Devices/habluetooth/commit/f3684f7ed884bb0df5959ebe203c139170d34318))


## v5.10.0 (2026-03-15)

### Features


- Split scanner_adv_received into cpdef entry + cdef internal ([`f05ea67`](https://github.com/Bluetooth-Devices/habluetooth/commit/f05ea67493ff9806dd4e389dcf4ae2d03874d831))


### Performance improvements


- Use len() for dict truthiness check in hot path ([`33d8a67`](https://github.com/Bluetooth-Devices/habluetooth/commit/33d8a676f9617a01b7e20e654d0231938028007b))


## v5.9.1 (2026-03-07)

### Bug fixes


- Warn when connection params cannot be set ([`e9e4ed0`](https://github.com/Bluetooth-Devices/habluetooth/commit/e9e4ed0e47d24192eaf4edf247950e6b37bf91bb))


## v5.9.0 (2026-03-07)

### Features


- Add ble connection parameters api ([`53f1e3e`](https://github.com/Bluetooth-Devices/habluetooth/commit/53f1e3ec1c3609c48143d335876e3b84a1e3b43b))


## v5.8.0 (2025-12-02)

### Features


- Support bleak 2.0 ([`15ca6d3`](https://github.com/Bluetooth-Devices/habluetooth/commit/15ca6d33ab0ce02a00b223fa7659f62b27291fca))


## v5.7.0 (2025-10-04)

### Features


- Python 3.14 support ([`3ef7243`](https://github.com/Bluetooth-Devices/habluetooth/commit/3ef7243b2fe996970a3bd18a279a550f10233ede))


## v5.6.4 (2025-09-13)

### Bug fixes


- Workaround kernel abi inconsistency in bluetooth mgmt socket send behavior ([`affc097`](https://github.com/Bluetooth-Devices/habluetooth/commit/affc0971edf310bfd6f5a9f880fa488b4ed5a215))


### Unknown



## v5.6.3 (2025-09-13)

### Bug fixes


- High cpu usage by replacing async context manager with setup/cleanup pattern to avoid cython bug ([`8aa021a`](https://github.com/Bluetooth-Devices/habluetooth/commit/8aa021aee970fc01ccdb3d7f3242eee7fc3802cf))


## v5.6.2 (2025-09-09)

### Bug fixes


- Resolve crash when compiled with cython 3.1 ([`bac6dcf`](https://github.com/Bluetooth-Devices/habluetooth/commit/bac6dcffaba3940ff7331739866801729eee2032))


## v5.6.1 (2025-09-09)

### Bug fixes


- Rebuild wheels ([`bcc77be`](https://github.com/Bluetooth-Devices/habluetooth/commit/bcc77be98b6d3da33b8d74f1dda899e9823aa652))


## v5.6.0 (2025-09-08)

### Features


- Callback on scanner start success ([`782b717`](https://github.com/Bluetooth-Devices/habluetooth/commit/782b717044beff9758774c54cecbe3af9520e78b))


## v5.5.1 (2025-09-08)

### Bug fixes


- Handle case where two scanners have the exact same rssi ([`f51f700`](https://github.com/Bluetooth-Devices/habluetooth/commit/f51f700bdf41d508072c9ba1109a4bf7c7e5c57f))


## v5.5.0 (2025-09-08)

### Features


- Log slots when connecting ([`a3881c4`](https://github.com/Bluetooth-Devices/habluetooth/commit/a3881c4cccac52d668518dc8632104688dbf2788))


## v5.4.0 (2025-09-08)

### Features


- Consider connection slots when selecting connection path ([`fb938fc`](https://github.com/Bluetooth-Devices/habluetooth/commit/fb938fc608fd9f846c3eedd70ff245d5b299b93c))


## v5.3.1 (2025-09-06)

### Bug fixes


- Detect missing net_admin/net_raw capabilities and fallback to bluez-only mode ([`1cf17c0`](https://github.com/Bluetooth-Devices/habluetooth/commit/1cf17c094fc2bce65e703d230259f3c2c66720e7))


## v5.3.0 (2025-08-31)

### Features


- Include scanner type in details ([`0b558f1`](https://github.com/Bluetooth-Devices/habluetooth/commit/0b558f155e650b26a1b8c996d7292f62906cc3b4))


## v5.2.1 (2025-08-29)

### Bug fixes


- Incorrect advertising interval calculation when scanner pauses for connections ([`1c8db59`](https://github.com/Bluetooth-Devices/habluetooth/commit/1c8db59b8da69439d253bc356fe7be5321c7fb23))


## v5.2.0 (2025-08-28)

### Features


- Add methods to set current and requested mode to scanner ([`3cf872c`](https://github.com/Bluetooth-Devices/habluetooth/commit/3cf872c899beadd9594a5749a5ce433d943852f4))


## v5.1.0 (2025-08-19)

### Features


- Warn when connections are established without bleak-retry-connector ([`ba23681`](https://github.com/Bluetooth-Devices/habluetooth/commit/ba23681de0a4056da130ce7d2e8d7c25dbb18ad0))


### Unknown



## v5.0.2 (2025-08-12)

### Bug fixes


- Solve performance regression while connecting in linux ([`47b5b7e`](https://github.com/Bluetooth-Devices/habluetooth/commit/47b5b7e4e00b2be7922a2101a690e37de0970e5e))


## v5.0.1 (2025-08-09)

### Bug fixes


- Ensure connect works without debug logging ([`4da091d`](https://github.com/Bluetooth-Devices/habluetooth/commit/4da091dc3ee512d499c82d179420f7fbc0539457))


## v5.0.0 (2025-08-09)

### Features


- Add bt management side channel ([`e345308`](https://github.com/Bluetooth-Devices/habluetooth/commit/e3453089f510548ec7605fe83aa2078028ef2468))


## v4.0.2 (2025-08-06)

### Bug fixes


- Add clear error when only passive bluetooth adapters are available ([`bbb494c`](https://github.com/Bluetooth-Devices/habluetooth/commit/bbb494c99bd87e8e090a922a28cf7e083b191bc4))


## v4.0.1 (2025-07-03)

### Bug fixes


- Small cleanups for bleak 1.x support ([`3cf74f4`](https://github.com/Bluetooth-Devices/habluetooth/commit/3cf74f492354c452469907fb84a74cac9c7edcd3))


## v4.0.0 (2025-07-03)

### Features


- Support bleak 1.x ([`a739199`](https://github.com/Bluetooth-Devices/habluetooth/commit/a739199cf6d56f5db316b149134c11eabfab9f1c))


## v3.49.0 (2025-06-03)

### Features


- Add raw_advertisement_data to diagnostics ([`a77933b`](https://github.com/Bluetooth-Devices/habluetooth/commit/a77933b8dd0195ab827907ea918c572cd1686750))


## v3.48.2 (2025-05-03)

### Bug fixes


- Remove duplicate _connecting slot from basehascanner ([`230bb03`](https://github.com/Bluetooth-Devices/habluetooth/commit/230bb038eea8ae07a3fe798ec15792489d06cd66))


## v3.48.1 (2025-05-03)

### Bug fixes


- Pin cython to <3.1 ([`21dc734`](https://github.com/Bluetooth-Devices/habluetooth/commit/21dc7340c548713c4539d8d8a067a2a574623906))


## v3.48.0 (2025-05-03)

### Features


- Refactor scanner history to live on the scanner itself ([`ea0d2fc`](https://github.com/Bluetooth-Devices/habluetooth/commit/ea0d2fc088832a1b3f8c7859c82e2e05bf1261f9))


## v3.47.1 (2025-05-03)

### Bug fixes


- Ensure logging does not fail when there is only a single scanner ([`d81378e`](https://github.com/Bluetooth-Devices/habluetooth/commit/d81378e6b4adedead6d04ab23be7b655cd3785fb))


## v3.47.0 (2025-05-03)

### Bug fixes


- Require bluetooth-auto-recovery >= 1.5.1 ([`8164ce5`](https://github.com/Bluetooth-Devices/habluetooth/commit/8164ce512084fe898cb80c5e44f664dde4751113))


### Features


- Avoid thundering heard of connections ([`943cc20`](https://github.com/Bluetooth-Devices/habluetooth/commit/943cc2043731f8d6fbb541f4d7ffcd37d8c6b4f3))


## v3.46.0 (2025-05-03)

### Features


- Improve recovery when adapter has gone silent and needs a usb reset ([`a4dd395`](https://github.com/Bluetooth-Devices/habluetooth/commit/a4dd395b7a8e70cb0ae94d97422d35eb638daaa5))


## v3.45.0 (2025-04-29)

### Features


- Improve performance of _async_on_advertisement_internal ([`be0b5a6`](https://github.com/Bluetooth-Devices/habluetooth/commit/be0b5a6d0da07f2f881984c92c0c7671117d3e5a))


## v3.44.0 (2025-04-28)

### Features


- Save the raw data in storage ([`eaf4107`](https://github.com/Bluetooth-Devices/habluetooth/commit/eaf41072ecc915b2de23ad3c9a03148f4b313f17))


## v3.43.0 (2025-04-28)

### Features


- Migrate storage code from bluetooth_adapters ([`5d671f9`](https://github.com/Bluetooth-Devices/habluetooth/commit/5d671f95b9a7964bfa871c7b42061a71a98ce80e))


## v3.42.0 (2025-04-27)

### Features


- Add raw field to bluetoothserviceinfobleak ([`343f18b`](https://github.com/Bluetooth-Devices/habluetooth/commit/343f18bfbbf3ebbee31e64beab60b2686700797f))


## v3.41.0 (2025-04-27)

### Features


- Add new _async_on_raw_advertisement base scanner api ([`fb2a487`](https://github.com/Bluetooth-Devices/habluetooth/commit/fb2a487c06cf102c17509410f916b5c06728df98))


## v3.40.0 (2025-04-27)

### Features


- Require bluetooth-data-tools 1.28.0 or later ([`e154136`](https://github.com/Bluetooth-Devices/habluetooth/commit/e154136db9f15d33c6de3d89bf9e4e53e03c690a))


## v3.39.0 (2025-04-17)

### Features


- Improve performance of _async_on_advertisement ([`0fc0500`](https://github.com/Bluetooth-Devices/habluetooth/commit/0fc0500d74cdc3d320111df979bef784a51a2eac))


## v3.38.1 (2025-04-14)

### Bug fixes


- Add missing dbus-fast dep on linux ([`5746448`](https://github.com/Bluetooth-Devices/habluetooth/commit/57464488482626577e9f84c42ab1ff100b7857b3))


## v3.38.0 (2025-03-22)

### Bug fixes


- Use project.license key ([`1decf97`](https://github.com/Bluetooth-Devices/habluetooth/commit/1decf9704f7db33bc8094880651321c1b58420c8))


### Features


- Improve performance of previous source checks ([`8d96528`](https://github.com/Bluetooth-Devices/habluetooth/commit/8d96528f605231f3089319c789390d784c45b4c5))


## v3.37.0 (2025-03-21)

### Features


- Improve performance of _prefer_previous_adv_from_different_source ([`73ec210`](https://github.com/Bluetooth-Devices/habluetooth/commit/73ec2107375be217ffb0310194be8c3d4f20e150))


## v3.36.0 (2025-03-21)

### Features


- Improve performance of filtering apple data ([`9f56840`](https://github.com/Bluetooth-Devices/habluetooth/commit/9f568405ae987de0fb3953d6ae7b39eabacde9ef))


## v3.35.0 (2025-03-21)

### Features


- Optimize previous local name matching ([`fadb722`](https://github.com/Bluetooth-Devices/habluetooth/commit/fadb722b8ded2bc15bd56b641a963d4c4d19838e))


## v3.34.1 (2025-03-21)

### Bug fixes


- Revert adding _async_on_advertisements ([`4bc3cb8`](https://github.com/Bluetooth-Devices/habluetooth/commit/4bc3cb89baf52570deec4f27ed3cd935249525ec))


## v3.34.0 (2025-03-21)

### Features


- Rename _async_on_raw_advertisement to _async_on_raw_advertisements ([`b3acb88`](https://github.com/Bluetooth-Devices/habluetooth/commit/b3acb882d888a33567ece3e7f9d0fa1d2b4c6acd))


## v3.33.0 (2025-03-21)

### Features


- Add _async_on_raw_advertisement ([`24d128f`](https://github.com/Bluetooth-Devices/habluetooth/commit/24d128fe4854135647e9a41c7eeaf1784fbda0bf))


## v3.32.0 (2025-03-15)

### Features


- Improve performance of dispatching discovery info to subclasses ([`d0fae7d`](https://github.com/Bluetooth-Devices/habluetooth/commit/d0fae7ddd9158903f6621888cc4c75480822ae35))


## v3.31.0 (2025-03-15)

### Features


- Avoid building on demand advertisementdata if there are no bleak callbacks ([`ae977b9`](https://github.com/Bluetooth-Devices/habluetooth/commit/ae977b9d53c29c581ff6394a2078d2a2b01066dd))


## v3.30.0 (2025-03-15)

### Features


- Improve performance of on demand advertisementdata construction ([`ab005cb`](https://github.com/Bluetooth-Devices/habluetooth/commit/ab005cbef5e2ece74a0facd502fca7173ba2b1fc))


## v3.29.0 (2025-03-15)

### Features


- Improve performance for device with large manufacturer data history ([`ec1f6aa`](https://github.com/Bluetooth-Devices/habluetooth/commit/ec1f6aa7989cea2a589029362461dba4f7a8f0db))


## v3.28.0 (2025-03-15)

### Features


- Improve performance of local name checks ([`9f57d2f`](https://github.com/Bluetooth-Devices/habluetooth/commit/9f57d2fcc23595b376d5785162c21633514f44bd))


## v3.27.0 (2025-03-14)

### Features


- Improve performance of base_scanner ([`5b8c59c`](https://github.com/Bluetooth-Devices/habluetooth/commit/5b8c59c7ffadead5997fa457b07ff37ec8ec31b5))


## v3.26.0 (2025-03-14)

### Features


- Improve manager performance ([`e0bdace`](https://github.com/Bluetooth-Devices/habluetooth/commit/e0bdace8180ff3ac450447be99f700fd647fb659))


## v3.25.1 (2025-03-13)

### Bug fixes


- Downgrade scanner gone quiet logger to debug ([`d450ffc`](https://github.com/Bluetooth-Devices/habluetooth/commit/d450ffca38dec015f44b5be08af484fe8ca09866))


## v3.25.0 (2025-03-05)

### Bug fixes


- Use trusted publishing for wheels ([`c726687`](https://github.com/Bluetooth-Devices/habluetooth/commit/c726687affb0025037676b76cf4ecefdef0da23f))


### Features


- Add armv7l to wheel builds ([`e394707`](https://github.com/Bluetooth-Devices/habluetooth/commit/e394707b6b7ffc54e6dc5b8c038a08c5404f1777))


- Reduce wheel sizes ([`5e6b644`](https://github.com/Bluetooth-Devices/habluetooth/commit/5e6b64476ff2db7a215d1b0d58ef01c04b839d34))


## v3.24.1 (2025-02-27)

### Bug fixes


- Update scanner discover signature for newer bleak ([`a071cb8`](https://github.com/Bluetooth-Devices/habluetooth/commit/a071cb8e3f921da30055b94a74a4b0aa339e53de))


## v3.24.0 (2025-02-22)

### Features


- Improve logging of scanner failures and time_since_last_detection ([`f0ff045`](https://github.com/Bluetooth-Devices/habluetooth/commit/f0ff04586849bda3933fbe98e8e1335c308999c4))


## v3.23.0 (2025-02-21)

### Features


- Add debug logging for connection paths ([`562d469`](https://github.com/Bluetooth-Devices/habluetooth/commit/562d46912e7596febc3ebcc0301280e6f334172b))


## v3.22.1 (2025-02-20)

### Bug fixes


- Try to force stop discovery if its stuck on ([`e28d836`](https://github.com/Bluetooth-Devices/habluetooth/commit/e28d836d28f0b8062831ee209ba54a7735c4d5ae))


## v3.22.0 (2025-02-18)

### Features


- Allow remote scanners to set current and requested mode ([`a39ba18`](https://github.com/Bluetooth-Devices/habluetooth/commit/a39ba184e0d01f983133534e4fd7c1b6202210fb))


## v3.21.1 (2025-02-04)

### Bug fixes


- Update poetry to v2 ([`aefe36e`](https://github.com/Bluetooth-Devices/habluetooth/commit/aefe36e2507566224267f371511c1f1c748a37a9))


## v3.21.0 (2025-02-01)

### Features


- Reduce remote scanner adv processing overhead ([`7bf302b`](https://github.com/Bluetooth-Devices/habluetooth/commit/7bf302bac3855cf7e229dd2744acce513b2e2ee4))


## v3.20.1 (2025-02-01)

### Bug fixes


- Remove unused centralbluetoothmanager in models ([`7466034`](https://github.com/Bluetooth-Devices/habluetooth/commit/74660343b30fec50b927fdddd92e72eacb4da6cf))


- Precision loss when comparing advs from different sources ([`02279a9`](https://github.com/Bluetooth-Devices/habluetooth/commit/02279a95ca5b590768bd631bf39ee507a64db7ad))


## v3.20.0 (2025-02-01)

### Features


- Reduce adv tracker overhead ([`69168a6`](https://github.com/Bluetooth-Devices/habluetooth/commit/69168a64572ab3fba696d2afedeb015953afb0cc))


## v3.19.0 (2025-02-01)

### Features


- Reduce overhead to convert non-connectable bluetoothserviceinfobleak to connectable ([`37fc839`](https://github.com/Bluetooth-Devices/habluetooth/commit/37fc839d5fc73ff6f784ec8041606be82d58322b))


## v3.18.0 (2025-02-01)

### Features


- Refactor scanner_adv_received to reduce ref counting ([`a1945ce`](https://github.com/Bluetooth-Devices/habluetooth/commit/a1945cedc2373082814e8f4b4426a50c79788305))


## v3.17.1 (2025-01-31)

### Bug fixes


- Ensure allocations are available if the adapter never makes any connections ([`b3dfa48`](https://github.com/Bluetooth-Devices/habluetooth/commit/b3dfa48dba2482c16f61fceaf9a0f58ea55df982))


## v3.17.0 (2025-01-31)

### Features


- Remove the need to call set_manager to set up ([`1312bf7`](https://github.com/Bluetooth-Devices/habluetooth/commit/1312bf7d978ff585e66d99bde766e85773fce006))


## v3.16.0 (2025-01-31)

### Features


- Allow bluetoothmanager to be created with defaults ([`70b2f69`](https://github.com/Bluetooth-Devices/habluetooth/commit/70b2f6952fbd3ecd499a4c66ec305869158a428e))


## v3.15.0 (2025-01-31)

### Features


- Include findmy packets in wanted adverts ([`5217850`](https://github.com/Bluetooth-Devices/habluetooth/commit/5217850934bfed5d8e70f8b43c84cd97cf53cdac))


## v3.14.0 (2025-01-29)

### Features


- Add allocations to diagnostics ([`aa41088`](https://github.com/Bluetooth-Devices/habluetooth/commit/aa4108872478720ab4cbcf52c5add015441fe72d))


## v3.13.0 (2025-01-28)

### Features


- Add async_register_scanner_registration_callback and async_current_scanners to the manager ([`99fcb46`](https://github.com/Bluetooth-Devices/habluetooth/commit/99fcb46a73ea6cb8f01817263d01a342365be78f))


## v3.12.0 (2025-01-22)

### Features


- Add support for connection allocations for non-connectable scanners ([`d76b7c9`](https://github.com/Bluetooth-Devices/habluetooth/commit/d76b7c9624b6c4e6beedc1bd56dd1a3c0df70eec))


## v3.11.2 (2025-01-22)

### Bug fixes


- Re-release again for failed arm runners ([`af2bb50`](https://github.com/Bluetooth-Devices/habluetooth/commit/af2bb50879713378a32339e490a57b56083a4fa7))


## v3.11.1 (2025-01-22)

### Bug fixes


- Re-release due to failed github action ([`90e2192`](https://github.com/Bluetooth-Devices/habluetooth/commit/90e2192ff75c13ccf610fd06a61e64d60dfd1a18))


## v3.11.0 (2025-01-22)

### Features


- Add api for getting current slot allocations ([`0a9bef9`](https://github.com/Bluetooth-Devices/habluetooth/commit/0a9bef927c5f29c3e724fb60aa06706b6d896f82))


## v3.10.0 (2025-01-21)

### Features


- Add support for getting callbacks when adapter allocations change ([`c6fd2ba`](https://github.com/Bluetooth-Devices/habluetooth/commit/c6fd2babf0c6438ff85220edef95df3d3b4fae9c))


## v3.9.2 (2025-01-20)

### Bug fixes


- Increase rssi switch value to 16 ([`db367db`](https://github.com/Bluetooth-Devices/habluetooth/commit/db367dbef3fa883348a72cf17e29d9c26a09de53))


## v3.9.1 (2025-01-20)

### Bug fixes


- Increase rssi switch threshold for advertisements ([`297c269`](https://github.com/Bluetooth-Devices/habluetooth/commit/297c2693f9a2c007f0e70175c24416c8bb7da099))


## v3.9.0 (2025-01-17)

### Features


- Switch to native arm runners for wheel builds ([`bf7e98b`](https://github.com/Bluetooth-Devices/habluetooth/commit/bf7e98b099597916bb7566eb03472023f8acef97))


## v3.8.0 (2025-01-10)

### Features


- Add async_register_disappeared_callback ([`ec1d445`](https://github.com/Bluetooth-Devices/habluetooth/commit/ec1d4456ca15c6fca3248f2e5d73fcb1ba9d36c6))


## v3.7.0 (2025-01-05)

### Bug fixes


- Publish workflow ([`341c8a4`](https://github.com/Bluetooth-Devices/habluetooth/commit/341c8a4b72fb2818a3bed44632048d8570fc3b67))


### Features


- Start building wheels for python 3.13 ([`26dd831`](https://github.com/Bluetooth-Devices/habluetooth/commit/26dd831c28f3c0dfe0745769749e795e7937c7df))


- Add codspeed benchmarks ([`5905fbd`](https://github.com/Bluetooth-Devices/habluetooth/commit/5905fbd2c54adea04c0e55fe8a299f771e6f31ed))


### Unknown



## v3.6.0 (2024-10-20)

### Features


- Speed up creation of advertisementdata namedtuple ([`28f7e60`](https://github.com/Bluetooth-Devices/habluetooth/commit/28f7e6093c3985da16e537bc9d989d839ad80c56))


## v3.5.0 (2024-10-05)

### Features


- Add support for python 3.13 ([`b8a4783`](https://github.com/Bluetooth-Devices/habluetooth/commit/b8a4783a43f6e771321974d2c085e5e0dda9e195))


## v3.4.1 (2024-09-22)

### Bug fixes


- Ensure build system required cython 3 ([`dc85d2f`](https://github.com/Bluetooth-Devices/habluetooth/commit/dc85d2fd1b8c8e4d8eb4515aa60af06782fc8722))


## v3.4.0 (2024-09-02)

### Features


- Add a fast cython init path for bluetoothserviceinfobleak ([`f532ed2`](https://github.com/Bluetooth-Devices/habluetooth/commit/f532ed215b429f0bbd14dacc30f87c53f22af245))


## v3.3.2 (2024-08-20)

### Bug fixes


- Disable 3.13 wheels ([`9e8bbff`](https://github.com/Bluetooth-Devices/habluetooth/commit/9e8bbff6179e08bd6e05341ff48fff3adc5c6157))


## v3.3.1 (2024-08-20)

### Bug fixes


- Bump cibuildwheel to fix wheel builds ([`68d838a`](https://github.com/Bluetooth-Devices/habluetooth/commit/68d838a1d2adab9efe1fb5eba65e81b5dcc9a351))


## v3.3.0 (2024-08-20)

### Bug fixes


- Cleanup advertisementmonitor mapper ([`7d3483d`](https://github.com/Bluetooth-Devices/habluetooth/commit/7d3483d87d3e03c19cf528a1838acce5b194533e))


### Features


- Override devicefound and devicelost for passive monitoring ([`a802859`](https://github.com/Bluetooth-Devices/habluetooth/commit/a8028596bf3576a35750ae8575f173c75f918f28))


## v3.2.0 (2024-07-27)

### Features


- Small speed ups to scanner detection callback ([`7a5129a`](https://github.com/Bluetooth-Devices/habluetooth/commit/7a5129a40a12382c089453880210c41bb0f28a32))


## v3.1.3 (2024-06-24)

### Bug fixes


- Wheel builds ([`b9a8eec`](https://github.com/Bluetooth-Devices/habluetooth/commit/b9a8eec4f79c2098c0ec318b6b1ff7e3376febf2))


## v3.1.2 (2024-06-24)

### Bug fixes


- Fix license classifier ([`04aaaa1`](https://github.com/Bluetooth-Devices/habluetooth/commit/04aaaa186c755b869c8d75678f563f6a9c089829))


## v3.1.1 (2024-05-23)

### Bug fixes


- Missing classmethod decorator on find_device_by_address ([`aa08b13`](https://github.com/Bluetooth-Devices/habluetooth/commit/aa08b136660cddea7c356274c21f20b6d0eef1fa))


## v3.1.0 (2024-05-22)

### Features


- Speed up dispatching bleak callbacks ([`cbc8b26`](https://github.com/Bluetooth-Devices/habluetooth/commit/cbc8b26f90b9ea4f2a8569c0625b527dd37ef180))


## v3.0.1 (2024-05-03)

### Bug fixes


- Ensure lazy advertisement uses none when name is not present ([`c300f73`](https://github.com/Bluetooth-Devices/habluetooth/commit/c300f73ba82d3549ea4c156ef11023e9478c8b6c))


## v3.0.0 (2024-05-02)

### Features


- Make generation of advertisementdata lazy ([`25f8437`](https://github.com/Bluetooth-Devices/habluetooth/commit/25f843795927ad663a1d5ef1fa9472ec366b9da5))


## v2.8.1 (2024-05-02)

### Bug fixes


- Add missing find_device_by_address mapping ([`cc8e57e`](https://github.com/Bluetooth-Devices/habluetooth/commit/cc8e57eef7b97a6f2a30488a64d156cb5023c6c6))


## v2.8.0 (2024-04-17)

### Features


- Add support for recovering failed adapters after reboot ([`04948c3`](https://github.com/Bluetooth-Devices/habluetooth/commit/04948c337adf0f7b291e4e33618a7eae6dc4ebc2))


## v2.7.0 (2024-04-17)

### Features


- Improve fallback to passive mode when active mode fails ([`17ecc01`](https://github.com/Bluetooth-Devices/habluetooth/commit/17ecc012e096bec0113efea9ceb6a21bb50023fe))


## v2.6.0 (2024-04-17)

### Features


- Speed up stopping the scanner when its stuck setting up ([`bba8b51`](https://github.com/Bluetooth-Devices/habluetooth/commit/bba8b514490d98dca1020bbfefd9dc1e6a79af5f))


## v2.5.3 (2024-04-17)

### Bug fixes


- Ensure scanner is stopped on cancellation ([`a21d70a`](https://github.com/Bluetooth-Devices/habluetooth/commit/a21d70a1ac88135eade61c0abc8912c5b04a6b8b))


## v2.5.2 (2024-04-16)

### Bug fixes


- Ensure discovered_devices returns an empty list for offline scanners ([`2350543`](https://github.com/Bluetooth-Devices/habluetooth/commit/23505437c98529f692ab2dc0f5c3bdb5c9b7e3bd))


## v2.5.1 (2024-04-16)

### Bug fixes


- Wheel builds ([`5bd671a`](https://github.com/Bluetooth-Devices/habluetooth/commit/5bd671a159292dffe30a69639411926d0bc28123))


## v2.5.0 (2024-04-16)

### Features


- Fallback to passive scanning if active cannot start ([`3fae981`](https://github.com/Bluetooth-Devices/habluetooth/commit/3fae98162e6b0279375823a3b6e60ee51b87c1bb))


## v2.4.2 (2024-02-29)

### Bug fixes


- Android beacons in passive mode with flags 0x02 ([`8330e18`](https://github.com/Bluetooth-Devices/habluetooth/commit/8330e187550ec00ed415d3650a2c231921fb8ae7))


## v2.4.1 (2024-02-23)

### Bug fixes


- Avoid concurrent refreshes of adapters ([`d355b17`](https://github.com/Bluetooth-Devices/habluetooth/commit/d355b1768705706dec7062ad5d6267089d87a88e))


## v2.4.0 (2024-01-22)

### Features


- Improve error reporting resolution suggestions ([`afff5ba`](https://github.com/Bluetooth-Devices/habluetooth/commit/afff5ba4dfd8a5582174b367ae5ed9c9953b81e9))


## v2.3.1 (2024-01-22)

### Bug fixes


- Ensure unavailable callbacks can be removed from fired callbacks ([`65e7706`](https://github.com/Bluetooth-Devices/habluetooth/commit/65e7706ef4cdb99f9df5a00f666ab1d30e92e3b1))


## v2.3.0 (2024-01-22)

### Features


- Reduce overhead to remove callbacks by using sets to store callbacks ([`05ceb85`](https://github.com/Bluetooth-Devices/habluetooth/commit/05ceb85901b17f72988068997c7f39bc0179dca2))


## v2.2.0 (2024-01-14)

### Features


- Improve remote scanner performance ([`c549b1c`](https://github.com/Bluetooth-Devices/habluetooth/commit/c549b1cf9bbbda0c39dfce92d2888d5b990211da))


## v2.1.0 (2024-01-10)

### Features


- Add support for windows ([`788dd77`](https://github.com/Bluetooth-Devices/habluetooth/commit/788dd77ffac6664083821d5ba8b264725a3baaff))


## v2.0.2 (2024-01-04)

### Bug fixes


- Handle subclassed str in the client wrapper ([`f18a30e`](https://github.com/Bluetooth-Devices/habluetooth/commit/f18a30e48fe064993dc64f3af01c5d64b676a82f))


## v2.0.1 (2023-12-31)

### Bug fixes


- Switching scanners too quickly ([`bd53685`](https://github.com/Bluetooth-Devices/habluetooth/commit/bd536854457bd8b27f9e91921965b88b0ff798c3))


## v2.0.0 (2023-12-21)

### Features


- Simplify async_register_scanner by removing connectable argument ([`10ac6da`](https://github.com/Bluetooth-Devices/habluetooth/commit/10ac6da0672c121b5f0246ed688e98111adc7339))


## v1.0.0 (2023-12-12)

### Features


- Eliminate the need to pass the new_info_callback ([`65c54a6`](https://github.com/Bluetooth-Devices/habluetooth/commit/65c54a68500be6053677511ffd21ce3dca4b6991))


## v0.11.1 (2023-12-11)

### Bug fixes


- Do not schedule an expire when restoring devices ([`144cf15`](https://github.com/Bluetooth-Devices/habluetooth/commit/144cf15050a68cca66e7a2e24a5ddc7b87c32e41))


## v0.11.0 (2023-12-11)

### Features


- Relocate bluetoothserviceinfobleak ([`4f4f32d`](https://github.com/Bluetooth-Devices/habluetooth/commit/4f4f32d78d6abe21e28171f54ff5f3b17c8fb702))


## v0.10.0 (2023-12-07)

### Features


- Small speed ups to base_scanner ([`e1ff7e9`](https://github.com/Bluetooth-Devices/habluetooth/commit/e1ff7e9fb91a274b1a4bf6943a26e2a3f19780e7))


## v0.9.0 (2023-12-06)

### Features


- Speed up processing incoming service infos ([`55f6522`](https://github.com/Bluetooth-Devices/habluetooth/commit/55f6522ffc2adaf7e203ff4d2c1b13adc5d8c6a2))


## v0.8.0 (2023-12-06)

### Features


- Auto build the cythonized manager ([`c3441e5`](https://github.com/Bluetooth-Devices/habluetooth/commit/c3441e5095d62e6e70c2c879c4b5c109a87f463c))


- Add cython implementation for manager ([`266a602`](https://github.com/Bluetooth-Devices/habluetooth/commit/266a6022fb433ef9399f72e87b18b86897524784))


## v0.7.0 (2023-12-05)

### Features


- Port bluetooth manager from ha ([`757640a`](https://github.com/Bluetooth-Devices/habluetooth/commit/757640a7b7f60072588168501148ba750316f170))


## v0.6.1 (2023-12-04)

### Bug fixes


- Add missing cythonize for the adv tracker ([`8140195`](https://github.com/Bluetooth-Devices/habluetooth/commit/8140195a27ef83ea89ca643a5899d80839e574ae))


## v0.6.0 (2023-12-04)

### Features


- Port advertisement_tracker ([`378667b`](https://github.com/Bluetooth-Devices/habluetooth/commit/378667bce851b5076ee79ff223a72501c5575325))


## v0.5.1 (2023-12-04)

### Bug fixes


- Remove slots to keep hascanner patchable ([`d068f48`](https://github.com/Bluetooth-Devices/habluetooth/commit/d068f480d292619a1fc49a1256be98bdc6efadd6))


## v0.5.0 (2023-12-03)

### Features


- Port local scanner support from ha ([`1b1d0e4`](https://github.com/Bluetooth-Devices/habluetooth/commit/1b1d0e4bc17a44a1b20382da6ae28ea8e50e80b7))


## v0.4.0 (2023-12-03)

### Features


- Add more typing for incoming bluetooth data ([`de590e5`](https://github.com/Bluetooth-Devices/habluetooth/commit/de590e5c886801ff4a87f99c118be8855f337bd0))


## v0.3.0 (2023-12-03)

### Features


- Refactor to be able to use __pyx_pyobject_fastcall ([`e15074b`](https://github.com/Bluetooth-Devices/habluetooth/commit/e15074b172242f44f641e5232ebdf6297537a2b8))


- Add basic pxd ([`fd97d07`](https://github.com/Bluetooth-Devices/habluetooth/commit/fd97d07db7c0e8e0e877e1544fd0e392d14448b3))


## v0.2.0 (2023-12-03)

### Features


- Add cython pxd for base_scanner ([`0195710`](https://github.com/Bluetooth-Devices/habluetooth/commit/0195710bc25c8c3cc68b17a8f31cf281494fdc22))


## v0.1.0 (2023-12-03)

### Features


- Port base scanner from ha ([`e01a57b`](https://github.com/Bluetooth-Devices/habluetooth/commit/e01a57b6e0003ea8fe64b8e6e11ce09a35c1ada2))


## v0.0.1 (2023-12-02)

### Bug fixes


- Reserve name ([`5493984`](https://github.com/Bluetooth-Devices/habluetooth/commit/5493984483902039ca396498122e6094524bbae6))
