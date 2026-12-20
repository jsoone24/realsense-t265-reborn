#!/usr/bin/env bash
# Compile the optional CUDA stereo stages to device machine code only (cubin,
# loaded through the CUDA Driver API; no libcudart, no PTX JIT on the device).
# Never installs CUDA or a driver.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
NVCC=${1:?Pass an existing pinned nvcc executable}
ARCH=${2:-53}
case "$ARCH" in 53|86) ;; *) echo 'Verified targets are Nano sm_53 and RTX3070 sm_86' >&2; exit 2;; esac
mkdir -p build/cuda private/build-logs
"$NVCC" --version > "private/build-logs/cuda-stereo-sm$ARCH-version.txt"
# -fmad=false keeps float geometry reproducible against the CPU references.
timeout 180 "$NVCC" -arch="sm_$ARCH" -cubin -O3 -fmad=false -Wno-deprecated-gpu-targets \
 native/stereo.cu -o "build/cuda/stereo.sm$ARCH.cubin" \
 > "private/build-logs/cuda-stereo-sm$ARCH-compile.txt" 2>&1
sha256sum "$NVCC" native/stereo.cu "build/cuda/stereo.sm$ARCH.cubin" \
 > "private/build-logs/cuda-stereo-sm$ARCH-hashes.txt"
cat "private/build-logs/cuda-stereo-sm$ARCH-hashes.txt"
