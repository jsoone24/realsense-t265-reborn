#!/usr/bin/env python3
"""Final bounded regression of current Python code against verified Nano runtimes."""
import argparse,base64,datetime,hashlib,io,json,re,shlex,sys,tarfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--lab-root',type=Path,required=True)
p.add_argument('--cpu-evidence',type=Path,required=True);p.add_argument('--sdk-evidence',type=Path,required=True)
p.add_argument('--control-path',type=Path,help='Existing authenticated private SSH master; defaults to lab-root/.local/ssh-nano-session/master')
p.add_argument('--run',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1];lab=a.lab_root.resolve();sys.path.insert(0,str(lab/'tools'))
import lablib,labremote
from labprocess import run
cpu=json.loads(a.cpu_evidence.read_text());sdk=json.loads(a.sdk_evidence.read_text())
for d,k in ((cpu,'runtime_directory'),(sdk,'sdk_directory')):
 if d['status']!='PASS_REAL_HW' or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]+',d[k]) or not re.fullmatch('[0-9a-f]{64}',d['archive_sha256']):raise ValueError('Successful runtime evidence required')
files=list((root/'src/t265_reborn').glob('*.py'))+[root/'tests/test_pipeline.py',root/'tests/test_compute_budget.py',root/'tests/check_sdk_python.py',root/'tests/test_sdk_entry.py',root/'tests/check_sdk_source_entry.py']
blob=io.BytesIO()
with tarfile.open(fileobj=blob,mode='w:gz') as tar:
 for f in sorted(files):tar.add(f,arcname=str(f.relative_to(root)))
data=blob.getvalue()
if len(data)>256*1024:raise ValueError('Final source archive budget exceeded')
out=root/'private/nano-final'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True,mode=0o700)
payload='set -eu\ncd -- "$(dirname -- "$0")"\numask 077\nulimit -c 0\nulimit -v 1048576\n'
payload+='r='+shlex.quote(cpu['runtime_directory'])+'\ns='+shlex.quote(sdk['sdk_directory'])+'\n'
payload+='printf "%s  %s/runtime.tar.gz\\n" '+shlex.quote(cpu['archive_sha256'])+' "$r" | sha256sum -c -\n'
payload+='printf "%s  %s/sdk.tar.gz\\n" '+shlex.quote(sdk['archive_sha256'])+' "$s" | sha256sum -c -\n'
payload+='printf %s '+shlex.quote(base64.b64encode(data).decode())+' | base64 -d > code.tar.gz\n'
payload+='printf "%s  code.tar.gz\\n" '+shlex.quote(hashlib.sha256(data).hexdigest())+' | sha256sum -c -\ntar --no-same-owner -xzf code.tar.gz\n'
payload+='''mkdir -p private/diagnostics build/tools tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/src:$s/python:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
loader="$r/runtime/ld-linux-aarch64.so.1"
libs="$s/lib:$r/runtime"
"$loader" --inhibit-cache --library-path "$libs" "$r/python/bin/python3.12" -B - <<'CHECK'
import unittest
import cv2
cv2.setNumThreads(1)
suite=unittest.defaultTestLoader.discover('tests',pattern='test_*.py')
result=unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful() or result.skipped:raise RuntimeError('Final Nano regression failed or skipped')
print('FINAL_NANO_UNIT_TESTS='+str(result.testsRun),flush=True)
CHECK
"$loader" --inhibit-cache --library-path "$libs" "$s/bin/sdk-recording-roundtrip" build/tools/synthetic.bag
"$loader" --inhibit-cache --library-path "$libs" "$r/python/bin/python3.12" -B tests/check_sdk_python.py
"$loader" --inhibit-cache --library-path "$libs" "$r/python/bin/python3.12" -B tests/check_sdk_source_entry.py build/tools/synthetic.bag private/diagnostics/sdk-source-entry.json
printf 'REBORN_NANO_FINAL_PASS\\n'
'''
report={'status':'NOT_RUN','source_sha256':{str(f.relative_to(root)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files},'payload_sha256':hashlib.sha256(payload.encode()).hexdigest(),'archive_bytes':len(data)}
(out/'execution.sh').write_text(payload)
try:
 if a.run:
  c=lablib.config(lab/'.local/nano.json');c['control_path']=lablib.control_socket(a.control_path or lab/'.local/ssh-nano-session/master')
  report['control_path']=c['control_path']
  with lablib.lock(c['serial']):
   identity=run(lablib.ssh(c)+['sh -s'],data=labremote.IDENTITY,timeout=20)
   if identity['exit_code']:raise lablib.Blocked('Identity query failed')
   lablib.verify(identity['stdout'],c['serial'])
   result=run(lablib.ssh(c)+['sh -s'],data=labremote.deploy(c['serial'],payload,seconds=45),timeout=65)
   (out/'stdout.log').write_text(result['stdout']);(out/'stderr.log').write_text(result['stderr'])
   report['execution_exit']=result['exit_code']
   entry=[json.loads(line) for line in result['stdout'].splitlines() if line.startswith('{') and 'PASS_SOFTWARE_BAG_ENTRY_OWNERSHIP' in line]
   report['sdk_entry']=entry[0] if len(entry)==1 else None
   counts=re.findall(r'FINAL_NANO_UNIT_TESTS=([0-9]+)',result['stdout'])
   report['unit_tests']=int(counts[0]) if len(counts)==1 else None
   report['status']='PASS_REAL_HW' if result['exit_code']==0 and 'REBORN_NANO_FINAL_PASS' in result['stdout'] and len(entry)==1 and report['unit_tests']==37 else 'FAIL_REAL_HW'
except (lablib.Blocked,OSError,ValueError,RuntimeError) as e:report.update(status='BLOCKED',reason=str(e))
(out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':report['status'],'report':str(out/'result.json'),'reason':report.get('reason')}))
sys.exit(0 if report['status']=='PASS_REAL_HW' or not a.run else 2)
