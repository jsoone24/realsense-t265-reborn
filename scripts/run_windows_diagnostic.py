#!/usr/bin/env python3
"""WSL launcher for an explicitly requested Windows-only T265 reference test."""
import argparse
import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def windows_path(path):
    return subprocess.check_output(['wslpath', '-w', str(path.resolve())], text=True, timeout=5).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', help='Requires authorization for the Windows sensor diagnostic')
    parser.add_argument('--reset-only', action='store_true', help='One SDK volatile runtime restart, then exit without collecting')
    parser.add_argument('--record', action='store_true', help='Optional private five-second SDK bag')
    parser.add_argument('--buffered-record', action='store_true', help='Optional private five-second RAM-buffered diagnostic')
    parser.add_argument('--seconds', type=int, choices=range(1, 16), default=10)
    parser.add_argument('--sdk-log-level', choices=['debug', 'warning'], default='debug')
    args = parser.parse_args()
    if (args.record or args.buffered_record) and not args.run:
        parser.error('Recording requires --run')
    if args.reset_only and (not args.run or args.record or args.buffered_record):
        parser.error('Reset requires --run and cannot be combined with recording')
    if args.record and args.buffered_record:
        parser.error('Choose one recording method')
    root = Path(__file__).resolve().parents[1]
    runtime = root / '.deps/windows-diagnostic'
    manifest = json.loads((root / 'dependencies-windows-diagnostic.lock.json').read_text())
    for item in manifest['dependencies']:
        path = root / item['path']
        if path.stat().st_size != item['bytes'] or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise RuntimeError('Pinned diagnostic archive changed')
    private = root / 'private'
    private.mkdir(mode=0o700, exist_ok=True)
    with (private / 't265-collector.lock').open('a') as lock, (private / 't265-transport.lock').open('a') as transport_lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.run:
            fcntl.flock(transport_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.run:
            state = json.loads(subprocess.check_output(['/mnt/c/Program Files/usbipd-win/usbipd.exe', 'state'], text=True, timeout=20))
            targets = [d for d in state['Devices'] if any(x in d.get('InstanceId', '').upper()
                       for x in ('VID_03E7&PID_2150', 'VID_8087&PID_0B37'))]
            if any(d.get('ClientIPAddress') for d in targets):
                raise RuntimeError('T265 is attached to WSL; detach only within the approved USB scope first')
            if sum(bool(d.get('BusId')) for d in targets) != 1:
                raise RuntimeError('Expected exactly one physically present T265 mode')
        name = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        output = private / 'windows-reference' / name
        command = [str(runtime / 'python/python.exe'), '-B',
                   windows_path(root / 'tools/windows_t265_diagnostic.py'),
                   '--sdk-root', windows_path(runtime / 'sdk'), '--output', windows_path(output),
                   '--seconds', str(args.seconds), '--sdk-log-level', args.sdk_log_level]
        if args.run:
            command.append('--run')
        if args.reset_only:
            command.append('--reset-only')
        if args.record:
            command.append('--record')
        if args.buffered_record:
            command.append('--buffered-record')
        try:
            result = subprocess.run(command, cwd=root, capture_output=True, timeout=70)
            output.mkdir(parents=True, exist_ok=True, mode=0o700)
            (output / 'launcher.stdout.txt').write_bytes(result.stdout)
            (output / 'launcher.stderr.txt').write_bytes(result.stderr)
            summary = json.loads((output / 'result.json').read_text()) if (output / 'result.json').exists() else {}
            print(json.dumps({'exit': result.returncode, 'status': summary.get('status', 'LAUNCH_FAILED'),
                              'report': str(output / 'result.json')}))
            return result.returncode
        except subprocess.TimeoutExpired as error:
            output.mkdir(parents=True, exist_ok=True, mode=0o700)
            (output / 'launcher-timeout.json').write_text(json.dumps({'status': 'TIMEOUT', 'seconds': 70}) + '\n')
            raise RuntimeError('Windows diagnostic exceeded its outer timeout') from error


if __name__ == '__main__':
    sys.exit(main())
