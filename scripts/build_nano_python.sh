#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
LAB_ROOT=${1:?Pass the coordinated JetPack checkout path}
NOBLE="$LAB_ROOT/output/rootfs/noble-arm64/root"
SRC="$ROOT/.deps/src/librealsense-2.50.0"
for PATCH in "$ROOT"/patches/python/*.patch; do
    if patch --dry-run -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
        patch -p1 -d "$SRC" < "$PATCH"
    elif ! patch --dry-run --reverse -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
        echo "Python patch does not apply: $PATCH" >&2; exit 1
    fi
done
timeout 120 "$LAB_ROOT/tools/with-env" cmake -S "$SRC" -B build/nano-sdk \
 -DBUILD_PYTHON_BINDINGS=ON -DREBORN_PYBIND11_SOURCE="$ROOT/.deps/src/pybind11-2.13.6" \
 -DREBORN_PYTHON_EXTRA_INCLUDE="$ROOT/.deps/nano/sysroot/usr/include" \
 -DPython_EXECUTABLE="$ROOT/.venv/bin/python" \
 -DPython_INCLUDE_DIR="$ROOT/.deps/nano/sysroot/usr/include/python3.12" \
 -DPython_LIBRARY="$NOBLE/usr/lib/aarch64-linux-gnu/libpython3.12.so.1.0" \
 -DPYTHON_MODULE_EXTENSION=.cpython-312-aarch64-linux-gnu.so \
 -DPYTHON_MODULE_DEBUG_POSTFIX= -DPYTHON_IS_DEBUG=0 \
 -DPYTHON_INSTALL_DIR="$ROOT/install/nano-sdk/python" \
 > private/build-logs/nano-python-configure.log 2>&1
timeout 900 "$LAB_ROOT/tools/with-env" cmake --build build/nano-sdk --parallel "${JOBS:-2}" \
 --target pyrealsense2 > private/build-logs/nano-python-build.log 2>&1
