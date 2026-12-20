#!/usr/bin/env python3
"""Prepare or run one approved, bounded Windows USB/IP diagnostic session."""
import argparse
import base64
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
PS = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
USBIPD = '/mnt/c/Program Files/usbipd-win/usbipd.exe'


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def winpath(path):
    return subprocess.check_output(['wslpath', '-w', str(path.resolve())], text=True, timeout=5).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', action='store_true', help='Requires explicit service/firewall diagnostic approval')
    p.add_argument('--mode', choices=['baseline', 'no-port-cycle'], default='no-port-cycle')
    p.add_argument('--seconds', type=int, choices=range(30, 601), default=300)
    a = p.parse_args()
    build = ROOT / 'build/usbipd-diagnostic'
    manifest_path = build / 'checksums.json'
    manifest = json.loads(manifest_path.read_text())
    for item in manifest['files']:
        path = (build / item['path']).resolve(strict=True)
        path.relative_to(build.resolve())
        if hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise RuntimeError('Diagnostic build hash mismatch')
    route = json.loads(subprocess.check_output(['ip', '-4', '-j', 'route', 'show', 'default'], text=True, timeout=5))
    if len(route) != 1:
        raise RuntimeError('Ambiguous WSL route')
    network = json.loads(subprocess.check_output(['ip', '-4', '-j', 'address', 'show', 'dev', route[0]['dev']], text=True, timeout=5))
    clients = [v['local'] for row in network for v in row['addr_info'] if v['family'] == 'inet']
    if len(clients) != 1:
        raise RuntimeError('Ambiguous WSL address')
    state = json.loads(subprocess.check_output([USBIPD, 'state'], text=True, timeout=20))
    if any(d.get('ClientIPAddress') for d in state['Devices']):
        raise RuntimeError('USB/IP already attached: service interruption refused')
    plan = {'mode': a.mode, 'seconds': a.seconds, 'temporary_service_stop': True,
            'temporary_firewall_rule': True, 'listen': route[0]['gateway'], 'client': clients[0],
            'driver_install': False, 'installed_executable_replacement': False,
            'manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest()}
    if not a.run:
        print(json.dumps({'status': 'PREPARED_NO_MUTATION', **plan}))
        return 0
    directory = ROOT / 'private/usbipd-diagnostic' / datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    directory.mkdir(parents=True, mode=0o700)
    (directory / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
    script = (ROOT / 'scripts/usbipd_diagnostic_session.ps1').read_text()
    # Use PowerShell parsing/quoting, never shell interpolation of script contents.
    invocation = '& {\n' + script + '\n} ' + ' '.join([
        '-ProjectRoot', quote(winpath(ROOT)), '-SessionDirectory', quote(winpath(directory)),
        '-ExpectedManifestHash', quote(plan['manifest_sha256']), '-ListenAddress', quote(plan['listen']),
        '-ClientAddress', quote(plan['client']), '-Mode', quote(a.mode), '-Seconds', str(a.seconds)])
    inner = base64.b64encode(invocation.encode('utf-16-le')).decode()
    # Avoid encoding the already encoded payload a second time: Windows has a
    # 32767-character process command-line limit. This is data for the same
    # reviewed UAC command, not an execution-policy change.
    command_file = directory / 'elevated-command.base64'
    command_file.write_text(inner)
    starter = """$ErrorActionPreference='Stop'
$command=Get-Content -Raw %s
$p=Start-Process -FilePath 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe' -Verb RunAs -PassThru -ArgumentList '-NoProfile','-NonInteractive','-EncodedCommand',$command
if (-not $p.WaitForExit(%d)) { exit 124 }
exit $p.ExitCode
""" % (quote(winpath(command_file)), (a.seconds + 60) * 1000)
    encoded = base64.b64encode(starter.encode('utf-16-le')).decode()
    print(json.dumps({'session': str(directory), 'status': 'REQUESTING_UAC'}), flush=True)
    with (directory / 'launcher.stdout.txt').open('w') as out, (directory / 'launcher.stderr.txt').open('w') as err:
        proc = subprocess.Popen([PS, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], stdout=out, stderr=err)
        deadline = time.monotonic() + a.seconds + 120
        previous = None
        try:
            while proc.poll() is None and time.monotonic() < deadline:
                try:
                    result = json.loads((directory / 'session.json').read_text(encoding='utf-8-sig'))
                    if result['status'] != previous:
                        print(json.dumps(result), flush=True)
                        previous = result['status']
                except (FileNotFoundError, json.JSONDecodeError):
                    pass
                time.sleep(.5)
            if proc.poll() is None:
                (directory / 'stop').touch()
                proc.terminate()
                raise RuntimeError('Launcher deadline exceeded; bounded elevated session owns cleanup')
            print(json.dumps({'launcher_exit': proc.returncode, 'session': str(directory)}), flush=True)
            return proc.returncode
        finally:
            # Also requests cleanup if this WSL launcher is interrupted.
            (directory / 'stop').touch()


if __name__ == '__main__':
    raise SystemExit(main())
