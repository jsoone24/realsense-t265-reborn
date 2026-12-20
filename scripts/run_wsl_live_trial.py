#!/usr/bin/env python3
"""Approved, bounded WinUSB transport -> WSL SDK -> original Viewer trial."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
WSL = '/mnt/c/Windows/System32/wsl.exe'


BOOT, RUNTIME = (0x03e7, 0x2150), (0x8087, 0x0b37)
VHCI_STATUS = Path('/sys/devices/platform/vhci_hcd.0/status')


def export_identity():
    """Non-root USB/IP DEVLIST through the loopback transport: exported (VID, PID) or None."""
    try:
        # The Windows worker imports from \\wsl.localhost; under heavy host load its
        # startup took 11-15 s (2026-10-04), so a 5 s timeout misreported a lost device.
        with socket.create_connection(('127.0.0.1', 3241), timeout=30) as s:
            s.sendall(bytes.fromhex('0111800500000000'))
            data = b''
            while len(data) < 12+312:
                part = s.recv(12+312-len(data))
                if not part:
                    return None
                data += part
        header = struct.unpack('!HHII', data[:12])
        if header[3] != 1:
            return None
        descriptor = struct.unpack('!256s32sIIIHHHBBBBBB', data[12:12+312])
        return descriptor[5], descriptor[6]
    except OSError:
        return None


def strip_reset(argv):
    """Recovery runs must not repeat a user-approved hardware reset."""
    out, skip = [], False
    for item in argv:
        if skip:
            skip = False
        elif item == '--hw-reset-after':
            skip = True
        else:
            out.append(item)
    return out


def vhci_used_ports():
    return [line.split()[1] for line in VHCI_STATUS.read_text().splitlines()[1:] if line.split()[2] != '004']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', help='Requires explicit root attach/detach approval')
    parser.add_argument('--seconds', type=int, choices=range(90, 7201), metavar='90..7200', default=180,
                        help='Whole session bound; >600 s only for the user-approved v0.2 soak scope')
    parser.add_argument('--viewer-on-stream-data', action='store_true',
                        help='Allow visual diagnosis after all five streams and clean shutdown, while retaining failed quality status')
    parser.add_argument('--record', action='store_true', help='Record the first five-second SDK cycle below the private session')
    parser.add_argument('--features', action='store_true', help='Run bounded original API and neutral recording probe after smoke')
    parser.add_argument('--feature-seconds', type=int, choices=range(5, 46), default=10)
    parser.add_argument('--map-roundtrip', action='store_true', help='Separately approved map import and temporary static-node test')
    parser.add_argument('--import-map', type=Path)
    parser.add_argument('--import-map-sha256')
    parser.add_argument('--relocalization-seconds', type=int, choices=range(4, 31), default=4)
    parser.add_argument('--no-viewer', action='store_true', help='Finish after headless validation')
    parser.add_argument('--reset-cycles', type=int, choices=range(0, 6), default=0,
                        help='User-approved SDK hardware_reset -> boot upload -> re-attach -> 5 s smoke cycles')
    parser.add_argument('--live-mapper', type=int, choices=range(10, 7141), metavar='SECONDS',
                        help='Run the v0.2 live depth/map pipeline on the live SDK source after smoke')
    parser.add_argument('--live-args', default='', help='Extra examples/live_mapper.py arguments, space separated')
    parser.add_argument('--ros-check', action='store_true', help='Run the live mapper with --ros under tests/check_ros_live.py')
    parser.add_argument('--rviz', action='store_true', help='With --ros-check, open RViz2 (window evidence; human check separate)')
    parser.add_argument('--recover-after-loss', type=int, default=0, choices=range(0, 601), metavar='SECONDS',
                        help='If the live device is lost, wait for it to return, re-attach and run the mapper this long')
    parser.add_argument('--start-stop-cycles', type=int, default=0, choices=range(0, 31),
                        help='Repeated full live-mapper sessions (SDK open/stream/close) of 10 s each')
    parser.add_argument('--reset-on-stall', type=int, default=0, choices=range(0, 5),
                        help='User-approved: after a live stream stall (device still attached) run one SDK hardware '
                             'reset, re-attach and continue the mapper; at most N times')
    parser.add_argument('--skip-smoke', action='store_true', help='Skip the 3x5s C++ smoke (health checked by live mapper)')
    parser.add_argument('--session', type=Path, required=True)
    args = parser.parse_args()
    if args.map_roundtrip and not (args.features and args.import_map and args.import_map_sha256):
        parser.error('Map roundtrip requires --features and an explicit map file/hash')
    if not args.map_roundtrip and (args.import_map or args.import_map_sha256):
        parser.error('Map input requires separately approved --map-roundtrip')
    session = args.session.resolve()
    session.relative_to((ROOT / 'private/winusb-transport').resolve())
    root_command = [WSL, '-d', 'Ubuntu', '-u', 'root', '--exec', 'python3', '-B',
                    str(ROOT / 'scripts/local_usbip_attach.py')]
    if not args.run:
        print(json.dumps({'status': 'PREPARED', 'seconds': args.seconds,
                          'session': str(session), 'root_commands': [
                              root_command + [a, '--session', str(session)] for a in ('attach', 'detach')],
                          'steps': ['loopback transport', 'kernel attach', 'USB node access',
                                    'five streams: three five-second cycles']
                                   + (['private SDK recording'] if args.record else [])
                                   + ([f'API probe: {args.feature_seconds}s'] if args.features else [])
                                   + (['verified map import and temporary node'] if args.map_roundtrip else [])
                                   + ([f'live mapper: {args.live_mapper}s'] if args.live_mapper else [])
                                   + ([] if args.no_viewer else ['original Viewer']) + ['detach'],
                          'windows_system_changes': False}))
        return
    if session.exists() and any(session.iterdir()):
        raise RuntimeError('Refusing to reuse a nonempty session')
    result = {'status': 'RUNNING', 'seconds': args.seconds, 'steps': {}}
    attached = []
    deadline = time.monotonic() + args.seconds
    proxy = None
    proxy_log = tempfile.TemporaryFile()

    def announce(stage, value):
        result['steps'][stage] = value
        (session / 'trial.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps({'stage': stage, 'result': value}), flush=True)

    def command(name, argv, timeout, env=None):
        with (session / (name + '.stdout')).open('w') as out, (session / (name + '.stderr')).open('w') as err:
            proc = subprocess.run(argv, cwd=ROOT, env=env, stdout=out, stderr=err, timeout=timeout)
        return proc.returncode

    try:
        proxy = subprocess.Popen([sys.executable, '-B', str(ROOT / 'scripts/run_winusb_transport.py'),
                                  '--run', '--seconds', str(args.seconds), '--session', str(session)],
                                 cwd=ROOT, stdout=proxy_log, stderr=subprocess.STDOUT)
        ready = time.monotonic() + 8
        while not (session / 'result.json').exists():
            if proxy.poll() is not None or time.monotonic() > ready:
                raise RuntimeError('Transport did not become ready')
            time.sleep(.1)
        source_paths = ('scripts/run_wsl_live_trial.py', 'scripts/run_winusb_transport.py',
                        'scripts/local_usbip_attach.py', 'scripts/viewer_smoke.py', 'tools/t265_boot_trigger.py', 'tools/t265_hw_reset.py',
                        'tests/check_ros_live.py', 'scripts/ros_viz.sh', 'config/rviz/t265_live.rviz',
                        'tools/windows_usbip_worker.py', 'tools/usbip_protocol.py', 'tools/t265_feature_probe.py',
                        'examples/live_mapper.py', 'scripts/python_live.sh', 'src/t265_reborn/live.py',
                        'src/t265_reborn/ros_live.py', 'src/t265_reborn/sdk.py',
                        'dependencies-windows-usbip.lock.json', 'build/tools/t265-smoke')
        result['source_sha256'] = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in source_paths}

        def detach(phase, name):
            code = command(name, root_command + ['detach', '--session', str(phase)], 15)
            if phase in attached:
                attached.remove(phase)
            return code

        def bring_up(phase, tag=''):
            """Attach the runtime T265, first performing the SDK boot upload when needed."""
            identity = None
            probe_deadline = time.monotonic() + 45
            while identity is None and time.monotonic() < probe_deadline:
                identity = export_identity()
                if identity is None:
                    time.sleep(.5)
            announce(tag+'export_identity', {'vid_pid': None if identity is None else '%04x:%04x' % identity})
            if identity == BOOT:
                # Cold-booted/reset T265: attach the boot device, let the SDK upload its RAM
                # runtime image, then re-attach the re-enumerated runtime device.
                boot_dir = phase / 'boot-phase'
                boot_dir.mkdir(mode=0o700)
                begin = time.monotonic()
                code = command(tag+'boot-root-attach', root_command + ['attach', '--session', str(boot_dir)], 120)
                announce(tag+'boot_attach', {'exit_code': code})
                if code:
                    raise RuntimeError('Boot-mode kernel attachment failed')
                attached.append(boot_dir)
                boot_env = dict(os.environ, T265_REBORN_CHUNKED_BOOT='1')
                code = command(tag+'boot-trigger', ['timeout', '30', 'bash', str(ROOT / 'scripts/python_legacy.sh'), '-B',
                                                    str(ROOT / 'tools/t265_boot_trigger.py'), '--seconds', '12'], 40, boot_env)
                gone_deadline = time.monotonic() + 15
                while vhci_used_ports() and time.monotonic() < gone_deadline:
                    time.sleep(.2)
                boot_ports_left = vhci_used_ports()
                detach_code = detach(boot_dir, tag+'boot-root-detach')
                runtime_deadline = time.monotonic() + 90
                identity = None
                while identity != RUNTIME and time.monotonic() < runtime_deadline:
                    time.sleep(1)
                    identity = export_identity()
                announce(tag+'boot_upload', {'trigger_exit': code, 'vhci_ports_after_upload': boot_ports_left,
                                             'boot_detach_exit': detach_code, 'boot_to_runtime_s': round(time.monotonic()-begin, 3),
                                             'reenumerated': None if identity is None else '%04x:%04x' % identity})
                if identity != RUNTIME:
                    raise RuntimeError('T265 did not re-enumerate in runtime mode after the SDK boot upload')
            elif identity != RUNTIME:
                raise RuntimeError('Transport export is not a T265')
            code = command(tag+'root-attach', root_command + ['attach', '--session', str(phase)], 120)
            announce(tag+'attach', {'exit_code': code})
            if code:
                raise RuntimeError('Kernel attachment failed')
            attached.append(phase)
            attachment = json.loads((phase / 'kernel-attachment.json').read_text())
            device = Path('/sys/bus/usb/devices') / attachment['local_bus']
            node = Path('/dev/bus/usb') / f"{int((device / 'busnum').read_text()):03d}" / f"{int((device / 'devnum').read_text()):03d}"
            access_deadline = time.monotonic() + 3
            while not os.access(node, os.R_OK | os.W_OK) and time.monotonic() < access_deadline:
                time.sleep(.1)
            access = os.access(node, os.R_OK | os.W_OK)
            info = node.stat()
            announce(tag+'node_access', {'read_write': access, 'uid': info.st_uid,
                                         'mode': oct(info.st_mode & 0o777), 'speed_mbps': (device / 'speed').read_text().strip()})
            if not access:
                raise RuntimeError('Current user cannot open the USB node; no permission changes performed')

        bring_up(session)
        env = dict(os.environ)
        env['LD_LIBRARY_PATH'] = str(ROOT / 'install/legacy-2.50.0/lib') + (':' + env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
        smoke = [str(ROOT / 'build/tools/t265-smoke'), '--seconds', '5', '--cycles', '3',
                 '--sdk-log', str(session / 'wsl-sdk.log')]
        if args.record:
            smoke += ['--record', str(session / 'capture.bag')]
        code = 0 if args.skip_smoke else command('wsl-smoke', smoke, min(60, deadline - time.monotonic() - 30), env)
        announce('smoke', {'exit_code': code, 'skipped': args.skip_smoke})
        quality_pass = code == 0
        if code:
            data = json.loads((session / 'wsl-smoke.stdout').read_text())
            required = ('Pose:0', 'Gyro:0', 'Accel:0', 'Fisheye:1', 'Fisheye:2')
            usable = bool(data.get('cycles')) and all(
                c.get('clean_shutdown') and all(c.get('streams', {}).get(s, {}).get('count', 0) > 0 for s in required)
                for c in data['cycles'])
            if not args.viewer_on_stream_data or not usable:
                raise RuntimeError('WSL streaming probe failed; inspect private SDK evidence')
            announce('viewer_diagnostic_only', {'stream_quality': 'FAIL', 'all_five_streams_present': True})
        if args.features:
            feature_command = ['bash', str(ROOT / 'scripts/python_legacy.sh'),
                               str(ROOT / 'tools/t265_feature_probe.py'), '--output', str(session / 'features'),
                               '--seconds', str(args.feature_seconds)]
            if args.map_roundtrip:
                feature_command += ['--map-roundtrip', '--import-map', str(args.import_map.resolve()),
                                    '--import-map-sha256', args.import_map_sha256,
                                    '--relocalization-seconds', str(args.relocalization_seconds)]
            announce('features_started', {'observation_seconds': args.feature_seconds})
            code = command('features', feature_command,
                           min(args.feature_seconds + args.relocalization_seconds + 40,
                               deadline - time.monotonic() - 20))
            announce('features', {'exit_code': code})
            quality_pass = quality_pass and code == 0
        if args.live_mapper:
            live_seconds = min(args.live_mapper, int(deadline - time.monotonic() - 40))
            if live_seconds < 10:
                raise RuntimeError('Insufficient trial time left for the live mapper')
            live_command = ['bash', str(ROOT / 'scripts/python_live.sh'), '-B', str(ROOT / 'examples/live_mapper.py'),
                            '--source', 'sdk', '--seconds', str(live_seconds),
                            '--output', str(session / 'live-mapper')] + args.live_args.split()
            if args.ros_check:
                live_command = ['bash', str(ROOT / 'scripts/ros_viz.sh'), 'python', '-B', str(ROOT / 'tests/check_ros_live.py'),
                                '--mapper-command', json.dumps(live_command + ['--ros']), '--seconds', str(live_seconds),
                                '--output', str(session / 'ros-live')] + (['--rviz'] if args.rviz else [])
            announce('live_mapper_started', {'seconds': live_seconds, 'args': args.live_args})
            live_begin = time.monotonic()
            code = command('live-mapper', live_command, live_seconds + (90 if args.ros_check else 35))
            announce('live_mapper', {'exit_code': code, 'elapsed_s': round(time.monotonic()-live_begin, 3),
                                     'vhci_ports_after': vhci_used_ports()})
            quality_pass = quality_pass and code == 0
            current = session
            stall_resets = []
            while (code and len(stall_resets) < args.reset_on_stall and vhci_used_ports()
                   and deadline-time.monotonic() > 150):
                # Video stalls under host load left the device video-dead until a reset (2026-10-04).
                n = len(stall_resets)+1
                output = current / 'live-mapper' if current == session else current / 'live-mapper'
                try:
                    errors = json.loads((output / 'summary.json').read_text()).get('errors', [])
                except (OSError, ValueError):
                    errors = ['summary unavailable']
                if not any('TimeoutError' in e for e in errors):
                    break
                stall_at = time.monotonic()
                tag = f'stall{n}-'
                phase = session / f'stall-{n}'
                phase.mkdir(mode=0o700)
                reset_code = command(tag+'hw-reset', ['timeout', '30', 'bash', str(ROOT / 'scripts/python_legacy.sh'), '-B',
                                                      str(ROOT / 'tools/t265_hw_reset.py')], 40)
                gone_deadline = time.monotonic() + 15
                while vhci_used_ports() and time.monotonic() < gone_deadline:
                    time.sleep(.2)
                detach(current, tag+'old-detach')
                if reset_code:
                    stall_resets.append({'reset_exit': reset_code})
                    break
                bring_up(phase, tag)
                remaining = int(deadline - time.monotonic() - 40)
                command_n = ['bash', str(ROOT / 'scripts/python_live.sh'), '-B', str(ROOT / 'examples/live_mapper.py'),
                             '--source', 'sdk', '--seconds', str(remaining),
                             '--output', str(phase / 'live-mapper')] + strip_reset(args.live_args.split())
                code = command(tag+'live-mapper', command_n, remaining + 35)
                stall_resets.append({'reset_exit': reset_code, 'recovery_s': round(time.monotonic()-stall_at, 3),
                                     'mapper_exit': code, 'mapper_seconds': remaining})
                current = phase
                announce('stall_resets', stall_resets)
            if stall_resets:
                quality_pass = code == 0
            if code and args.recover_after_loss and not vhci_used_ports():
                # Device loss (e.g. cable pulled): the kernel already dropped the port.
                lost_at = time.monotonic()
                detach(session, 'lost-detach')
                identity = None
                while identity is None and time.monotonic()-lost_at < 240 and deadline-time.monotonic() > args.recover_after_loss+90:
                    time.sleep(2)
                    identity = export_identity()
                announce('device_returned', {'vid_pid': None if identity is None else '%04x:%04x' % identity,
                                             'wait_s': round(time.monotonic()-lost_at, 3)})
                if identity is None:
                    raise RuntimeError('Device did not return within the bounded wait')
                phase = session / 'reconnect-1'
                phase.mkdir(mode=0o700)
                bring_up(phase, 'reconnect-')
                recover_command = ['bash', str(ROOT / 'scripts/python_live.sh'), '-B', str(ROOT / 'examples/live_mapper.py'),
                                   '--source', 'sdk', '--seconds', str(args.recover_after_loss),
                                   '--output', str(phase / 'live-mapper')] + strip_reset(args.live_args.split())
                code = command('reconnect-live-mapper', recover_command, args.recover_after_loss + 35)
                announce('reconnect_live_mapper', {'exit_code': code, 'recovery_s_since_loss': round(time.monotonic()-lost_at, 3)})
                quality_pass = code == 0
        cycle_results = []
        for cycle in range(args.start_stop_cycles):
            begin = time.monotonic()
            cycle_command = ['bash', str(ROOT / 'scripts/python_live.sh'), '-B', str(ROOT / 'examples/live_mapper.py'),
                             '--source', 'sdk', '--seconds', '10', '--output', str(session / f'cycle-{cycle+1:02d}')] \
                + args.live_args.split()
            code = command(f'cycle-{cycle+1:02d}', cycle_command, 60)
            summary = json.loads((session / f'cycle-{cycle+1:02d}/summary.json').read_text()) if code in (0, 1) else {}
            cycle_results.append({'exit_code': code, 'wall_s': round(time.monotonic()-begin, 3),
                                  'frames_in': summary.get('counters', {}).get('frames_in'),
                                  'processed': summary.get('counters', {}).get('processed'),
                                  'poses': summary.get('sdk', {}).get('received_counts', {}).get('stream.pose:0'),
                                  'errors': summary.get('errors'), 'threads_alive': summary.get('threads_alive_after_stop')})
            quality_pass = quality_pass and code == 0
        if args.start_stop_cycles:
            announce('start_stop_cycles', cycle_results)
        for cycle in range(args.reset_cycles):
            tag = f'reset{cycle+1}-'
            phase = session / f'reset-{cycle+1}'
            phase.mkdir(mode=0o700)
            code = command(tag+'hw-reset', ['timeout', '20', 'bash', str(ROOT / 'scripts/python_legacy.sh'), '-B',
                                            str(ROOT / 'tools/t265_hw_reset.py')], 30)
            gone_deadline = time.monotonic() + 15
            while vhci_used_ports() and time.monotonic() < gone_deadline:
                time.sleep(.2)
            left = vhci_used_ports()
            previous = session if cycle == 0 else session / f'reset-{cycle}'
            detach_code = detach(previous, tag+'old-detach')
            announce(tag+'hw_reset', {'exit_code': code, 'vhci_ports_after_reset': left, 'old_detach_exit': detach_code})
            if code:
                raise RuntimeError('SDK hardware reset command failed')
            bring_up(phase, tag)
            check = [str(ROOT / 'build/tools/t265-smoke'), '--seconds', '5', '--cycles', '1',
                     '--sdk-log', str(phase / 'wsl-sdk.log')]
            code = command(tag+'smoke', check, 45, env)
            announce(tag+'smoke', {'exit_code': code})
            quality_pass = quality_pass and code == 0
        if not args.no_viewer:
            observe = max(0, min(120, int(deadline - time.monotonic() - 25)))
            announce('viewer_launch', {'observation_seconds': observe, 'human_confirmation': 'NOT_TESTED'})
            code = command('viewer', [sys.executable, '-B', str(ROOT / 'scripts/viewer_smoke.py'),
                                     '--observe-seconds', str(observe), '--report-dir', str(session / 'viewer')],
                           observe + 25)
            announce('viewer_process', {'exit_code': code})
        result['status'] = 'FINISHED' if code == 0 and quality_pass else 'FAIL'
    except Exception as error:
        result['status'] = 'FAIL'
        result['error'] = str(error)
        print(json.dumps({'status': 'FAIL', 'error': str(error)}), flush=True)
    finally:
        session.mkdir(parents=True, exist_ok=True)
        for index, phase in enumerate(reversed(list(attached))):
            try:
                code = command(f'cleanup-detach-{index}', root_command + ['detach', '--session', str(phase)], 15)
                result['steps'][f'detach:{phase.relative_to(session.parent)}'] = {'exit_code': code}
                if code:
                    result['status'] = 'CLEANUP_FAILED'
            except Exception as error:
                result['status'] = 'CLEANUP_FAILED'
                result['cleanup_error'] = str(error)
        (session / 'stop').touch()
        if proxy is not None:
            try:
                proxy.wait(timeout=12)
            except subprocess.TimeoutExpired:
                # The Windows worker also has its own original-deadline watchdog.
                proxy.terminate()
                proxy.wait(timeout=5)
                result['status'] = 'CLEANUP_FAILED'
            result['transport_exit'] = proxy.returncode
        proxy_log.seek(0)
        (session / 'transport.stdout').write_bytes(proxy_log.read())
        proxy_log.close()
        (session / 'trial.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result), flush=True)
    if result['status'] != 'FINISHED':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
