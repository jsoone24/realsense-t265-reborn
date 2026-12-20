#!/usr/bin/env bash
# Cross-build only the public native CPU module, using the coordinated lab toolchain.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
LAB_ROOT=${1:?Pass the JetPack Resurrection checkout path}
NOBLE="$LAB_ROOT/output/rootfs/noble-arm64/root"
NANO_SYSROOT="$ROOT/.deps/nano/sysroot"
test -x "$LAB_ROOT/tools/with-env"
test -f "$NOBLE/usr/lib/aarch64-linux-gnu/libc.so.6"
mkdir -p .deps/nano/stage/modules private/build-logs
timeout 180 "$LAB_ROOT/tools/with-env" aarch64-linux-gnu-g++ \
 --sysroot="$NOBLE" -std=c++17 -O2 -shared -fPIC -DREBORN_HAVE_OCTOMAP \
 -Iinclude -I.deps/src/pybind11-2.13.6/include \
 -I"$NANO_SYSROOT/usr/include/python3.12" -I"$NANO_SYSROOT/usr/include/aarch64-linux-gnu/python3.12" \
 -I"$NANO_SYSROOT/usr/include" native/bindings.cpp \
 -L"$NANO_SYSROOT/usr/lib/aarch64-linux-gnu" -L"$NOBLE/usr/lib/aarch64-linux-gnu" \
 -Wl,-rpath-link,"$NOBLE/usr/lib/aarch64-linux-gnu" -loctomap -loctomath \
 -o .deps/nano/stage/modules/_native.cpython-312-aarch64-linux-gnu.so \
 > private/build-logs/build-nano-native.log 2>&1
python3 -B scripts/stage_nano_runtime.py --noble-root "$NOBLE"
