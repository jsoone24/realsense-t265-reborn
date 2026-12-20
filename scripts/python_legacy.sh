#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export PYTHONPATH="$ROOT/install/legacy-2.50.0/python:$ROOT/src:$ROOT/build/native"
export LD_LIBRARY_PATH="$ROOT/install/legacy-2.50.0/lib"
export PYTHONDONTWRITEBYTECODE=1
exec "$ROOT/.venv/bin/python" "$@"
