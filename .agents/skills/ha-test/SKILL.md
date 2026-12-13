---
name: ha-test
description: Test a habluetooth change end to end in a throwaway Home Assistant with real Bluetooth devices, through an ESPHome Bluetooth proxy. Use this before a pull request that changes what reaches integrations (advertisement merging, dispatch, scanner ownership, connection routing) is marked ready, and whenever a task asks to test, verify, reproduce, A/B or soak a habluetooth pull request or branch on real devices or in Home Assistant, or to post test results on a PR. Covers building Home Assistant with the branch, adding a proxy, watching raw packets against entities, the control run on main, and how to report results.
allowed-tools: Read, Write, Edit, Bash, Glob, Grep
---

# Testing in a throwaway Home Assistant

The goal is evidence a reviewer can trust: which habluetooth build ran in which Home Assistant, which scanner
heard which device, what the integration's entities did against the raw packets, and the same flow on a `main`
build when the behavior could be pre-existing. `$SKILL` below is this directory (`.agents/skills/ha-test`).

## Ground rules

1. **Never touch the production Home Assistant.** Everything runs from a scratch directory outside the checkout:
   its own venv, config directory and token. Do not reuse a developer's `home-assistant` checkout or venv.
2. **A proxy serves one Home Assistant at a time.** An ESPHome Bluetooth proxy streams advertisements to a single
   subscriber, so the owner disables the device in their production Home Assistant first. When the test ends,
   remove its entry from the throwaway instance (`hacli.py SCRATCH delete ENTRY_ID`) and tell the owner they can
   enable it again.
3. **Credentials stay local.** API encryption keys, the scratch password and token stay in the scratch directory.
   Never put a key, hostname, IP address or MAC address of the bench in a PR, a comment or a commit.
4. **Make sure Home Assistant runs the branch, not a release.** Four things put old code in the venv without a
   word:
   - The `bluetooth` integration pins `habluetooth==X.Y.Z` and `bleak==X.Y.Z` in its manifest. When the build's
     versions differ, Home Assistant's requirement check installs the pinned releases over them at startup, every
     startup, or fails the integration when a pinned constraint rules them out. Always start with
     `hass -c <config> --skip-pip-packages habluetooth,bleak`. The flag takes a comma-separated list; given twice,
     only the last one counts.
   - `--skip-pip-packages` does not cover other integrations' requirement installs, which happen at first start and
     whenever a device is discovered. They apply Home Assistant's `package_constraints.txt`, which pins the
     habluetooth and bleak releases, and reinstall those over the build under test in the middle of a run.
     `setup_ha.sh` pins the constraints to what it installed (habluetooth, and bleak when the build needs a newer
     one); after every other install into the venv (the control build, a different bleak), run
     `$SKILL/scripts/pin_constraints.sh <scratch>` again before starting Home Assistant.
   - uv caches the wheel it built from a local directory, keyed by the version, so a reinstall of a newer commit
     with the same version installs the old build. `setup_ha.sh` installs with `--no-cache` and deletes the tree's
     `build/` directory first, which setuptools also reuses.
   - The version string does not identify the build when the branch has `main` merged in.

   After Home Assistant is up, and again after the flow, check the running code, not the install step: `ls site-packages | grep habluetooth`
   shows the dist-info version, `lsof -p <hass pid> | grep base_scanner` shows the loaded extension and its time,
   and a symbol the change adds must import (`python -c "from habluetooth.const import NEW_NAME"`). Production
   runs the Cython modules, so test the compiled build; `setup_ha.sh` fails if `base_scanner` is not an extension
   module.

5. **Pick a scanner that goes through the code under test.** Remote scanners (ESPHome, Shelly) and the Linux
   local adapter with the mgmt side channel go through `BaseHaScanner`'s merge. The macOS (CoreBluetooth) local
   scanner hands every packet straight to the manager and skips it, so leave its discovered adapter flow
   unconfirmed: it would also compete with the proxy for ownership of the devices under test.
6. **Ground truth is the scanner's last raw packet.** Bluetooth diagnostics list each scanner's
   `raw_advertisement_data`, updated on every packet even when the manager drops it as unchanged.
   `bluetooth/subscribe_advertisements` only shows what the manager dispatched, so it cannot show a dropped packet.
7. **Prove a behavior is pre-existing before blaming the PR:** run the same flow on a `main` build of habluetooth
   in the same Home Assistant and say so in the results.
8. **Stop only what you started.** Run Home Assistant and watchers as background tasks and stop them by task id.

## Workflow

1. **Build** Home Assistant with the branch:
   `$SKILL/scripts/setup_ha.sh <scratch> <habluetooth worktree> [ha version]`. Use a worktree at the PR head, not a
   tree another session may change.
2. **Start** `<scratch>/venv/bin/hass -c <scratch>/config --skip-pip-packages habluetooth,bleak > <scratch>/hass.out
2>&1` in the background and wait for `curl -s http://127.0.0.1:8123/api/onboarding` to answer. Check the
   running build (rule 4) now, after every restart and at the end of each run.
3. **Onboard** with `<scratch>/venv/bin/python $SKILL/scripts/hacli.py <scratch> onboard`. Every later
   `hacli.py` command uses the saved token.
4. **Add the proxy**: `hacli.py <scratch> esphome HOST [KEY]`. Give it a minute, then `hacli.py <scratch> flows`
   lists what Home Assistant discovered. Confirm only the devices under test with `hacli.py <scratch> confirm
FLOW_ID ...`; leave the rest (other LAN devices, the local adapter).
5. **Check the path**: `hacli.py <scratch> raw ADDRESS` shows the proxy's last packet for a device and
   `hacli.py <scratch> states sensor.<device>` its entities. Confirm the decoded packet matches the entity before
   relying on either.
6. **Drive** the case. Natural changes are slow; a person can force them (hold a thermometer in a hand, breathe
   on it, put it down to cool) while a watcher logs every packet against the entities. See
   `reference/recipes/` for the proven flows.
7. **Control run**: reinstall habluetooth into the scratch venv with the same cleanup as the PR build, from `main`
   (`rm -rf <main worktree>/build && uv pip install --python SCRATCH/venv/bin/python --no-cache
--reinstall-package habluetooth <main worktree>`) or from the release the `bluetooth` manifest pins when it
   predates the change (`uv pip install --python SCRATCH/venv/bin/python --no-cache --reinstall-package habluetooth
habluetooth==X.Y.Z`; without `--reinstall-package` uv keeps the PR build when it carries the same version).
   Pin the constraints to the control build (`pin_constraints.sh <scratch>`). Restart Home Assistant with `--skip-pip-packages habluetooth,bleak`, check the running build (rule 4) and repeat the
   flow. Name the control build in the report.
8. **Clean up**: while Home Assistant still runs, delete the proxy's entry (`hacli.py SCRATCH delete ENTRY_ID`); then
   stop Home Assistant and the watchers, and tell the owner the proxy is free again.
9. **Report** as a comment on the PR, never in its description. Every result comment starts with this two-line
   GitHub alert, then a blank line:

   ```
   > [!NOTE]
   > Automated testing results
   ```

   Then one short sentence saying what was tested (habluetooth SHA, Home Assistant version, scanner type, devices,
   what was driven), and on the next line a bold result, one of **Test result: PASS**, **Test result: FAIL**,
   **Test result: PASS WITH CAVEATS** or **Test result: UNCLEAR**, followed by one sentence with the key numbers
   (for example "the entity followed all 9 returning readings; on main it missed 7 of 8"). FAIL means a regression
   or a fix that does not work. PASS WITH CAVEATS means it works but something about the change itself needs a
   look; name the caveat in that sentence. A limit of the test is not a caveat; say it as a separate note. UNCLEAR
   means the run could not decide; say what is missing.

   Then a results table (build SHA, Home Assistant version, scanner, device, what was driven, counts, result,
   plus the `main` control row), short bullets for the findings, and the setup and exact flow in a collapsed
   `<details>` block. No credentials, hostnames, IP addresses, MAC addresses or other bench details.

## Scripts in `$SKILL/scripts`

- `setup_ha.sh SCRATCH TREE [VERSION]`: venv with Home Assistant, habluetooth from TREE compiled, minimal config,
  and Home Assistant's package constraints pinned to what it installed.
- `pin_constraints.sh SCRATCH [PACKAGE...]`: sets the lines in the venv's Home Assistant `package_constraints.txt`
  to the versions installed now, so integration installs cannot replace them: each PACKAGE given, or with none,
  every package whose installed version breaks its constraint (a `==` pin or a range). Markers and extras are kept,
  and it prints each change or `no constraints changed`. The original is kept as `package_constraints.txt.orig`.
- `hacli.py SCRATCH onboard|entries|flows|confirm|esphome|delete|states|raw`: onboarding, config flows, entity
  states and each scanner's last raw packet, over the REST and websocket APIs.
- `watch_company_id.py SCRATCH [--source SOURCE] ADDRESS=ENTITY_PREFIX ...`: every 5 s, decodes each device's last
  raw packet (ThermoPro layout) and prints NEW, RETURN, REVISIT, UPDATE, MISMATCH and RESYNC lines against its
  entities. It also prints the statuses WATCHING (with the scanner used), NOTFOUND, UNDECODED, UNPARSED, NOENTITY (no such
  entity), STALE (no packet for 60 s) and UNSETTLED whenever a device's status changes, so a quiet log means the devices are heard and
  agree. An event line marked unsettled is not evidence. When more than one scanner hears a device, pass the proxy's
  source.
  Run it in the background into a log and follow the whole log: every line is an event, so do not filter it.

## When the PR keeps moving

Record the PR head (`gh pr view N --json headRefOid`) before building and again before posting. When the head moved
only by merging `main`, compare the PR's own diff (`git diff $(git merge-base OLD origin/main) OLD` against the same
for NEW); if it is identical and the `main` commits do not touch the code under test, earlier results still describe
it, but say which commit ran.

## When something looks wrong

- Home Assistant exits with code 100 about five minutes after start: the config set `http: server_port`, which waits
  for confirmation in the UI and is then reverted with a restart. Leave `http:` out and use 8123. If it already
  happened, set `data.pending` to `null` in `config/.storage/http` (removing the key breaks the `http` setup).
- Every API call returns 401 about 30 minutes in: the token is the short-lived access token from onboarding.
  `hacli.py onboard` saves a long-lived token instead; a watcher reads the token once at start, so restart it after
  replacing the token.
- The proxy delivers only a few devices: it is out of range of the devices under test. Ask for another proxy
  rather than waiting.
- An entity disagrees with the raw packet for one poll: dispatch and the poll are not synchronized. Only a
  MISMATCH that lasts past 15 s counts.

`reference/recipes/` has the proven flows. Add new findings there.
