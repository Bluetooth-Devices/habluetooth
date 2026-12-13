#!/usr/bin/env bash
# Build a throwaway Home Assistant with habluetooth from a checkout.
#
# Usage: setup_ha.sh SCRATCH_DIR HABLUETOOTH_TREE [HA_VERSION]
#
# Creates SCRATCH_DIR/venv with Home Assistant (latest release unless
# HA_VERSION is given), installs habluetooth from HABLUETOOTH_TREE over it
# as a compiled (Cython) build, and writes a minimal SCRATCH_DIR/config.
set -euo pipefail
scratch=${1:?scratch dir}
tree=${2:?habluetooth tree}
version=${3:-}
py=${PYTHON:-python3.14}

# Owner-only: the scratch dir holds a long-lived token for the instance.
mkdir -p "$scratch/config"
chmod 700 "$scratch"
uv venv -q -p "$py" "$scratch/venv"
export VIRTUAL_ENV="$scratch/venv"
uv pip install -q "homeassistant${version:+==$version}"
# uv caches the wheel it built from a directory by version, and setuptools
# reuses objects in build/, so either can install an older commit.
rm -rf "$tree/build"
uv pip install -q --no-cache --reinstall-package habluetooth "$tree"
rm -rf "$tree/build"

# Without http: the server listens on 8123. Do not set server_port in yaml:
# a changed http config waits five minutes to be confirmed in the UI, then
# Home Assistant reverts it and restarts (exit code 100).
cat > "$scratch/config/configuration.yaml" <<'YAML'
homeassistant:
  name: habluetooth-test
  time_zone: UTC
api:
config:
# Loaded explicitly: hacli.py uses the websocket and the raw packets in diagnostics.
diagnostics:
websocket_api:
onboarding:
logger:
  default: warning
YAML

"$scratch/venv/bin/python" - "$tree" <<'PY'
import sys, pathlib, habluetooth, habluetooth.base_scanner as b
print("habluetooth", habluetooth.__version__, "from", pathlib.Path(b.__file__).name)
if not b.__file__.endswith((".so", ".pyd")):
    sys.exit("habluetooth is not compiled; check the Cython build")
PY
# Other integrations' requirement installs apply Home Assistant's package
# constraints, which would reinstall the pinned releases over this build and
# over anything its install upgraded (bleak, when habluetooth needs a newer one).
"$(dirname "$0")/pin_constraints.sh" "$scratch"
# The bluetooth integration pins habluetooth and bleak releases; without
# --skip-pip-packages Home Assistant installs them over this build at startup,
# or fails the integration when the pinned constraints rule them out.
echo "start with: $scratch/venv/bin/hass -c $scratch/config --skip-pip-packages habluetooth,bleak > $scratch/hass.out 2>&1"
