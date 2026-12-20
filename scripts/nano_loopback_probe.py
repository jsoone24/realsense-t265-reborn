#!/usr/bin/env python3
"""Bounded original Nano: local SDK record -> firmware input -> live recovery.

Only summaries return over the existing authenticated SSH session. Images stay
in its private scratch. Normal volatile playback configuration uses the original
public tm2 API; no calibration/EEPROM/firmware-update command is sent.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import shlex
import sys
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nano_live_probe import USB_PROBE


def validate_payload(payload):
    blocks = re.findall(r"python3 - <<'([A-Z]+)'\n(.*?)\n\1\n", payload, re.S)
    if [name for name, _ in blocks] != ['USB', 'REPORT', 'USB']:
        raise ValueError('Expected exactly two USB probes and one metadata report')
    for name, code in blocks:
        ast.parse(code, filename='nano-loopback-' + name)
    subprocess.run(['sh', '-n'], input=payload, text=True, capture_output=True,
                   check=True, timeout=5)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lab-root', type=Path, required=True)
    p.add_argument('--control-path', type=Path, required=True)
    p.add_argument('--cpu-evidence', type=Path, required=True)
    p.add_argument('--sdk-evidence', type=Path, required=True)
    p.add_argument('--session', type=Path, required=True)
    p.add_argument('--run', action='store_true')
    p.add_argument('--reset-runtime-once', action='store_true',
                   help='Explicit approved normal SDK volatile reset; no calibration or flash')
    a = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    session = a.session.resolve()
    session.relative_to(root / 'private/nano-loopback')
    cpu, sdk = [json.loads(x.read_text()) for x in (a.cpu_evidence, a.sdk_evidence)]
    for evidence, key in ((cpu, 'runtime_directory'), (sdk, 'sdk_directory')):
        if (evidence['status'] != 'PASS_REAL_HW'
                or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]{10}', evidence[key])
                or not re.fullmatch('[0-9a-f]{64}', evidence['archive_sha256'])):
            raise ValueError('Verified exact Nano runtime required')
    payload = 'set -eu\ncd -- "$(dirname -- "$0")"\numask 077\nulimit -c 0\nulimit -v 1048576\n'
    payload += 'r=' + shlex.quote(cpu['runtime_directory']) + '\ns=' + shlex.quote(sdk['sdk_directory']) + '\n'
    for variable, evidence, name in (('r', cpu, 'runtime.tar.gz'), ('s', sdk, 'sdk.tar.gz')):
        payload += f'printf "%s  %s/{name}\\n" ' + shlex.quote(evidence['archive_sha256']) + f' "${variable}" | sha256sum -c -\n'
    payload += USB_PROBE
    if a.reset_runtime_once:
        payload += 'mkdir -p private tmp\nexport TMPDIR="$PWD/tmp"\n'
        payload += r'''PYTHONHOME="$r/python" PYTHONPATH="$s/python:$r/modules" timeout --signal=TERM --kill-after=2 25 "$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$s/lib:$r/runtime" "$r/python/bin/python3.12" -B -c 'import pyrealsense2 as rs; c=rs.context(); ds=[d for d in c.query_devices() if d.supports(rs.camera_info.product_id) and d.get_info(rs.camera_info.product_id)=="0B37"]; assert len(ds)==1; ds[0].hardware_reset(); print("VOLATILE_RUNTIME_RESET_REQUESTED")'
'''
    payload += r'''[ "$(df -Pk . | awk 'NR==2 {print $4}')" -gt 786432 ]
mkdir -p private tmp
export TMPDIR="$PWD/tmp"
loader="$r/runtime/ld-linux-aarch64.so.1"
libs="$s/lib:$r/runtime"
"$loader" --inhibit-cache --library-path "$libs" "$s/bin/t265-loopback-packets"
timeout --signal=TERM --kill-after=2 30 "$loader" --inhibit-cache --library-path "$libs" "$s/bin/t265-smoke" --seconds 5 --cycles 1 --record private/input.bag --sdk-log private/capture-sdk.log > private/capture.json 2> private/capture.stderr
sha256sum private/input.bag > private/input.sha256
timeout --signal=TERM --kill-after=2 20 "$loader" --inhibit-cache --library-path "$libs" "$s/bin/t265-smoke" --seconds 10 --cycles 1 --playback private/input.bag --image-hash --sdk-log private/reference-sdk.log > private/reference.json 2> private/reference.stderr
sha256sum -c private/input.sha256
set +e
timeout --signal=TERM --kill-after=2 35 "$loader" --inhibit-cache --library-path "$libs" "$s/bin/t265-smoke" --seconds 8 --cycles 1 --firmware-loopback private/input.bag --image-hash --sdk-log private/loopback-sdk.log > private/loopback.json 2> private/loopback.stderr
loopback_rc=$?
printf '%s\n' "$loopback_rc" > private/loopback.exit
# Attempt bounded live recovery even when firmware replay fails.
timeout --signal=TERM --kill-after=2 30 "$loader" --inhibit-cache --library-path "$libs" "$s/bin/t265-smoke" --seconds 5 --cycles 1 --sdk-log private/recovery-sdk.log > private/recovery.json 2> private/recovery.stderr
recovery_rc=$?
printf '%s\n' "$recovery_rc" > private/recovery.exit
set -e
export REBORN_LOOPBACK_RC="$loopback_rc" REBORN_RECOVERY_RC="$recovery_rc"
env -u PYTHONHOME -u PYTHONPATH python3 - <<'REPORT'
import json, os
from pathlib import Path
result={'status':'FAIL','mode':'real Nano local bag -> firmware playback -> live recovery',
        'exit_codes':{'loopback':int(os.environ['REBORN_LOOPBACK_RC']),
                      'recovery':int(os.environ['REBORN_RECOVERY_RC'])},
        'input_bytes':Path('private/input.bag').stat().st_size,
        'input_sha256':Path('private/input.sha256').read_text().split()[0],
        'measurements':{}}
for mode in ('capture','reference','loopback','recovery'):
    try: result['measurements'][mode]=json.loads(Path('private/'+mode+'.json').read_text())
    except ValueError:
        result['measurements'][mode]={'status':'FAIL','reason':'No complete SDK result'}
reference=result['measurements']['reference'].get('cycles',[{}])[0].get('streams',{})
echo=result['measurements']['loopback'].get('cycles',[{}])[0].get('streams',{})
result['raw_image_echo_matches']={}
for name in ('Fisheye:1','Fisheye:2'):
    expected=reference.get(name,{})
    observed=echo.get(name,{})
    result['raw_image_echo_matches'][name]=expected.get('count',0)>0 and all(
        expected.get(field)==observed.get(field) for field in ('count','image_bytes','image_fnv1a64'))
result['raw_imu_counts_match']={name:reference.get(name,{}).get('count',0)>0 and
    reference.get(name,{}).get('count')==echo.get(name,{}).get('count')
    for name in ('Gyro:0','Accel:0')}
result['firmware_pose_frames']=echo.get('Pose:0',{}).get('count',0)
if (all(x.get('status')=='PASS' for x in result['measurements'].values())
    and all(rc==0 for rc in result['exit_codes'].values())
    and all(result['raw_image_echo_matches'].values())
    and all(result['raw_imu_counts_match'].values())
    and result['firmware_pose_frames']>0):result['status']='PASS'
Path('private/result.json').write_text(json.dumps(result,indent=2)+'\n')
print('NANO_LOOPBACK_RESULT='+json.dumps(result))
REPORT
'''
    payload += USB_PROBE
    validate_payload(payload)
    if not a.run:
        print(json.dumps({'status':'PREPARED','seconds':120,'memory_limit_bytes':1073741824,
                          'volatile_runtime_reset':a.reset_runtime_once,
                          'data_scope':'New images remain on Nano private scratch',
                          'payload_sha256':hashlib.sha256(payload.encode()).hexdigest()}))
        return
    session.mkdir(parents=True, exist_ok=False, mode=0o700)
    (session / 'execution.sh').write_text(payload)
    sys.path.insert(0, str(a.lab_root.resolve() / 'tools'))
    import lablib, labremote
    from labprocess import run
    result={'status':'RUNNING','payload_sha256':hashlib.sha256(payload.encode()).hexdigest(),
            'sdk_archive_sha256':sdk['archive_sha256'],'cpu_archive_sha256':cpu['archive_sha256']}
    try:
        config=lablib.config(a.lab_root / '.local/nano.json')
        config['control_path']=lablib.control_socket(a.control_path)
        with lablib.lock(config['serial']):
            identity=run(lablib.ssh(config)+['sh -s'], data=labremote.IDENTITY,timeout=20)
            if identity['exit_code']:raise lablib.Blocked('Nano identity query failed')
            lablib.verify(identity['stdout'],config['serial'])
            response=run(lablib.ssh(config)+['sh -s'],
                         data=labremote.deploy(config['serial'],payload,seconds=120),timeout=140)
            for stream in ('stdout','stderr'):(session/(stream+'.log')).write_text(response[stream])
            result['remote_exit_code']=response['exit_code']
            result['remote_evidence']=labremote.directory_from_output(response['stdout'])
            rows=[line.removeprefix('NANO_LOOPBACK_RESULT=') for line in response['stdout'].splitlines()
                  if line.startswith('NANO_LOOPBACK_RESULT=')]
            if len(rows)==1:result['measurement']=json.loads(rows[0])
            result['status']='PASS_REAL_HW' if response['exit_code']==0 and result.get('measurement',{}).get('status')=='PASS' else 'FAIL_REAL_HW'
    except (lablib.Blocked,OSError,ValueError,RuntimeError) as error:
        result.update(status='BLOCKED',reason=str(error))
    (session/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'report':str(session/'result.json'),
                      'reason':result.get('reason')}))
    if result['status']!='PASS_REAL_HW':raise SystemExit(2)


if __name__=='__main__':main()
