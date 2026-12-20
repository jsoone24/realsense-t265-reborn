#!/usr/bin/env python3
"""Bounded direct T265 live check on the approved original Nano, without root.

Reuses verified SDK/CPU scratch runtimes and the other project's strict identity,
authenticated SSH session and shared locks. Normal SDK volatile boot initialization
is allowed; this script never installs rules or firmware updates. Logs stay private.
"""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import shlex
import sys
import tarfile


USB_PROBE = '''env -u PYTHONHOME -u PYTHONPATH python3 - <<'USB'
import json,os
from pathlib import Path
items=[]
for path in Path('/sys/bus/usb/devices').iterdir():
 if not (path/'idVendor').exists():continue
 vid=(path/'idVendor').read_text().strip();pid=(path/'idProduct').read_text().strip()
 if (vid,pid) not in (('8087','0b37'),('03e7','2150')):continue
 bus=int((path/'busnum').read_text());dev=int((path/'devnum').read_text())
 node='/dev/bus/usb/{:03d}/{:03d}'.format(bus,dev)
 items.append({'vid':vid,'pid':pid,'speed_mbps':(path/'speed').read_text().strip(),
               'node_read_write':os.access(node,os.R_OK|os.W_OK)})
print('NANO_USB='+json.dumps(items))
if len(items)!=1 or not items[0]['node_read_write']:raise SystemExit(2)
USB
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lab-root', type=Path, required=True)
    p.add_argument('--control-path', type=Path, required=True)
    p.add_argument('--cpu-evidence', type=Path, required=True)
    p.add_argument('--sdk-evidence', type=Path, required=True)
    p.add_argument('--session', type=Path, required=True)
    p.add_argument('--run', action='store_true')
    p.add_argument('--python-edge', action='store_true', help='After C++ live passes:60-pair local recording/edge comparison; no frame download')
    a = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    session = a.session.resolve()
    session.relative_to(root / 'private/nano-live')
    cpu, sdk = [json.loads(x.read_text()) for x in (a.cpu_evidence, a.sdk_evidence)]
    for evidence, key in ((cpu, 'runtime_directory'), (sdk, 'sdk_directory')):
        if (evidence['status'] != 'PASS_REAL_HW'
                or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]{10}', evidence[key])
                or not re.fullmatch('[0-9a-f]{64}', evidence['archive_sha256'])):
            raise ValueError('Verified runtime evidence required')
    payload = 'set -eu\ncd -- "$(dirname -- "$0")"\numask 077\nulimit -c 0\nulimit -v 1048576\n'
    payload += 'r=' + shlex.quote(cpu['runtime_directory']) + '\ns=' + shlex.quote(sdk['sdk_directory']) + '\n'
    for variable, evidence, name in (('r', cpu, 'runtime.tar.gz'), ('s', sdk, 'sdk.tar.gz')):
        payload += f'printf "%s  %s/{name}\\n" ' + shlex.quote(evidence['archive_sha256']) + f' "${variable}" | sha256sum -c -\n'
    payload += USB_PROBE
    payload += '''mkdir -p private tmp
export TMPDIR="$PWD/tmp"
loader="$r/runtime/ld-linux-aarch64.so.1"
libs="$s/lib:$r/runtime"
set +e
timeout --signal=TERM --kill-after=2 65 "$loader" --inhibit-cache --library-path "$libs" "$s/bin/t265-smoke" --seconds 5 --cycles 3 --sdk-log private/sdk.log > private/smoke.json 2> private/smoke.stderr
rc=$?
set -e
cat private/smoke.stderr >&2
python3 - <<'RESULT'
import json
from pathlib import Path
file=Path('private/smoke.json')
try:data=json.loads(file.read_text())
except ValueError:data={'status':'FAIL','reason':'No complete SDK JSON; see private stderr/log'}
print('NANO_LIVE_RESULT='+json.dumps(data))
RESULT
'''
    payload += USB_PROBE + '\nexit "$rc"\n'
    code_hashes = {}
    if a.python_edge:
        blob = io.BytesIO()
        with tarfile.open(fileobj=blob, mode='w:gz') as tar:
            for file in sorted((root / 'src/t265_reborn').glob('*.py')) + [root / 'tools/live_edge_probe.py']:
                name = str(file.relative_to(root))
                tar.add(file, arcname=name, recursive=False)
                code_hashes[name] = hashlib.sha256(file.read_bytes()).hexdigest()
        data = blob.getvalue()
        if len(data) > 256 * 1024:
            raise RuntimeError('Source archive exceeds256KiB')
        # Keep runtime hashes and USB access gate; replace the C++ collection with
        # Python's own bounded capture/record/process workflow.
        payload = payload.split('mkdir -p private tmp\n', 1)[0]
        payload += 'printf %s ' + shlex.quote(base64.b64encode(data).decode()) + ' | base64 -d > code.tar.gz\n'
        payload += 'printf "%s  code.tar.gz\\n" ' + shlex.quote(hashlib.sha256(data).hexdigest()) + ' | sha256sum -c -\n'
        payload += '''tar --no-same-owner -xzf code.tar.gz
mkdir -p private tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/src:$s/python:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$s/lib:$r/runtime" "$r/python/bin/python3.12" -X faulthandler -B tools/live_edge_probe.py
printf 'NANO_APPLICATION_EXIT=0\\n'
'''
        payload += USB_PROBE
    duration = 120 if a.python_edge else 90
    if not a.run:
        print(json.dumps({'status': 'PREPARED', 'remote_limit_seconds': duration, 'root': False,
                          'mode': 'python-edge' if a.python_edge else 'cpp-live',
                          'payload_sha256': hashlib.sha256(payload.encode()).hexdigest()}))
        return
    session.mkdir(parents=True, mode=0o700, exist_ok=False)
    (session / 'execution.sh').write_text(payload)
    sys.path.insert(0, str(a.lab_root.resolve() / 'tools'))
    import lablib, labremote
    from labprocess import run
    result = {'status': 'RUNNING', 'scope': 'Original Nano live T265; isolated Noble userspace on stock kernel/BSP',
              'payload_sha256': hashlib.sha256(payload.encode()).hexdigest(),
              'source_sha256': code_hashes,
              'cpu_archive_sha256': cpu['archive_sha256'], 'sdk_archive_sha256': sdk['archive_sha256']}
    try:
        c = lablib.config(a.lab_root / '.local/nano.json')
        c['control_path'] = lablib.control_socket(a.control_path)
        with lablib.lock(c['serial']):
            identity = run(lablib.ssh(c) + ['sh -s'], data=labremote.IDENTITY, timeout=20)
            if identity['exit_code']:
                raise lablib.Blocked('Nano identity query failed')
            lablib.verify(identity['stdout'], c['serial'])
            response = run(lablib.ssh(c) + ['sh -s'],
                           data=labremote.deploy(c['serial'], payload, seconds=duration), timeout=duration+20)
            for stream in ('stdout', 'stderr'):
                (session / (stream + '.log')).write_text(response[stream])
            result['exit_code'] = response['exit_code']
            result['remote_evidence'] = labremote.directory_from_output(response['stdout'])
            usb = [json.loads(x.removeprefix('NANO_USB=')) for x in response['stdout'].splitlines() if x.startswith('NANO_USB=')]
            result['usb_observations'] = usb
            if 'NANO_APPLICATION_EXIT=0' in response['stdout'].splitlines():
                result['application_exit_code'] = 0
            rows = [x.removeprefix('NANO_LIVE_RESULT=') for x in response['stdout'].splitlines() if x.startswith('NANO_LIVE_RESULT=')]
            if len(rows) == 1:
                result['measurement'] = json.loads(rows[0])
            result['status'] = 'PASS_REAL_HW' if (response['exit_code'] == 0
                and result.get('measurement', {}).get('status') == 'PASS') else 'FAIL_REAL_HW'
    except (lablib.Blocked, OSError, ValueError, RuntimeError) as error:
        result.update(status='BLOCKED', reason=str(error))
    (session / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'report': str(session / 'result.json'),
                      'reason': result.get('reason'), 'usb_observations': result.get('usb_observations')}))
    if result['status'] != 'PASS_REAL_HW':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
