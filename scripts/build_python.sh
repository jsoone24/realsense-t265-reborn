#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
SRC="$ROOT/.deps/src/librealsense-2.50.0"
for PATCH in "$ROOT"/patches/python/*.patch; do
if patch --dry-run -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
    patch -p1 -d "$SRC" < "$PATCH"
elif ! patch --dry-run --reverse -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
    echo 'Python patch no longer applies' >&2; exit 1
fi
done
timeout 120 cmake -S "$SRC" -B build/legacy-2.50.0 \
    -DBUILD_PYTHON_BINDINGS=ON -DREBORN_PYBIND11_SOURCE="$ROOT/.deps/src/pybind11-2.13.6" \
    -DPython_EXECUTABLE="$ROOT/.venv/bin/python" \
    -DPYTHON_EXECUTABLE="$ROOT/.venv/bin/python" \
    -DPYTHON_INSTALL_DIR="$ROOT/install/legacy-2.50.0/python" \
    2>&1 | tee private/build-logs/configure-python.log
timeout 1200 cmake --build build/legacy-2.50.0 --target pyrealsense2 --parallel "${JOBS:-2}" \
    2>&1 | tee private/build-logs/build-python.log
