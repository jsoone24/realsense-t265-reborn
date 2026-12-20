#!/usr/bin/env python3
"""Prepare, then explicitly approve a bounded private recording comparison on Nano.

Uses the existing authenticated SSH master, strict board identity and both shared
locks. Transfers only the reviewed archive to a new scratch directory, never an
OS installation. --prepare is local; --run requires private-data transfer approval.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument('--prepare', action='store_true')
    action.add_argument('--run', action='store_true')
    p.add_argument('--session', type=Path, required=True)
    p.add_argument('--recording', type=Path)
    p.add_argument('--lab-root', type=Path)
    p.add_argument('--control-path', type=Path)
    p.add_argument('--cpu-evidence', type=Path)
    p.add_argument('--archive-sha256')
    a = p.parse_args()
    os.umask(0o077)
    session = a.session.resolve()
    session.relative_to(ROOT / 'private/nano-recorded')
    if a.prepare:
        if not a.recording:
            p.error('--prepare requires an existing private recording')
        recording = a.recording.resolve(strict=True)
        recording.relative_to(ROOT / 'private')
        if shutil.disk_usage(ROOT).free < 256 * 1024 * 1024:
            raise RuntimeError('Insufficient scratch disk budget')
        from t265_reborn.recording import RecordingSource, Recorder
        source = RecordingSource(recording)
        session.mkdir(parents=True, exist_ok=False, mode=0o700)
        stage = session / 'stage'
        stage.mkdir(mode=0o700)
        selected = []
        with Recorder(stage / 'recording', source.calibration) as recorder:
            for frame in source:
                if frame.pose is None:
                    continue
                recorder.append(frame)
                selected.append(frame.sequence)
                if len(selected) == 30:
                    break
        if len(selected) != 30:
            raise RuntimeError('Thirty pose-aligned real pairs required')
        shutil.copytree(ROOT / 'src/t265_reborn', stage / 'modules/t265_reborn',
                        ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy2(ROOT / 'tools/recorded_edge_benchmark.py', stage / 'probe.py')
        archive = session / 'recorded.tar.gz'
        with tarfile.open(archive, 'w:gz', compresslevel=1) as tar:
            for file in sorted(stage.rglob('*')):
                if file.is_file():
                    tar.add(file, arcname=str(file.relative_to(stage)), recursive=False)
        size = archive.stat().st_size
        if size > 48 * 1024 * 1024:
            raise RuntimeError('Transfer exceeds 48MiB budget')
        prepared = {'status': 'PREPARED_LOCAL_ONLY', 'archive_bytes': size,
                    'archive_sha256': sha(archive), 'frames': 30, 'sequences': selected,
                    'source_manifest_sha256': sha(recording / 'manifest.json'),
                    'input_manifest_sha256': sha(stage / 'recording/manifest.json'),
                    'source_sha256': {str(f.relative_to(stage)): sha(f) for f in sorted(stage.rglob('*.py'))},
                    'limits': {'transfer_seconds': 60, 'execution_seconds': 120, 'virtual_memory_kib': 1048576}}
        (session / 'prepared.json').write_text(json.dumps(prepared, indent=2) + '\n')
        print(json.dumps(prepared))
        return
    if not all((a.lab_root, a.control_path, a.cpu_evidence, a.archive_sha256)):
        p.error('--run requires lab, authenticated control path, CPU evidence and approved archive hash')
    if (session / 'result.json').exists():
        raise RuntimeError('Use a new prepared session instead of overwriting evidence')
    prepared = json.loads((session / 'prepared.json').read_text())
    archive = session / 'recorded.tar.gz'
    if sha(archive) != a.archive_sha256 or a.archive_sha256 != prepared['archive_sha256']:
        raise RuntimeError('Prepared archive differs from the approved hash')
    cpu = json.loads(a.cpu_evidence.read_text())
    runtime = cpu['runtime_directory']
    if (cpu['status'] != 'PASS_REAL_HW' or not re.fullmatch(r'/tmp/jetpack-lab\.[A-Za-z0-9]{10}', runtime)
            or not re.fullmatch('[0-9a-f]{64}', cpu['archive_sha256'])):
        raise RuntimeError('Verified runtime evidence required')
    sys.path.insert(0, str(a.lab_root.resolve() / 'tools'))
    import lablib, labremote
    from labprocess import run
    c = lablib.config(a.lab_root / '.local/nano.json')
    c['control_path'] = lablib.control_socket(a.control_path)
    result = {'status': 'RUNNING', 'archive_sha256': a.archive_sha256,
              'archive_bytes': archive.stat().st_size, 'runtime_evidence_sha256': sha(a.cpu_evidence)}
    remote = None

    def execute(name, script, timeout):
        response = run(lablib.ssh(c) + ['sh -s'], data=script, timeout=timeout)
        for stream in ('stdout', 'stderr'):
            (session / (name + '.' + stream)).write_text(response[stream])
        return response

    try:
        with lablib.lock(c['serial']):
            try:
                identity = execute('identity', labremote.IDENTITY, 20)
                if identity['exit_code']:
                    raise lablib.Blocked('Identity query failed')
                lablib.verify(identity['stdout'], c['serial'])
                prepare = execute('prepare', labremote.deploy(c['serial'], 'set -eu\ntrue\n', seconds=5), 20)
                if prepare['exit_code']:
                    raise lablib.Blocked('Scratch preparation failed')
                remote = labremote.directory_from_output(prepare['stdout'])
                result['private_scratch'] = remote
                guard = labremote.guard(c['serial']) + labremote.remote_lock(c['serial'])
                guard += 'd=' + shlex.quote(remote) + '\n[ -d "$d" ] && [ ! -L "$d" ]\n'
                guard += '[ "$(stat -c %u "$d")" = "$(id -u)" ]\n'
                marker = 'printf "%s\\n" ' + shlex.quote(a.archive_sha256) + ' > "$d/recorded.owner"\n'
                transfer = guard + '[ "$(df -Pk "$d" | awk \'NR==2 {print $4}\')" -gt 262144 ]\n'
                transfer += '[ ! -e "$d/recorded.tar.gz" ]\n' + marker + 'cat > "$d/recorded.tar.gz"\n'
                transfer += 'printf "%s  %s/recorded.tar.gz\\n" ' + shlex.quote(a.archive_sha256) + ' "$d" | sha256sum -c -\n'
                with archive.open('rb') as file:
                    transferred = subprocess.run(lablib.ssh(c) + ['sh -c ' + shlex.quote(transfer)],
                                                 stdin=file, capture_output=True, timeout=60)
                (session / 'transfer.log').write_bytes(transferred.stdout + transferred.stderr)
                if transferred.returncode:
                    raise lablib.Blocked('Recording transfer failed')
                payload = 'set -eu\numask 077\nulimit -c 0\nulimit -v 1048576\ncd -- ' + shlex.quote(remote) + '\n'
                payload += 'r=' + shlex.quote(runtime) + '\n'
                payload += 'printf "%s  %s/runtime.tar.gz\\n" ' + shlex.quote(cpu['archive_sha256']) + ' "$r" | sha256sum -c -\n'
                payload += 'printf "%s  recorded.tar.gz\\n" ' + shlex.quote(a.archive_sha256) + ' | sha256sum -c -\n'
                payload += '''tar --no-same-owner -xzf recorded.tar.gz
mkdir -p tmp
export TMPDIR="$PWD/tmp" PYTHONHOME="$r/python" PYTHONPATH="$PWD/modules:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$r/runtime" "$r/python/bin/python3.12" -B probe.py --recording recording --output output
'''
                (session / 'execution.sh').write_text(payload)
                measured = execute('benchmark', labremote.deploy(c['serial'], payload, seconds=120), 145)
                lines = [line.removeprefix('RECORDED_EDGE_RESULT=') for line in measured['stdout'].splitlines()
                         if line.startswith('RECORDED_EDGE_RESULT=')]
                if measured['exit_code'] or len(lines) != 1:
                    raise RuntimeError('Bounded Nano replay failed; inspect private evidence')
                result['measurement'] = json.loads(lines[0])
                result['status'] = 'PASS_REAL_HW' if result['measurement']['status'] == 'PASS' else 'FAIL_REAL_HW'
            finally:
                if remote:
                    # Delete only this invocation's scratch, after owner/identity/marker checks.
                    cleanup = labremote.guard(c['serial']) + labremote.remote_lock(c['serial'])
                    cleanup += 'd=' + shlex.quote(remote) + '\n[ -d "$d" ] && [ ! -L "$d" ]\n'
                    cleanup += '[ "$(stat -c %u "$d")" = "$(id -u)" ]\n'
                    cleanup += '[ ! -L "$d/recorded.owner" ]\n[ "$(cat "$d/recorded.owner")" = ' + shlex.quote(a.archive_sha256) + ' ]\n'
                    cleanup += 'rm -rf -- "$d"\n[ ! -e "$d" ]\n'
                    cleaned = execute('cleanup', cleanup, 20)
                    result['private_copy_cleanup_exit'] = cleaned['exit_code']
                    if cleaned['exit_code']:
                        result['status'] = 'CLEANUP_FAILED'
    except (lablib.Blocked, OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        status = 'BLOCKED' if isinstance(error, lablib.Blocked) else 'FAIL'
        result.update(status='CLEANUP_FAILED' if result.get('private_copy_cleanup_exit', 0) else status,
                      reason=str(error))
    (session / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'status': result['status'], 'report': str(session / 'result.json'),
                      'reason': result.get('reason'), 'cleanup_exit': result.get('private_copy_cleanup_exit')}))
    if result['status'] != 'PASS_REAL_HW':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
