#!/usr/bin/env bash
# Pin Home Assistant's package constraints to what the scratch venv has.
#
# Usage: pin_constraints.sh SCRATCH_DIR [PACKAGE...]
#
# When an integration installs its requirements, Home Assistant passes its
# package_constraints.txt to the installer, which then reinstalls the
# release Home Assistant pins (habluetooth, bleak, ...) over the build under
# test. --skip-pip-packages does not cover those installs. This rewrites
# each PACKAGE's line to the version installed now; with no PACKAGE, every
# pinned package whose installed version differs from its pin (habluetooth
# and whatever its install upgraded, such as bleak). The original file is
# kept as package_constraints.txt.orig. Run it after every install into the
# venv, including the control.
set -euo pipefail
scratch=${1:?scratch dir}
shift
"$scratch/venv/bin/python" - "$@" <<'PY'
import importlib.metadata as md
import pathlib
import sys

import homeassistant
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

path = pathlib.Path(homeassistant.__file__).parent / "package_constraints.txt"
orig = path.with_name(path.name + ".orig")
if not orig.exists():
    orig.write_text(path.read_text())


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
    try:
        parsed[i] = Requirement(text)
    except InvalidRequirement:
        print("skipped, not a requirement:", line, file=sys.stderr)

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
path.write_text("\n".join(lines) + "\n")
PY
