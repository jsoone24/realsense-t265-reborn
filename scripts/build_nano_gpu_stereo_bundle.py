#!/usr/bin/env python3
"""Build a hash-pinned Nano bundle for experiments/gpu_stereo_compare.py.

Local packaging only: no SSH, device or Nano access. The Lead deploys and runs
the bundle with the existing verified Nano runtime (same loader pattern as
scripts/nano_gpu_probe.py). Contents: sm_53 stereo cubin, experiment script,
t265_reborn sources, native/stereo.cu (for hash identity) and run.sh. Optional
--lab-root adds the two loader libraries nano_gpu_probe.py ships.
"""
import argparse
import datetime
import hashlib
import io
import json
from pathlib import Path
import tarfile

RUN_SH='''#!/bin/sh
# Usage: sh run.sh RUNTIME_DIR INPUT_RECORDING OUTPUT_DIR [extra gpu_stereo_compare args]
# RUNTIME_DIR is the verified Nano runtime (python/, runtime/, modules/ with _native).
set -eu
cd -- "$(dirname -- "$0")"
umask 077
ulimit -c 0
r=$1; input=$2; output=$3; shift 3
[ -d "$r" ] && [ ! -L "$r" ]
sha256sum -c MANIFEST.sha256
mkdir -p tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/src:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
# No ulimit -v: CUDA context creation reserves large virtual ranges. Wall-clock
# bound comes from timeout and the script's own --timeout-s deadline.
exec timeout 1000 "$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache \\
  --library-path "$PWD/gpu-runtime:$r/runtime:/usr/lib/aarch64-linux-gnu/tegra:/usr/lib/aarch64-linux-gnu" \\
  "$r/python/bin/python3.12" -B experiments/gpu_stereo_compare.py \\
  --input "$input" --output "$output" --cubin-dir cuda --threads 1 --timeout-s 900 "$@"
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output-root',type=Path,default=None,help='Default: <repo>/private/nano-gpu-stereo-bundle')
    p.add_argument('--lab-root',type=Path,default=None,help='Optional jetpack-nano-reborn root for loader libs')
    a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    cubin=root/'build/cuda/stereo.sm53.cubin'
    if not cubin.exists():raise SystemExit('Build first: scripts/build_cuda_stereo.sh NVCC 53')
    files=[(cubin,'cuda/stereo.sm53.cubin'),(root/'experiments/gpu_stereo_compare.py','experiments/gpu_stereo_compare.py'),
           (root/'native/stereo.cu','native/stereo.cu')]
    files+=[(f,str(f.relative_to(root))) for f in sorted((root/'src/t265_reborn').glob('*.py'))]
    if a.lab_root:
        for name in ('librt.so.1','libdl.so.2'):
            files.append((a.lab_root/'output/rootfs/noble-arm64/root/usr/lib/aarch64-linux-gnu'/name,'gpu-runtime/'+name))
    hashes={name:hashlib.sha256(path.read_bytes()).hexdigest() for path,name in files}
    manifest=''.join(f'{digest}  {name}\n' for name,digest in hashes.items())
    content=io.BytesIO()
    with tarfile.open(fileobj=content,mode='w:gz') as tar:
        for path,name in files:tar.add(path,arcname=name)
        for name,text,mode in (('MANIFEST.sha256',manifest,0o644),('run.sh',RUN_SH,0o755)):
            data=text.encode();info=tarfile.TarInfo(name);info.size=len(data);info.mode=mode
            tar.addfile(info,io.BytesIO(data))
    blob=content.getvalue()
    if len(blob)>2*1024*1024:raise SystemExit('Bundle exceeds 2MiB')
    out=(a.output_root or root/'private/nano-gpu-stereo-bundle')/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out.mkdir(parents=True,mode=0o700)
    (out/'bundle.tar.gz').write_bytes(blob)
    spec={'bundle':'bundle.tar.gz','bundle_sha256':hashlib.sha256(blob).hexdigest(),'bundle_bytes':len(blob),
          'files_sha256':hashes,'run_sh_sha256':hashlib.sha256(RUN_SH.encode()).hexdigest(),
          'loader_libs_included':bool(a.lab_root),
          'run':'sh run.sh RUNTIME_DIR INPUT_RECORDING OUTPUT_DIR --frames 30 --warmup 2 --profiles edge',
          'requires':'verified Nano runtime with numpy/cv2/_native(OctoMap); stock CUDA Driver API (libcuda); no libcudart',
          'scope':'Lead-only Nano execution; this builder performs no SSH/device access'}
    (out/'bundle-spec.json').write_text(json.dumps(spec,indent=2)+'\n')
    print(json.dumps({'bundle':str(out/'bundle.tar.gz'),'sha256':spec['bundle_sha256'],'bytes':len(blob)}))


if __name__=='__main__':
    main()
