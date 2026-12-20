#!/usr/bin/env bash
# One explicit SDK per process. Run from this repository or any directory.
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
PREFIX="$ROOT/install/legacy-2.50.0"
TOOL=${1:-realsense-viewer}
if (($#)); then shift; fi
case "$TOOL" in realsense-viewer|rs-enumerate-devices|rs-record|rs-convert) ;; *) echo 'Unsupported tool' >&2; exit 2;; esac
mkdir -p "$ROOT/private/viewer"
export T265_REBORN_CONFIG_FILE="$ROOT/private/viewer/realsense-config.json"
export LD_LIBRARY_PATH="$PREFIX/lib"
exec "$PREFIX/bin/$TOOL" "$@"
