#!/usr/bin/env python3
"""Bounded SDK replay on actual Nano, reusing the verified isolated CPU runtime."""
import argparse,datetime,hashlib,json,re,shlex,subprocess,sys,tarfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--lab-root',type=Path,required=True)
p.add_argument('--control-path',type=Path,help='Existing authenticated private SSH master; defaults to lab-root/.local/ssh-nano-session/master')
p.add_argument('--runtime-evidence',type=Path,required=True);p.add_argument('--run',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1];lab=a.lab_root.resolve();sys.path.insert(0,str(lab/'tools'))
import lablib,labremote
from labprocess import run
old=json.loads(a.runtime_evidence.read_text());runtime=old['runtime_directory'];old_hash=old['archive_sha256']
if old['status']!='PASS_REAL_HW' or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]+',runtime) or not re.fullmatch('[0-9a-f]{64}',old_hash):raise ValueError('Verified runtime required')
stage=root/'.deps/nano/sdk-stage';out=root/'private/nano-sdk'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True,mode=0o700)
manifest=json.loads((root/'private/diagnostics/nano-sdk-staging.json').read_text())
for item in manifest['files']:
 file=stage/item['staged']
 if not file.is_file() or file.stat().st_size==0 or hashlib.sha256(file.read_bytes()).hexdigest()!=item['sha256']:
  raise ValueError('SDK staging incomplete or changed: '+item['staged'])
archive=out/'sdk.tar.gz'
with tarfile.open(archive,'w:gz',compresslevel=1) as tar:
 for f in sorted(stage.rglob('*')):
  if f.is_file():tar.add(f,arcname=str(f.relative_to(stage)))
size=archive.stat().st_size
if size>32*1024*1024:raise ValueError('SDK transfer limit 32MiB')
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
report={'status':'NOT_RUN','scope':'real Nano C++/Python synthetic SDK five-stream replay; not live camera','archive_bytes':size,'archive_sha256':digest,'commands':[]}
def record(command,**kwargs):
 r=run(command,**kwargs)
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
   directory=labremote.directory_from_output(prepare['stdout']);report['sdk_directory']=directory
   transfer=labremote.guard(c['serial'])+labremote.remote_lock(c['serial'])
   transfer+='d='+shlex.quote(directory)+'\n[ -d "$d" ] && [ ! -L "$d" ]\n[ "$(stat -c %u "$d")" = "$(id -u)" ]\n'
   transfer+='[ "$(df -Pk "$d" | awk \'NR==2 {print $4}\')" -gt 131072 ]\n[ ! -e "$d/sdk.tar.gz" ]\ncat > "$d/sdk.tar.gz"\n'
   transfer+='printf "%s  %s/sdk.tar.gz\\n" '+shlex.quote(digest)+' "$d" | sha256sum -c -\n'
   with archive.open('rb') as file:r=subprocess.run(lablib.ssh(c)+['sh -c '+shlex.quote(transfer)],stdin=file,capture_output=True,timeout=40)
   (out/'transfer.txt').write_bytes(r.stdout+r.stderr);report['transfer_exit']=r.returncode
   if r.returncode:raise lablib.Blocked('SDK transfer failed')
   payload='set -eu\ncd -- '+shlex.quote(directory)+'\numask 077\nulimit -c 0\nulimit -v 1048576\n'
   payload+='r='+shlex.quote(runtime)+'\n[ -d "$r" ] && [ ! -L "$r" ]\n'
   payload+='printf "%s  %s/runtime.tar.gz\\n" '+shlex.quote(old_hash)+' "$r" | sha256sum -c -\n'
   payload+='printf "%s  sdk.tar.gz\\n" '+shlex.quote(digest)+' | sha256sum -c -\ntar --no-same-owner -xzf sdk.tar.gz\n'
   payload+='''mkdir -p private/diagnostics build/tools tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/python:$PWD/src:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
loader="$r/runtime/ld-linux-aarch64.so.1"
libs="$PWD/lib:$r/runtime"
"$loader" --inhibit-cache --library-path "$libs" bin/t265-loopback-packets
"$loader" --inhibit-cache --library-path "$libs" bin/sdk-recording-roundtrip build/tools/synthetic.bag
"$loader" --inhibit-cache --library-path "$libs" "$r/python/bin/python3.12" -B tests/check_sdk_python.py
timeout --signal=TERM --kill-after=2 8 "$loader" --inhibit-cache --library-path "$libs" "$r/python/bin/python3.12" -B tests/check_sdk_notifications.py
timeout --signal=TERM --kill-after=2 8 "$loader" --inhibit-cache --library-path "$libs" "$r/python/bin/python3.12" -B tests/check_sdk_native_release.py
"$loader" --inhibit-cache --library-path "$libs" bin/rs-enumerate-devices > private/diagnostics/enumeration.txt
cat private/diagnostics/enumeration.txt
printf 'REBORN_NANO_SDK_REPLAY_PASS\\n'
'''
   report['payload_sha256']=hashlib.sha256(payload.encode()).hexdigest();(out/'execution.sh').write_text(payload)
   result=record(lablib.ssh(c)+['sh -s'],data=labremote.deploy(c['serial'],payload,seconds=60,observe=True),timeout=85)
   remote=labremote.directory_from_output(result['stdout']);report['execution_directory']=remote
   report['status']='PASS_REAL_HW' if result['exit_code']==0 and 'REBORN_NANO_SDK_REPLAY_PASS' in result['stdout'] else 'FAIL_REAL_HW'
   logs=record(lablib.ssh(c)+['sh -s'],data=labremote.retrieve(c['serial'],remote,report['payload_sha256'],observe=True),timeout=25)
   report['retrieval_exit']=logs['exit_code']
   if logs['exit_code']==0:
    for name,data in labremote.decode_logs(logs['stdout'],report['payload_sha256'],observe=True).items():(out/name).write_bytes(data)
   else:report['status']='FAIL_REAL_HW'
except lablib.Blocked as e:report.update(status='BLOCKED',reason=str(e))
except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as e:report.update(status='FAIL',reason=str(e))
(out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':report['status'],'report':str(out/'result.json'),'archive_bytes':size,'reason':report.get('reason')}))
sys.exit(0 if report['status']=='PASS_REAL_HW' or not a.run else 2)
