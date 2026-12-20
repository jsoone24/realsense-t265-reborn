#!/usr/bin/env bash
# Compile device machine code only; never installs CUDA or a driver.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
NVCC=${1:?Pass an existing pinned nvcc executable}
ARCH=${2:-53}
case "$ARCH" in 53|86) ;; *) echo 'Verified targets are Nano sm_53 and RTX3070 sm_86' >&2; exit 2;; esac
mkdir -p build/cuda private/build-logs
"$NVCC" --version > "private/build-logs/cuda-sm$ARCH-version.txt"
timeout 120 "$NVCC" -arch="sm_$ARCH" -cubin native/depth.cu -o "build/cuda/depth.sm$ARCH.cubin" \
 > "private/build-logs/cuda-sm$ARCH-compile.txt" 2>&1
sha256sum "$NVCC" native/depth.cu "build/cuda/depth.sm$ARCH.cubin" > "private/build-logs/cuda-sm$ARCH-hashes.txt"
