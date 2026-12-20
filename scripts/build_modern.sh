#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
mkdir -p private/build-logs
# The same real recording reproduces the reopen duplication in both SDKs.
# Keep one reviewed patch instead of maintaining divergent implementations.
PATCH="$ROOT/patches/legacy/0006-playback-reopen-deduplicate.patch"
SRC="$ROOT/.deps/src/librealsense-2.58.4"
if patch --dry-run -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
    patch -p1 -d "$SRC" < "$PATCH"
elif ! patch --dry-run --reverse -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
    echo "Shared playback patch does not apply" >&2; exit 1
fi
timeout 120 cmake -S .deps/src/librealsense-2.58.4 -B build/modern-2.58.4 -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$ROOT/install/modern-2.58.4" \
    -DCMAKE_PREFIX_PATH="$ROOT/.deps/sysroot/usr" -DUSE_EXTERNAL_NLOHMANN_JSON=ON \
    -DLIBUSB_LIB=/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0 \
    -DLIBUSB_INC="$ROOT/.deps/sysroot/usr/include/libusb-1.0" \
    -DFORCE_RSUSB_BACKEND=ON -DBUILD_EXAMPLES=OFF -DBUILD_TOOLS=ON \
    -DBUILD_GRAPHICAL_EXAMPLES=OFF -DBUILD_GLSL_EXTENSIONS=OFF \
    -DBUILD_WITH_DDS=OFF -DBUILD_ROSBAG2=OFF -DCHECK_FOR_UPDATES=OFF -DENABLE_CCACHE=OFF \
    2>&1 | tee private/build-logs/configure-modern.log
timeout 1200 cmake --build build/modern-2.58.4 --parallel "${JOBS:-2}" \
    --target realsense2 rs-enumerate-devices 2>&1 | tee private/build-logs/build-modern.log
