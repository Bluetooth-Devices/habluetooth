#!/usr/bin/env bash
# Pin Home Assistant's package constraints to what the scratch venv has.
#
# Usage: pin_constraints.sh SCRATCH_DIR PACKAGE...
#
# When an integration installs its requirements, Home Assistant passes its
# package_constraints.txt to the installer, which then reinstalls the
# release Home Assistant pins (habluetooth, bleak, ...) over the build under
# test. --skip-pip-packages does not cover those installs. This rewrites
# each PACKAGE's line to the version installed now, keeping the original
# file as package_constraints.txt.orig. Run it after every install into the
# venv, including the control.
set -euo pipefail
scratch=${1:?scratch dir}
shift
[ $# -gt 0 ] || { echo "usage: $0 SCRATCH_DIR PACKAGE..." >&2; exit 2; }
"$scratch/venv/bin/python" - "$@" <<'PY'
import importlib.metadata as md
import pathlib
import re
import sys

import homeassistant

path = pathlib.Path(homeassistant.__file__).parent / "package_constraints.txt"
orig = path.with_name(path.name + ".orig")
if not orig.exists():
    orig.write_text(path.read_text())


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


lines = path.read_text().splitlines()
for pkg in sys.argv[1:]:
    version = md.version(pkg)
    pinned = f"{pkg}=={version}"
    matches = [
        i
        for i, line in enumerate(lines)
        if norm(re.split(r"[=<>!~;\s\[]", line, maxsplit=1)[0]) == norm(pkg)
    ]
    for i in matches:
        lines[i] = pinned
    if not matches:
        lines.append(pinned)
    print("constraint", pinned)
path.write_text("\n".join(lines) + "\n")
PY
