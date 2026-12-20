#!/usr/bin/env python3
"""Bounded bare-metal Ubuntu 24.04 x86_64 + real T265 validation (v0.2 item N1).

Refuses to run under WSL. Assumes this repository was already built on the native
host (scripts/build_legacy.sh 2.50.0, build_core.sh, .venv) and that the user has
separately approved/installed scripts/install_t265_rules.sh for non-root access.
Steps: host identity -> enumeration + five streams x3 cycles (C++) -> SDK bag record
-> exact replay -> Python SDK check -> live mapper -> original Viewer window.
Every step is time-bounded; results go to a new private directory.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def run(name, argv, timeout, out, env=None):
    begin = time.monotonic()
    with (out/f'{name}.stdout').open('w') as so, (out/f'{name}.stderr').open('w') as se:
        try:
            code = subprocess.run(argv, cwd=ROOT, env=env, stdout=so, stderr=se, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            code = 'TIMEOUT'
    return {'exit_code': code, 'seconds': round(time.monotonic()-begin, 3)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', action='store_true')
    p.add_argument('--live-seconds', type=int, default=60, choices=range(10, 601))
    p.add_argument('--viewer-seconds', type=int, default=30, choices=range(0, 601))
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    release = platform.release()
    os_release = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().split('\n') if '=' in line)
    host = {'kernel': release, 'machine': platform.machine(), 'os': os_release.get('PRETTY_NAME', '').strip('"'),
            'wsl': 'microsoft' in release.lower() or Path('/proc/sys/fs/binfmt_misc/WSLInterop').exists()}
    if not a.run:
        print(json.dumps({'status': 'PREPARED', 'host': host}))
        return 0
    if host['wsl'] or host['machine'] != 'x86_64' or os_release.get('VERSION_ID', '').strip('"') != '24.04':
        print(json.dumps({'status': 'NOT_APPLICABLE', 'reason': 'requires bare-metal Ubuntu 24.04 x86_64', 'host': host}))
        return 2
    out = a.output.resolve()
    out.relative_to((ROOT/'private').resolve())
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    env = dict(os.environ, LD_LIBRARY_PATH=str(ROOT/'install/legacy-2.50.0/lib'))
    smoke = str(ROOT/'build/tools/t265-smoke')
    result = {'host': host, 'steps': {}}
    lsusb = subprocess.run(['lsusb', '-d', '8087:0b37'], capture_output=True, text=True).stdout + \
        subprocess.run(['lsusb', '-d', '03e7:2150'], capture_output=True, text=True).stdout
    result['steps']['usb_modes_seen'] = [line.split('ID ')[1][:9] for line in lsusb.splitlines() if 'ID ' in line]
    s = result['steps']
    s['five_streams_3x5s'] = run('smoke', [smoke, '--seconds', '5', '--cycles', '3', '--sdk-log', str(out/'sdk.log')], 90, out, env)
    s['record_5s'] = run('record', [smoke, '--seconds', '5', '--cycles', '1', '--record', str(out/'capture.bag')], 60, out, env)
    if (out/'capture.bag').exists():
        s['replay'] = run('replay', [smoke, '--playback', str(out/'capture.bag'), '--cycles', '1', '--seconds', '10'], 60, out, env)
    s['python_sdk'] = run('python-sdk', ['bash', 'scripts/python_legacy.sh', '-B', 'tests/check_sdk_python.py'], 120, out)
    s['live_mapper'] = run('live-mapper', ['bash', 'scripts/python_live.sh', '-B', 'examples/live_mapper.py', '--source', 'sdk',
                                           '--seconds', str(a.live_seconds), '--profile', 'live-desktop', '--resize', '424', '400',
                                           '--queue', '1', '--export-artifacts', '--output', str(out/'live-mapper')], a.live_seconds+60, out)
    if a.viewer_seconds:
        s['viewer'] = run('viewer', [sys.executable, '-B', 'scripts/viewer_smoke.py', '--observe-seconds', str(a.viewer_seconds),
                                     '--report-dir', str(out/'viewer')], a.viewer_seconds+40, out)
        s['viewer']['human_confirmation'] = 'NOT_TESTED'
    for f in ('scripts/native_validation.py', 'examples/live_mapper.py', 'src/t265_reborn/live.py', 'build/tools/t265-smoke'):
        result.setdefault('source_sha256', {})[f] = hashlib.sha256((ROOT/f).read_bytes()).hexdigest()
    result['status'] = 'FINISHED' if all(v.get('exit_code') == 0 for v in s.values() if isinstance(v, dict)) else 'FAIL'
    (out/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))
    return 0 if result['status'] == 'FINISHED' else 1


if __name__ == '__main__':
    sys.exit(main())
