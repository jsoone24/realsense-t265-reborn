#!/usr/bin/env bash
# Local-only build; fetching dependencies is a separate, explicit step.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
VERSION=${1:-2.50.0}
JOBS=${JOBS:-4}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
case "$VERSION" in 2.50.0) ;; *) echo 'Only the tested 2.50.0 patch set is supported by this recipe' >&2; exit 2;; esac
SRC="$ROOT/.deps/src/librealsense-$VERSION"
BUILD="$ROOT/build/legacy-$VERSION"
PREFIX="$ROOT/install/legacy-$VERSION"
test -d "$SRC"
mkdir -p "$BUILD" private/build-logs
for PATCH in "$ROOT"/patches/legacy/*.patch; do
    test -f "$PATCH" || continue
    if patch --dry-run -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
        patch -p1 -d "$SRC" < "$PATCH"
    elif ! patch --dry-run --reverse -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
        echo "Patch does not apply: $PATCH" >&2; exit 1
    fi
done
if [[ ${REBORN_ENABLE_CHUNKED_BOOT_PATCH:-0} == 1 ]]; then
    for PATCH in "$ROOT"/patches/experimental/*.patch; do
        if patch --dry-run -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
            patch -p1 -d "$SRC" < "$PATCH"
        elif ! patch --dry-run --reverse -p1 -d "$SRC" < "$PATCH" >/dev/null 2>&1; then
            echo "Experimental patch does not apply: $PATCH" >&2; exit 1
        fi
    done
fi
timeout 120 cmake -S "$SRC" -B "$BUILD" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DCMAKE_PREFIX_PATH="$ROOT/.deps/sysroot/usr" \
    -DCMAKE_BUILD_RPATH="$ROOT/.deps/sysroot/usr/lib/x86_64-linux-gnu" \
    -DLIBUSB_LIB=/usr/lib/x86_64-linux-gnu/libusb-1.0.so.0 \
    -DLIBUSB_INC="$ROOT/.deps/sysroot/usr/include/libusb-1.0" \
    -DREALSENSE_FIRMWARE_URL="file://$ROOT/.deps/firmware" \
    -DFORCE_RSUSB_BACKEND=ON -DBUILD_WITH_TM2=ON -DIMPORT_DEPTH_CAM_FW=ON \
    -DBUILD_EXAMPLES=ON -DBUILD_GRAPHICAL_EXAMPLES=ON -DBUILD_TOOLS=ON \
    -DBUILD_PYTHON_BINDINGS=OFF -DBUILD_WITH_CUDA=OFF \
    -DBUILD_UNIT_TESTS=OFF -DCHECK_FOR_UPDATES=OFF -DENABLE_CCACHE=OFF \
    2>&1 | tee "private/build-logs/configure-$VERSION-$STAMP.log"
# A successful build without TM2 is explicitly not an acceptable baseline.
grep -q 'src/tm2/tm-device.cpp' "$BUILD/build.ninja"
timeout 1200 cmake --build "$BUILD" --parallel "$JOBS" --target \
    realsense2 realsense-viewer rs-enumerate-devices rs-record rs-convert \
    2>&1 | tee "private/build-logs/build-$VERSION-$STAMP.log"
