#!/usr/bin/env python3
"""Reuse the user's existing JetPack lab identity, SSH and serial locks for a CPU-only probe.
No OS installation, driver change, camera movement or reboot. All device writes go to
labremote's unique /tmp/jetpack-lab.* directory. Run only after coordination.
"""
import argparse
import base64
import datetime
import hashlib
import io
import json
from pathlib import Path
import shlex
import sys
import tarfile

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--lab-root',type=Path,required=True)
p.add_argument('--control-path',type=Path,help='Existing authenticated private SSH master; defaults to lab-root/.local/ssh-nano-session/master')
p.add_argument('--run',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1]
lab=a.lab_root.resolve();sys.path.insert(0,str(lab/'tools'))
import lablib,labremote
from labprocess import run
out=root/'private/nano'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
out.mkdir(parents=True,exist_ok=False,mode=0o700)
report={'status':'NOT_RUN','scope':'stock Nano ARM64 CPU geometry/stereo only; not full Python modules or Nano GPU','commands':[]}
files=[root/'include/t265_reborn/geometry.hpp',root/'examples/geometry.cpp',root/'examples/nano_stereo.cpp']
files+=sorted((root/'private/nano-fixture').glob('*'))
archive=io.BytesIO()
with tarfile.open(fileobj=archive,mode='w:gz') as tar:
 for file in files:
  if file.parent.name=='nano-fixture':name='fixtures/'+file.name
  elif file.suffix=='.hpp':name='include/t265_reborn/'+file.name
  else:name=file.name
  tar.add(file,arcname=name)
blob=archive.getvalue();digest=hashlib.sha256(blob).hexdigest()
report['archive_sha256']=digest;report['archive_bytes']=len(blob)
report['source_sha256']={str(x.relative_to(root)):hashlib.sha256(x.read_bytes()).hexdigest() for x in files}
payload='set -eu\ncd -- "$(dirname -- "$0")"\nulimit -c 0\nulimit -v 524288\n'
payload+='printf %s '+shlex.quote(base64.b64encode(blob).decode())+' | base64 -d > probe.tar.gz\n'
payload+='printf "%s  probe.tar.gz\\n" '+shlex.quote(digest)+' | sha256sum -c -\ntar --no-same-owner -xzf probe.tar.gz\n'
payload+='''printf 'KERNEL='; uname -r
printf 'ARCH='; uname -m
printf 'COMPILER='; g++ -dumpversion
printf 'OPENCV='; pkg-config --modversion opencv4
python3 - <<'PY'
import hashlib,json
from pathlib import Path
m=json.loads(Path('fixtures/manifest.json').read_text())
for x in m['files']:
 assert hashlib.sha256((Path('fixtures')/x['path']).read_bytes()).hexdigest()==x['sha256']
print('FIXTURE_HASHES=PASS')
PY
timeout 12 g++ -std=c++17 -O2 -Iinclude geometry.cpp -o geometry
./geometry
timeout 25 g++ -std=c++17 -O2 -Iinclude nano_stereo.cpp $(pkg-config --cflags --libs opencv4) -o nano-stereo
for repeat in 1 2 3; do
 ./nano-stereo fixtures 30 32
 ./nano-stereo fixtures 30 16
done
printf 'REBORN_NANO_CPU_PASS\\n'
'''
report['payload_sha256']=hashlib.sha256(payload.encode()).hexdigest()
(out/'probe-payload.sh').write_text(payload)
def record(cmd,**kwargs):
 result=run(cmd,**kwargs)
 for stream in ('stdout','stderr'):(out/f"{len(report['commands']):02d}-{stream}.txt").write_text(result[stream])
 report['commands'].append({k:v for k,v in result.items() if k not in ('stdout','stderr')})
 return result
try:
 if a.run:
  c=lablib.config(lab/'.local/nano.json')
  c['control_path']=lablib.control_socket(a.control_path or lab/'.local/ssh-nano-session/master')
  report['control_path']=c['control_path']
  with lablib.lock(c['serial']):
   result=record(lablib.ssh(c)+['sh -s'],data=labremote.IDENTITY,timeout=20)
   if result['exit_code']:raise lablib.Blocked('Nano identity query unavailable')
   lablib.verify(result['stdout'],c['serial'])
   result=record(lablib.ssh(c)+['sh -s'],data=labremote.deploy(c['serial'],payload,seconds=60,observe=True),timeout=90)
   report['remote_directory']=labremote.directory_from_output(result['stdout'])
   report['status']='PASS_REAL_HW' if result['exit_code']==0 and 'REBORN_NANO_CPU_PASS' in result['stdout'] else 'FAIL_REAL_HW'
   logs=record(lablib.ssh(c)+['sh -s'],data=labremote.retrieve(c['serial'],report['remote_directory'],report['payload_sha256'],observe=True),timeout=20)
   report['retrieval_exit']=logs['exit_code']
   if logs['exit_code']==0:
    for name,data in labremote.decode_logs(logs['stdout'],report['payload_sha256'],observe=True).items():(out/name).write_bytes(data)
   else:report['status']='FAIL_REAL_HW'
except lablib.Blocked as error:report.update(status='BLOCKED',reason=str(error))
except (OSError,ValueError,RuntimeError) as error:report.update(status='FAIL',reason=str(error))
(out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':report['status'],'report':str(out/'result.json'),'reason':report.get('reason'),'archive_bytes':len(blob)}))
sys.exit(0 if report['status']=='PASS_REAL_HW' or not a.run else 2)
