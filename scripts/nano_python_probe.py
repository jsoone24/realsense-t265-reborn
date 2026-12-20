#!/usr/bin/env python3
"""Bounded full CPU replay in an isolated Noble/CPython3.12 Nano scratch tree.
Reuses the other project's verified identity/SSH/locks. No host or device OS install.
"""
import argparse,datetime,hashlib,json,os,shlex,shutil,subprocess,sys,tarfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--lab-root',type=Path,required=True)
p.add_argument('--control-path',type=Path,help='Existing authenticated private SSH master; defaults to lab-root/.local/ssh-nano-session/master')
p.add_argument('--run',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1];lab=a.lab_root.resolve();sys.path.insert(0,str(lab/'tools'))
import lablib,labremote
from labprocess import run
out=root/'private/nano-python'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True,mode=0o700)
stage=root/'.deps/nano/stage'
shutil.copytree(root/'src/t265_reborn',stage/'modules/t265_reborn',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
(stage/'tests').mkdir(exist_ok=True);shutil.copy2(root/'tests/test_pipeline.py',stage/'tests/test_pipeline.py')
shutil.copytree(root/'private/synthetic-pilot',stage/'recording',dirs_exist_ok=True)
probe='''import json,platform,resource,unittest
from pathlib import Path
import cv2,numpy
cv2.setNumThreads(1)
print(json.dumps({'python':platform.python_version(),'machine':platform.machine(),'numpy':numpy.__version__,'opencv':cv2.__version__,'backend':'CPU'}),flush=True)
tests=unittest.defaultTestLoader.discover('tests',pattern='test_pipeline.py')
result=unittest.TextTestRunner(verbosity=2).run(tests)
if not result.wasSuccessful() or result.skipped:raise RuntimeError('Processing regression failed or skipped')
from t265_reborn.recording import RecordingSource
from t265_reborn.pipeline import run
for repeat in range(3):
 for profile in ('desktop','edge'):
  summary=run(RecordingSource('recording'),'private/'+profile+'-'+str(repeat),profile=profile,max_frames=30)
  summary['repeat']=repeat;summary['maxrss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
  print('REPLAY='+json.dumps(summary),flush=True)
print('REBORN_NANO_PYTHON_CPU_PASS',flush=True)
'''
(stage/'probe.py').write_text(probe)
archive=out/'runtime.tar.gz'
with tarfile.open(archive,'w:gz',compresslevel=1) as tar:
 for file in sorted(stage.rglob('*')):
  if file.is_file():tar.add(file,arcname=str(file.relative_to(stage)))
size=archive.stat().st_size
if size>110*1024*1024:raise ValueError('Archive exceeds 110MiB local transfer budget')
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
report={'status':'NOT_RUN','archive_sha256':digest,'archive_bytes':size,'scope':'REAL_NANO CPU isolated Noble userspace, stock kernel; no GPU/camera/boot claim','commands':[]}
def record(cmd,**kwargs):
 r=run(cmd,**kwargs)
 for stream in ('stdout','stderr'):(out/f"{len(report['commands']):02d}-{stream}.txt").write_text(r[stream])
 report['commands'].append({k:v for k,v in r.items() if k not in ('stdout','stderr')});return r
try:
 if a.run:
  c=lablib.config(lab/'.local/nano.json');c['control_path']=lablib.control_socket(a.control_path or lab/'.local/ssh-nano-session/master')
  report['control_path']=c['control_path']
  with lablib.lock(c['serial']):
   identity=record(lablib.ssh(c)+['sh -s'],data=labremote.IDENTITY,timeout=20)
   if identity['exit_code']:raise lablib.Blocked('Identity query failed')
   lablib.verify(identity['stdout'],c['serial'])
   prepare=record(lablib.ssh(c)+['sh -s'],data=labremote.deploy(c['serial'],'set -eu\ncd -- "$(dirname -- "$0")"\ndf -Pk .\n',seconds=5),timeout=20)
   if prepare['exit_code']:raise lablib.Blocked('Scratch preparation failed')
   directory=labremote.directory_from_output(prepare['stdout']);report['runtime_directory']=directory
   # Transfer raw bytes on stdin, avoiding enormous shell literals/base64 allocations.
   transfer=labremote.guard(c['serial'])+labremote.remote_lock(c['serial'])
   transfer+='d='+shlex.quote(directory)+'\n[ -d "$d" ] && [ ! -L "$d" ]\n[ "$(stat -c %u "$d")" = "$(id -u)" ]\n'
   transfer+='[ "$(df -Pk "$d" | awk \'NR==2 {print $4}\')" -gt 524288 ]\n[ ! -e "$d/runtime.tar.gz" ]\ncat > "$d/runtime.tar.gz"\n'
   transfer+='printf "%s  %s/runtime.tar.gz\\n" '+shlex.quote(digest)+' "$d" | sha256sum -c -\n'
   command=lablib.ssh(c)+['sh -c '+shlex.quote(transfer)]
   with archive.open('rb') as file:r=subprocess.run(command,stdin=file,capture_output=True,timeout=60)
   (out/'transfer.txt').write_bytes(r.stdout+r.stderr);report['transfer_exit']=r.returncode
   if r.returncode:raise lablib.Blocked('Runtime transfer failed')
   payload='set -eu\ncd -- '+shlex.quote(directory)+'\numask 077\nulimit -c 0\nulimit -v 1048576\n'
   payload+='printf "%s  runtime.tar.gz\\n" '+shlex.quote(digest)+' | sha256sum -c -\ntar --no-same-owner -xzf runtime.tar.gz\n'
   payload+='''mkdir -p private tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$PWD/python" PYTHONPATH="$PWD/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$PWD/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$PWD/runtime" "$PWD/python/bin/python3.12" -B probe.py
'''
   report['payload_sha256']=hashlib.sha256(payload.encode()).hexdigest();(out/'execution.sh').write_text(payload)
   result=record(lablib.ssh(c)+['sh -s'],data=labremote.deploy(c['serial'],payload,seconds=60,observe=True),timeout=90)
   remote=labremote.directory_from_output(result['stdout']);report['execution_directory']=remote
   report['status']='PASS_REAL_HW' if result['exit_code']==0 and 'REBORN_NANO_PYTHON_CPU_PASS' in result['stdout'] else 'FAIL_REAL_HW'
   logs=record(lablib.ssh(c)+['sh -s'],data=labremote.retrieve(c['serial'],remote,report['payload_sha256'],observe=True),timeout=25)
   report['retrieval_exit']=logs['exit_code']
   if logs['exit_code']==0:
    for name,data in labremote.decode_logs(logs['stdout'],report['payload_sha256'],observe=True).items():(out/name).write_bytes(data)
   else:report['status']='FAIL_REAL_HW'
except lablib.Blocked as error:report.update(status='BLOCKED',reason=str(error))
except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as error:report.update(status='FAIL',reason=str(error))
(out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':report['status'],'report':str(out/'result.json'),'archive_bytes':size,'reason':report.get('reason')}))
sys.exit(0 if report['status']=='PASS_REAL_HW' or not a.run else 2)
