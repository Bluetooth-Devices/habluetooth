#!/usr/bin/env bash
# Pin Home Assistant's package constraints to what the scratch venv has.
#
# Usage: pin_constraints.sh SCRATCH_DIR [PACKAGE...]
#
# When an integration installs its requirements, Home Assistant passes its
# package_constraints.txt to the installer, which then reinstalls the
# release Home Assistant pins (habluetooth, bleak, ...) over the build under
# test. --skip-pip-packages does not cover those installs. This rewrites
# each PACKAGE's lines to the version installed now; with no PACKAGE, every
# package whose installed version breaks its constraint, an == pin or a
# range (habluetooth and whatever its install upgraded, such as bleak).
# Markers and extras are kept. The file as Home Assistant shipped it is
# kept as package_constraints.txt.orig, refreshed whenever Home Assistant
# has replaced the live file. Run it after every install into the venv,
# including the control.
set -euo pipefail
scratch=${1:?scratch dir}
shift
"$scratch/venv/bin/python" - "$@" <<'PY'
import importlib.metadata as md
import os
import pathlib
import sys
import tempfile

import homeassistant
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

path = pathlib.Path(homeassistant.__file__).parent / "package_constraints.txt"
orig = path.with_name(path.name + ".orig")


def write(target: pathlib.Path, text: str) -> None:
    # Atomic: an interrupted write must not leave a half file without the mark.
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, target)


MARK = "# pinned by the ha-test skill's pin_constraints.sh"
# Without the mark, the live file is Home Assistant's own (a new scratch venv,
# or a reinstall of Home Assistant replaced it), so it becomes the original.
if MARK not in path.read_text():
    write(orig, path.read_text())


def installed(name: str) -> str | None:
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return None


lines = path.read_text().splitlines()
parsed: dict[int, Requirement] = {}
for i, line in enumerate(lines):
    text = line.split("#", 1)[0].strip()
    if not text:
        continue
    if text.split()[0] in ("--index-url", "--extra-index-url", "--find-links"):
        continue  # options that cannot pin a package
    if text.startswith("-"):
        # -c or -r pulls in more constraints this script would not see.
        sys.exit(f"unsupported option on constraint line {i + 1}: {line}")
    try:
        parsed[i] = Requirement(text)
    except InvalidRequirement:
        # A line this script cannot read may be one it has to pin.
        sys.exit(f"cannot parse constraint line {i + 1}: {line}")

wanted = {canonicalize_name(p) for p in sys.argv[1:]}
if not wanted:
    # Every constraint the installed version breaks, == pins and ranges alike.
    for req in parsed.values():
        version = installed(req.name)
        if (
            version is not None
            and (req.marker is None or req.marker.evaluate())
            and not req.specifier.contains(version, prereleases=True)
        ):
            wanted.add(canonicalize_name(req.name))

changed = []
for name in sorted(wanted):
    version = installed(name)
    if version is None:
        sys.exit(f"{name} is not installed in this venv")
    hits = [i for i, req in parsed.items() if canonicalize_name(req.name) == name]
    for i in hits:
        req = parsed[i]
        extras = f"[{','.join(sorted(req.extras))}]" if req.extras else ""
        marker = f"; {req.marker}" if req.marker else ""
        new = f"{req.name}{extras}=={version}{marker}"
        if lines[i] != new:
            print(f"constraint {lines[i]} -> {new}")
            lines[i] = new
            changed.append(new)
    if not hits:
        lines.append(f"{name}=={version}")
        print(f"constraint added {name}=={version}")
        changed.append(name)
if not changed:
    print("no constraints changed")
if MARK not in lines:
    lines.append(MARK)
write(path, "\n".join(lines) + "\n")
PY
