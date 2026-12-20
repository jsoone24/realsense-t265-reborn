#!/usr/bin/env python3
"""Prepare or execute a bounded public-data firmware wheel comparison on Nano.

Reuse exact verified runtimes, strict board identity and shared collector locks.
Preparation transfers public data and reads calibration only. Experiment mode
requires explicit volatile-calibration/reset flags and a prepared evidence file.
"""
import argparse
import ast
import base64
import hashlib
import io
import json
import math
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nano_live_probe import USB_PROBE


def digest_file(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while data := f.read(1024 * 1024):h.update(data)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('lab-root', 'control-path', 'cpu-evidence', 'sdk-evidence', 'input', 'session'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--phase', choices=('prepare', 'experiment'), default='prepare')
    p.add_argument('--prepared-evidence', type=Path)
    p.add_argument('--reuse-staged-evidence', type=Path, help='Resume read-only preparation from an already verified public-input transfer')
    p.add_argument('--trial-name', default='trial-1', help='New private trial directory; preserve earlier failed evidence')
    p.add_argument('--apply-runtime-calibration', action='store_true')
    p.add_argument('--reset-runtime-on-close', action='store_true')
    p.add_argument('--reset-between-arms', action='store_true')
    p.add_argument('--wheel-variance', type=float, default=.004445126050420168,
                   help='Declared experiment weight; never infer measured covariance from source zeros')
    p.add_argument('--diagnostic-zero-wheel', action='store_true')
    p.add_argument('--arm-label', choices=('raw-1', 'wheel-1', 'raw-2', 'wheel-2'))
    p.add_argument('--run', action='store_true')
    args = p.parse_args()
    if not re.fullmatch(r'trial-[1-9][0-9]*', args.trial_name):
        p.error('Trial name must be trial-<positive integer>')
    if not math.isfinite(args.wheel_variance) or not 1e-8 <= args.wheel_variance <= 1:
        p.error('Finite declared wheel variance in [1e-8,1] required')
    if args.phase == 'experiment' and not (args.prepared_evidence and args.apply_runtime_calibration and args.reset_runtime_on_close):
        p.error('Experiment requires prepared evidence and explicit volatile-calibration/reset flags')
    if args.phase == 'prepare' and (args.apply_runtime_calibration or args.reset_runtime_on_close or args.reset_between_arms or args.diagnostic_zero_wheel or args.arm_label):
        p.error('Preparation never writes calibration or resets the device')
    if args.reuse_staged_evidence and args.phase != 'prepare':
        p.error('Staged input reuse is read-only preparation only')
    if args.arm_label and args.reset_between_arms:
        p.error('A single condition uses only its final reset')
    root = Path(__file__).resolve().parents[1]
    args.session.resolve().relative_to(root / 'private/nano-wheel')
    args.input.resolve().relative_to(root / 'private/public-datasets')
    cpu, sdk = [json.loads(path.read_text()) for path in (args.cpu_evidence, args.sdk_evidence)]
    for evidence, key in ((cpu, 'runtime_directory'), (sdk, 'sdk_directory')):
        if (evidence['status'] != 'PASS_REAL_HW'
                or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]{10}', evidence[key])
                or not re.fullmatch('[0-9a-f]{64}', evidence['archive_sha256'])):
            raise ValueError('Exact successfully verified Nano runtime required')
    source = [*sorted((root / 'src/t265_reborn').glob('*.py')),
              *[root / ('tools/' + name) for name in ('openloris_sdk_bag.py', 'wheel_fusion_metrics.py', 't265_wheel_loopback.py')]]
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
        for file in source:
            ast.parse(file.read_text(), filename=str(file))
            tar.add(file, arcname=str(file.relative_to(root)), recursive=False)
    code = buffer.getvalue()
    if len(code) > 256 * 1024:raise ValueError('Code transfer budget256KiB exceeded')
    bag_info = json.loads((args.input / 'raw-input.json').read_text())
    if bag_info['status'] != 'PASS_HOST_RAW_CONVERSION' or digest_file(args.input / 'raw-input.bag') != bag_info['bag_sha256']:
        raise ValueError('Verified pose-free raw bag required')
    plan = {'phase': args.phase, 'code_bytes': len(code), 'camera_input': 'public recorded raw; no recorded pose',
            'bag_sha256': bag_info['bag_sha256'], 'root': False, 'os_changes': False,
            'volatile_calibration': args.apply_runtime_calibration, 'normal_runtime_reset': args.reset_runtime_on_close,
            'execution_limit_seconds': 120, 'memory_limit_bytes': 1073741824,
            'data_transfer_limit_bytes': 2 * 1024**3, 'free_disk_required_bytes': 2 * bag_info['bag_bytes'] + 1024**3,
            'cycles_per_arm': (1 if args.arm_label else 2) if args.phase == 'experiment' else 0,
             'arm_label': args.arm_label}
    plan['reset_between_arms'] = args.reset_between_arms
    plan['wheel_variance'] = args.wheel_variance
    plan['comparison_kind'] = 'synthetic_zero_positive_control' if args.diagnostic_zero_wheel else 'actual_encoder'
    if not args.run:
        print(json.dumps({'status': 'PREPARED', **plan}));return
    args.session.mkdir(parents=True, exist_ok=False, mode=0o700)
    result = {'status': 'RUNNING', **plan,
              'source_sha256': {str(file.relative_to(root)): digest_file(file) for file in source},
              'cpu_archive_sha256': cpu['archive_sha256'], 'sdk_archive_sha256': sdk['archive_sha256']}
    sys.path.insert(0, str(args.lab_root.resolve() / 'tools'))
    import lablib, labremote
    from labprocess import run
    try:
        c = lablib.config(args.lab_root / '.local/nano.json')
        c['control_path'] = lablib.control_socket(args.control_path)
        with lablib.lock(c['serial']):
            identity = run(lablib.ssh(c) + ['sh -s'], data=labremote.IDENTITY, timeout=20)
            if identity['exit_code']:raise lablib.Blocked('Nano identity query failed')
            lablib.verify(identity['stdout'], c['serial'])
            if args.phase == 'prepare' and args.reuse_staged_evidence:
                staged = json.loads(args.reuse_staged_evidence.read_text())
                if (staged['phase'] != 'prepare' or staged['bag_sha256'] != bag_info['bag_sha256'] or
                        staged.get('status') not in ('FAIL_PREPARE_REAL_HW', 'PASS_PREPARED_REAL_HW') or
                        not re.fullmatch('[0-9a-f]{64}', staged['input_archive_sha256'])):
                    raise ValueError('Exact completed transfer evidence required for prepare reuse')
                marker = staged['data_directory'] + '/public-input.tar: OK'
                if marker not in (args.reuse_staged_evidence.parent / 'transfer.log').read_text().splitlines():
                    raise ValueError('Earlier verified archive transfer marker absent')
                directory, data_sha = staged['data_directory'], staged['input_archive_sha256']
                result.update(data_directory=directory, input_archive_sha256=data_sha,
                              reused_transfer_from=str(args.reuse_staged_evidence))
            elif args.phase == 'prepare':
                archive = args.session / 'public-input.tar'
                names = ('raw-input.bag', 'raw-input.json', 'events.json', 'wheel.json',
                         'groundtruth.json', 'calibration.json', 'result.json')
                with tarfile.open(archive, 'w') as tar:
                    for name in names:tar.add(args.input / name, arcname='private/data/' + name, recursive=False)
                if archive.stat().st_size > plan['data_transfer_limit_bytes']:raise ValueError('Public data transfer budget exceeded')
                data_sha = digest_file(archive)
                prepare = run(lablib.ssh(c) + ['sh -s'], data=labremote.deploy(c['serial'],
                    'set -eu\ncd -- "$(dirname -- "$0")"\numask 077\nmkdir -p private\n', seconds=5), timeout=20)
                if prepare['exit_code']:raise lablib.Blocked('Nano private scratch preparation failed')
                directory = labremote.directory_from_output(prepare['stdout'])
                result.update(data_directory=directory, input_archive_sha256=data_sha, data_archive_bytes=archive.stat().st_size)
                transfer = labremote.guard(c['serial']) + labremote.remote_lock(c['serial'])
                transfer += 'd=' + shlex.quote(directory) + '\n[ -d "$d" ] && [ ! -L "$d" ]\n'
                transfer += '[ "$(stat -c %u "$d")" = "$(id -u)" ]\n[ "$(df -Pk "$d" | awk \'NR==2 {print $4}\')" -gt ' + str((plan['free_disk_required_bytes'] + 1023) // 1024) + ' ]\n'
                transfer += '[ ! -e "$d/public-input.tar" ]\numask 077\ncat > "$d/public-input.tar"\n'
                transfer += 'printf "%s  %s/public-input.tar\\n" ' + shlex.quote(data_sha) + ' "$d" | sha256sum -c -\n'
                with archive.open('rb') as stream:
                    copied = subprocess.run(lablib.ssh(c) + ['sh -c ' + shlex.quote(transfer)], stdin=stream,
                                            capture_output=True, timeout=240)
                (args.session / 'transfer.log').write_bytes(copied.stdout + copied.stderr)
                if copied.returncode:raise lablib.Blocked('Public Nano input transfer failed')
            else:
                prepared = json.loads(args.prepared_evidence.read_text())
                if prepared['status'] != 'PASS_PREPARED_REAL_HW' or prepared['bag_sha256'] != bag_info['bag_sha256']:
                    raise ValueError('Successful exact public input preparation required')
                directory, data_sha = prepared['data_directory'], prepared['input_archive_sha256']
                result.update(data_directory=directory, input_archive_sha256=data_sha)
            if not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]{10}', directory):raise ValueError('Unsafe remote scratch')
            payload = 'set -eu\ncd -- ' + shlex.quote(directory) + '\numask 077\nulimit -c 0\nulimit -v 1048576\n'
            payload += 'r=' + shlex.quote(cpu['runtime_directory']) + '\ns=' + shlex.quote(sdk['sdk_directory']) + '\n'
            for variable, evidence, name in (('r', cpu, 'runtime.tar.gz'), ('s', sdk, 'sdk.tar.gz')):
                payload += f'printf "%s  %s/{name}\\n" ' + shlex.quote(evidence['archive_sha256']) + f' "${variable}" | sha256sum -c -\n'
            # The archive was hashed after upload. Recheck small metadata on
            # every invocation, and hash the bag once into a same-inode proof.
            # Firmware echo count/hash/time gates remain mandatory on each arm.
            for name in ('raw-input.json', 'events.json', 'wheel.json', 'groundtruth.json', 'calibration.json', 'result.json'):
                expected_hash = digest_file(args.input / name)
                payload += 'printf "%s  %s\\n" ' + shlex.quote(expected_hash) + ' ' + shlex.quote('private/data/' + name) + ' | sha256sum -c -\n'
            if args.phase == 'prepare' and not args.reuse_staged_evidence:
                unpack = labremote.guard(c['serial']) + labremote.remote_lock(c['serial'])
                unpack += 'set -eu\ncd -- ' + shlex.quote(directory) + '\n'
                unpack += '[ -f public-input.tar ] && [ ! -L public-input.tar ]\n'
                unpack += 'timeout --signal=TERM --kill-after=2 110 tar --no-same-owner -xf public-input.tar\n'
                extracted = run(lablib.ssh(c) + ['sh -s'], data=unpack, timeout=120)
                for stream in ('stdout', 'stderr'):(args.session / ('extract-' + stream + '.log')).write_text(extracted[stream])
                result['extract_exit_code'] = extracted['exit_code']
                if extracted['exit_code']:raise RuntimeError('Bounded standalone public input extraction failed')
            payload += 'printf %s ' + shlex.quote(base64.b64encode(code).decode()) + ' | base64 -d > code.tar.gz\n'
            payload += 'printf "%s  code.tar.gz\\n" ' + shlex.quote(hashlib.sha256(code).hexdigest()) + ' | sha256sum -c -\ntar --no-same-owner -xzf code.tar.gz\n'
            payload += USB_PROBE
            payload += '''mkdir -p tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/src:$s/python:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
loader="$r/runtime/ld-linux-aarch64.so.1"
libs="$s/lib:$r/runtime"
'''
            base = ('"$loader" --inhibit-cache --library-path "$libs" "$r/python/bin/python3.12" -X faulthandler -B tools/t265_wheel_loopback.py --input private/data '
                    + '--wheel-variance ' + repr(args.wheel_variance) + ' ')
            if args.phase == 'prepare':
                payload += 'timeout --signal=TERM --kill-after=3 80 ' + base + '--output private/read-only-' + args.trial_name + ' --read-only --save-verified-bag private/data/verified-bag.json\n'
            else:
                # The inner timer leaves cleanup/recovery time before the outer120s bound.
                trial = 'private/' + args.trial_name
                base += '--verified-bag private/data/verified-bag.json '
                timer = 'timeout --signal=TERM --kill-after=10 80 ' if args.reset_between_arms else 'timeout --signal=TERM --kill-after=20 70 '
                reset_flag = ' --reset-between-arms' if args.reset_between_arms else ''
                diagnostic_flag = ' --diagnostic-zero-wheel' if args.diagnostic_zero_wheel else ''
                arm_flag = ' --arm-label ' + args.arm_label if args.arm_label else ''
                payload += 'set +e\n' + timer + base + '--output ' + trial + ' --cycles 2 --apply-runtime-calibration --reset-runtime-on-close' + reset_flag + diagnostic_flag + arm_flag + '\ntrial_rc=$?\n'
                payload += 'timeout --signal=TERM --kill-after=2 15 "$loader" --inhibit-cache --library-path "$libs" "$s/bin/t265-smoke" --seconds 5 --cycles 1 --sdk-log ' + trial + '/recovery-sdk.log > ' + trial + '/recovery.json 2> ' + trial + '/recovery.stderr\nrecovery_rc=$?\n'
                payload += 'timeout --signal=TERM --kill-after=2 15 ' + base + '--output private/restoration-' + args.trial_name + ' --read-only --verify-restored ' + trial + '/original-calibration.json\nrestore_rc=$?\nset -e\n'
                payload += 'printf "WHEEL_EXIT_CODES=%s,%s,%s\\n" "$trial_rc" "$recovery_rc" "$restore_rc"\n'
            payload += USB_PROBE
            if args.phase == 'experiment':payload += '[ "$trial_rc" = 0 ] && [ "$recovery_rc" = 0 ] && [ "$restore_rc" = 0 ]\n'
            subprocess.run(['sh', '-n'], input=payload, text=True, capture_output=True, check=True, timeout=5)
            (args.session / 'execution.sh').write_text(payload)
            result['payload_sha256'] = hashlib.sha256(payload.encode()).hexdigest()
            response = run(lablib.ssh(c) + ['sh -s'], data=labremote.deploy(c['serial'], payload, seconds=120), timeout=140)
            for stream in ('stdout', 'stderr'):(args.session / (stream + '.log')).write_text(response[stream])
            result['remote_exit_code'] = response['exit_code']
            result['execution_directory'] = labremote.directory_from_output(response['stdout'])
            rows = [json.loads(line.removeprefix('WHEEL_LOOPBACK_RESULT=')) for line in response['stdout'].splitlines()
                    if line.startswith('WHEEL_LOOPBACK_RESULT=')]
            result['measurements'] = rows
            if args.phase == 'prepare':
                result['status'] = ('PASS_PREPARED_REAL_HW' if response['exit_code'] == 0 and len(rows) == 1
                                    and rows[0]['status'] == 'PASS_READ_ONLY' else 'FAIL_PREPARE_REAL_HW')
            else:
                result['status'] = (('CAPTURED_ARM_REAL_FW' if args.arm_label else 'MEASURED_REAL_FW') if response['exit_code'] == 0 and len(rows) == 2
                                    and rows[0]['status'] == ('CAPTURED_ARM' if args.arm_label else 'CAPTURED_COMPARISON')
                                    and rows[1].get('independent_restoration_readback') else 'FAIL_REAL_FW')
    except (lablib.Blocked, OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        result.update(status='BLOCKED' if isinstance(error, lablib.Blocked) else 'FAIL', reason=str(error))
    (args.session / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'status': result['status'], 'report': str(args.session / 'result.json'),
                      'reason': result.get('reason')}), flush=True)
    return 0 if result['status'] in ('PASS_PREPARED_REAL_HW', 'MEASURED_REAL_FW', 'CAPTURED_ARM_REAL_FW') else 2


if __name__ == '__main__':raise SystemExit(main())
