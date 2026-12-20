#!/usr/bin/env python3
"""Run the optional geometry stage using an existing verified Nano CPU runtime."""
import argparse,base64,datetime,hashlib,io,json,re,shlex,sys,tarfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--lab-root',type=Path,required=True);p.add_argument('--runtime-evidence',type=Path,required=True)
p.add_argument('--control-path',type=Path,help='Existing authenticated private SSH master; defaults to lab-root/.local/ssh-nano-session/master')
p.add_argument('--run',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1];lab=a.lab_root.resolve();sys.path.insert(0,str(lab/'tools'))
import lablib,labremote
from labprocess import run
runtime=json.loads(a.runtime_evidence.read_text());directory=runtime['runtime_directory'];archive_hash=runtime['archive_sha256']
if runtime['status']!='PASS_REAL_HW' or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]+',directory):raise ValueError('Verified runtime evidence required')
if not re.fullmatch('[0-9a-f]{64}',archive_hash):raise ValueError('Invalid runtime archive hash')
out=root/'private/nano-gpu'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True,mode=0o700)
content=io.BytesIO();files=[(root/'build/cuda/depth.sm53.cubin','depth.sm53.cubin'),(root/'experiments/cuda_depth_probe.py','probe.py')]
files += [(f,str(f.relative_to(root))) for f in sorted((root/'src/t265_reborn').glob('*.py'))]
for name in ('librt.so.1','libdl.so.2'):
 files.append((lab/'output/rootfs/noble-arm64/root/usr/lib/aarch64-linux-gnu'/name,'gpu-runtime/'+name))
with tarfile.open(fileobj=content,mode='w:gz') as tar:
 for file,name in files:tar.add(file,arcname=name)
blob=content.getvalue();digest=hashlib.sha256(blob).hexdigest()
if len(blob)>1024*1024:raise ValueError('GPU source archive limit 1MiB')
payload='set -eu\ncd -- "$(dirname -- "$0")"\numask 077\nulimit -c 0\n'
payload+='r='+shlex.quote(directory)+'\n[ -d "$r" ] && [ ! -L "$r" ]\n'
payload+='printf "%s  %s/runtime.tar.gz\\n" '+shlex.quote(archive_hash)+' "$r" | sha256sum -c -\n'
payload+='printf %s '+shlex.quote(base64.b64encode(blob).decode())+' | base64 -d > gpu.tar.gz\n'
payload+='printf "%s  gpu.tar.gz\\n" '+shlex.quote(digest)+' | sha256sum -c -\ntar --no-same-owner -xzf gpu.tar.gz\n'
payload+='''mkdir -p private tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/src:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$PWD/gpu-runtime:$r/runtime:/usr/lib/aarch64-linux-gnu/tegra:/usr/lib/aarch64-linux-gnu" "$r/python/bin/python3.12" -B probe.py depth.sm53.cubin "$r/recording" private/gpu-edge
'''
report={'status':'NOT_RUN','scope':'Nano GPU geometry stage with CPU SGBM/OctoMap, stock CUDA Driver API; no BSP changes',
 'runtime_archive_sha256':archive_hash,'archive_bytes':len(blob),'archive_sha256':digest,'payload_sha256':hashlib.sha256(payload.encode()).hexdigest(),
 'files_sha256':{name:hashlib.sha256(file.read_bytes()).hexdigest() for file,name in files},'commands':[]}
(out/'execution.sh').write_text(payload)
def record(command,**kwargs):
 result=run(command,**kwargs)
 for stream in ('stdout','stderr'):(out/f"{len(report['commands']):02d}-{stream}.txt").write_text(result[stream])
 report['commands'].append({k:v for k,v in result.items() if k not in ('stdout','stderr')});return result
try:
 if a.run:
  c=lablib.config(lab/'.local/nano.json');c['control_path']=lablib.control_socket(a.control_path or lab/'.local/ssh-nano-session/master')
  report['control_path']=c['control_path']
  with lablib.lock(c['serial']):
   identity=record(lablib.ssh(c)+['sh -s'],data=labremote.IDENTITY,timeout=20)
   if identity['exit_code']:raise lablib.Blocked('Identity query failed')
   lablib.verify(identity['stdout'],c['serial'])
   result=record(lablib.ssh(c)+['sh -s'],data=labremote.deploy(c['serial'],payload,seconds=60,observe=True),timeout=85)
   remote=labremote.directory_from_output(result['stdout']);report['execution_directory']=remote
   report['status']='PASS_REAL_HW' if result['exit_code']==0 and 'REBORN_NANO_GPU_GEOMETRY_PASS' in result['stdout'] else 'FAIL_REAL_HW'
   logs=record(lablib.ssh(c)+['sh -s'],data=labremote.retrieve(c['serial'],remote,report['payload_sha256'],observe=True),timeout=25)
   report['retrieval_exit']=logs['exit_code']
   if logs['exit_code']==0:
    for name,data in labremote.decode_logs(logs['stdout'],report['payload_sha256'],observe=True).items():(out/name).write_bytes(data)
   else:report['status']='FAIL_REAL_HW'
except lablib.Blocked as error:report.update(status='BLOCKED',reason=str(error))
except (OSError,ValueError,RuntimeError) as error:report.update(status='FAIL',reason=str(error))
(out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':report['status'],'report':str(out/'result.json'),'reason':report.get('reason')}))
sys.exit(0 if report['status']=='PASS_REAL_HW' or not a.run else 2)
