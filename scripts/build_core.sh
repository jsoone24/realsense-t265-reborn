#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
pybind_dir="$ROOT/.deps/src/pybind11-2.13.6/tools"
if [[ ! -f "$pybind_dir/pybind11Config.cmake" ]]; then
    pybind_dir=$("$ROOT/.venv/bin/python" -m pybind11 --cmakedir)
fi
timeout 120 cmake -S . -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release \
 -DREBORN_BUILD_PYTHON=ON -DPython_EXECUTABLE="$ROOT/.venv/bin/python" \
 -Dpybind11_DIR="$pybind_dir"
timeout 180 cmake --build build/native --parallel 2
timeout 60 ctest --test-dir build/native --output-on-failure
# Make the editable CPU package usable from another working directory in this venv.
.venv/bin/python - <<'PY'
from pathlib import Path
import sysconfig
root=Path.cwd()
site=Path(sysconfig.get_path('purelib')).resolve()
if not site.is_relative_to(root/'.venv'):
    raise RuntimeError('Refusing to write outside project venv')
(site/'t265_reborn_native.pth').write_text(str(root/'build/native')+'\n')
PY
