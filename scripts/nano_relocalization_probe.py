#!/usr/bin/env python3
"""Observe natural relocalization on the authorized Nano using public SDKSource.

Code-only transfer; images/maps are neither imported nor downloaded. Board identity,
shared locks, existing runtime archive hashes and USB access precede collection.
"""
import argparse
import ast
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nano_live_probe import USB_PROBE


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lab-root', type=Path, required=True)
    p.add_argument('--control-path', type=Path, required=True)
    p.add_argument('--cpu-evidence', type=Path, required=True)
    p.add_argument('--sdk-evidence', type=Path, required=True)
    p.add_argument('--session', type=Path, required=True)
    p.add_argument('--seconds', type=int, choices=range(10, 61), default=60)
    p.add_argument('--run', action='store_true')
    p.add_argument('--preserve-restart', action='store_true',
                   help='10s live learning then20s live reopen using volatile map preservation; no map import')
    p.add_argument('--record-process',action='store_true',
                   help='After10s live learning, locally record90 resized pairs and verify replay/export/map epochs')
    a = p.parse_args()
    if a.preserve_restart and a.record_process:
        p.error('Choose one restart workflow')
    root = Path(__file__).resolve().parents[1]
    session = a.session.resolve()
    session.relative_to(root / 'private/nano-relocalization')
    cpu, sdk = [json.loads(x.read_text()) for x in (a.cpu_evidence, a.sdk_evidence)]
    for evidence, key in ((cpu, 'runtime_directory'), (sdk, 'sdk_directory')):
        if (evidence['status'] != 'PASS_REAL_HW'
                or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]{10}', evidence[key])
                or not re.fullmatch('[0-9a-f]{64}', evidence['archive_sha256'])):
            raise ValueError('Verified exact Nano runtime required')
    files = sorted((root / 'src/t265_reborn').glob('*.py')) + [root / 'tools/t265_relocalization_probe.py']
    if a.record_process:files.append(root/'tools/epoch_pipeline_probe.py')
    hashes = {}
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as archive:
        for file in files:
            ast.parse(file.read_text(), filename=str(file))
            name = str(file.relative_to(root))
            hashes[name] = hashlib.sha256(file.read_bytes()).hexdigest()
            archive.add(file, arcname=name, recursive=False)
    data = buffer.getvalue()
    if len(data) > 256 * 1024:
        raise ValueError('Source archive exceeds256KiB')
    payload = 'set -eu\ncd -- "$(dirname -- "$0")"\numask 077\nulimit -c 0\nulimit -v 1048576\n'
    payload += 'r=' + shlex.quote(cpu['runtime_directory']) + '\ns=' + shlex.quote(sdk['sdk_directory']) + '\n'
    for variable, evidence, name in (('r', cpu, 'runtime.tar.gz'), ('s', sdk, 'sdk.tar.gz')):
        payload += f'printf "%s  %s/{name}\\n" ' + shlex.quote(evidence['archive_sha256']) + f' "${variable}" | sha256sum -c -\n'
    payload += USB_PROBE
    payload += 'printf %s ' + shlex.quote(base64.b64encode(data).decode()) + ' | base64 -d > code.tar.gz\n'
    payload += 'printf "%s  code.tar.gz\\n" ' + shlex.quote(hashlib.sha256(data).hexdigest()) + ' | sha256sum -c -\n'
    payload += '''tar --no-same-owner -xzf code.tar.gz
mkdir -p private tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/src:$s/python:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
set +e
"$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$s/lib:$r/runtime" "$r/python/bin/python3.12" -X faulthandler -B tools/t265_relocalization_probe.py --output private/observation --seconds SECONDS
rc=$?
set -e
'''.replace('SECONDS', str(a.seconds))
    if a.preserve_restart:
        command = ('"$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$s/lib:$r/runtime" '
                   '"$r/python/bin/python3.12" -X faulthandler -B tools/t265_relocalization_probe.py')
        payload = payload.split('set +e\n', 1)[0]
        payload += command + ' --output private/learning --seconds 10 --preserve-map\n'
        payload += 'set +e\n' + command + ' --output private/revisit --seconds 20 --preserve-map\nrc=$?\nset -e\n'
    if a.record_process:
        command = ('"$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$s/lib:$r/runtime" '
                   '"$r/python/bin/python3.12" -X faulthandler -B ')
        payload=payload.split('set +e\n',1)[0]
        payload+=command+'tools/t265_relocalization_probe.py --output private/learning --seconds 10 --preserve-map\n'
        payload+='set +e\n'+command+'tools/epoch_pipeline_probe.py --output private/epoch-pipeline\nrc=$?\nset -e\n'
    payload += USB_PROBE + '\nexit "$rc"\n'
    subprocess.run(['sh', '-n'], input=payload, text=True, capture_output=True, check=True, timeout=5)
    ast.parse(USB_PROBE.split("<<'USB'\n", 1)[1].rsplit('\nUSB\n', 1)[0])
    if not a.run:
        print(json.dumps({'status': 'PREPARED', 'source_archive_bytes': len(data),
                          'capture_seconds': 20 if a.record_process else 30 if a.preserve_restart else a.seconds, 'execution_seconds': 90,
                          'memory_limit_bytes': 1073741824, 'root': False,
                          'map_import': False, 'payload_sha256': hashlib.sha256(payload.encode()).hexdigest()}))
        return
    session.mkdir(parents=True, mode=0o700, exist_ok=False)
    (session / 'execution.sh').write_text(payload)
    sys.path.insert(0, str(a.lab_root.resolve() / 'tools'))
    import lablib, labremote
    from labprocess import run
    result = {'status': 'RUNNING', 'source_sha256': hashes,
              'mode': 'live-record-process' if a.record_process else 'live-preserve-restart' if a.preserve_restart else 'live-motion',
              'payload_sha256': hashlib.sha256(payload.encode()).hexdigest(),
              'cpu_archive_sha256': cpu['archive_sha256'], 'sdk_archive_sha256': sdk['archive_sha256']}
    try:
        c = lablib.config(a.lab_root / '.local/nano.json')
        c['control_path'] = lablib.control_socket(a.control_path)
        with lablib.lock(c['serial']):
            identity = run(lablib.ssh(c) + ['sh -s'], data=labremote.IDENTITY, timeout=20)
            if identity['exit_code']:
                raise lablib.Blocked('Nano identity query failed')
            lablib.verify(identity['stdout'], c['serial'])
            print('NANO_MOTION_TRIAL_LAUNCHING', flush=True)
            response = run(lablib.ssh(c) + ['sh -s'],
                           data=labremote.deploy(c['serial'], payload, seconds=90), timeout=110)
            for stream in ('stdout', 'stderr'):
                (session / (stream + '.log')).write_text(response[stream])
            result['remote_exit_code'] = response['exit_code']
            result['remote_evidence'] = labremote.directory_from_output(response['stdout'])
            rows = [line.removeprefix('NANO_RELOCALIZATION_RESULT=') for line in response['stdout'].splitlines()
                    if line.startswith('NANO_RELOCALIZATION_RESULT=')]
            expected = 2 if a.preserve_restart else 1
            if len(rows) == expected:
                result['measurements'] = [json.loads(row) for row in rows]
                result['measurement'] = result['measurements'][-1]
            measurement = result.get('measurement', {})
            result['status'] = ('MEASURED_REAL_HW' if response['exit_code'] == 0
                                and len(result.get('measurements', [])) == expected
                                and all(m.get('status') == 'MEASURED' and m.get('clean_shutdown')
                                        for m in result['measurements']) else 'FAIL_REAL_HW')
            if a.record_process:
                rows=[line.removeprefix('NANO_EPOCH_PIPELINE_RESULT=') for line in response['stdout'].splitlines()
                      if line.startswith('NANO_EPOCH_PIPELINE_RESULT=')]
                if len(rows)==1:result['pipeline_measurement']=json.loads(rows[0])
                measured=result.get('pipeline_measurement',{})
                result['status']=('PASS_REAL_HW' if response['exit_code']==0
                                  and measured.get('status')=='PASS' and measured.get('clean_shutdown') else
                                  'NOT_TESTED_REAL_HW' if response['exit_code']==2
                                  and measured.get('status')=='NOT_TESTED' and measured.get('clean_shutdown') else 'FAIL_REAL_HW')
    except (lablib.Blocked, OSError, ValueError, RuntimeError) as error:
        result.update(status='BLOCKED', reason=str(error))
    (session / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'report': str(session / 'result.json'),
                      'checks': result.get('pipeline_measurement', result.get('measurement', {})).get('checks'),
                      'reason': result.get('reason')}))
    if result['status'] not in ('MEASURED_REAL_HW','PASS_REAL_HW'):
        raise SystemExit(2)


if __name__ == '__main__':
    main()
