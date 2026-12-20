#!/usr/bin/env bash
# Headless ARM64 compatibility SDK; no Nano connection or system changes.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
LAB_ROOT=${1:?Pass the coordinated JetPack checkout path}
NOBLE="$LAB_ROOT/output/rootfs/noble-arm64/root"
SRC="$ROOT/.deps/src/librealsense-2.50.0"
mkdir -p private/build-logs
# Reuse exactly the tested baseline patches; experimental USB chunking is unnecessary for this probe.
for PATCH in "$ROOT"/patches/legacy/*.patch; do
    if patch --dry-run -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
        patch -p1 -d "$SRC" < "$PATCH"
    elif ! patch --dry-run --reverse -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
        echo "Patch does not apply: $PATCH" >&2; exit 1
    fi
done
timeout 120 "$LAB_ROOT/tools/with-env" cmake -S "$SRC" -B build/nano-sdk -G Ninja \
 -DCMAKE_TOOLCHAIN_FILE="$ROOT/config/noble-arm64.cmake" -DREBORN_LAB_ROOT="$LAB_ROOT" \
 -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$ROOT/install/nano-sdk" \
 -DLIBUSB_LIB="$NOBLE/usr/lib/aarch64-linux-gnu/libusb-1.0.so.0" \
 -DLIBUSB_INC="$ROOT/.deps/sysroot/usr/include/libusb-1.0" \
 -DREALSENSE_FIRMWARE_URL="file://$ROOT/.deps/firmware" \
 -DFORCE_RSUSB_BACKEND=ON -DBUILD_WITH_TM2=ON -DIMPORT_DEPTH_CAM_FW=ON \
 -DBUILD_EXAMPLES=OFF -DBUILD_GRAPHICAL_EXAMPLES=OFF -DBUILD_TOOLS=ON \
 -DBUILD_PYTHON_BINDINGS=OFF -DBUILD_WITH_CUDA=OFF -DBUILD_UNIT_TESTS=OFF \
 -DCHECK_FOR_UPDATES=OFF -DENABLE_CCACHE=OFF > private/build-logs/nano-sdk-configure.log 2>&1
if command -v rg >/dev/null; then
    rg -q 'src/tm2/tm-device.cpp' build/nano-sdk/build.ninja
else
    grep -q 'src/tm2/tm-device.cpp' build/nano-sdk/build.ninja
fi
timeout 1200 "$LAB_ROOT/tools/with-env" cmake --build build/nano-sdk --parallel "${JOBS:-3}" \
 --target realsense2 rs-enumerate-devices > private/build-logs/nano-sdk-build.log 2>&1
timeout 120 "$LAB_ROOT/tools/with-env" cmake -S . -B build/nano-tools -G Ninja \
 -DCMAKE_TOOLCHAIN_FILE="$ROOT/config/noble-arm64.cmake" -DREBORN_LAB_ROOT="$LAB_ROOT" \
 -DREBORN_BUILD_LEGACY_TOOLS=ON -DREBORN_SDK_BUILD="$ROOT/build/nano-sdk" \
 -DREBORN_LEGACY_LIBRARY="$ROOT/build/nano-sdk/librealsense2.so.2.50.0" -DCMAKE_BUILD_TYPE=Release \
 > private/build-logs/nano-tools-configure.log 2>&1
timeout 180 "$LAB_ROOT/tools/with-env" cmake --build build/nano-tools --parallel 2 \
 --target t265-smoke sdk-recording-roundtrip t265-loopback-packets > private/build-logs/nano-tools-build.log 2>&1
