#!/usr/bin/env python3
import base64
import hashlib
import json
from pathlib import Path
import shlex
import sys

import argparse
p = argparse.ArgumentParser(description='Retrieve saved firmware wheel outputs privately; no image transfer or device action')
p.add_argument('--evidence', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
p.add_argument('--control-path', type=Path, required=True)
p.add_argument('--lab-root', type=Path, required=True, help='Path to a trusted JetPack lab checkout')
a = p.parse_args()
lab = a.lab_root.resolve(strict=True)
sys.path.insert(0, str(lab / 'tools'))
import lablib
import labremote
from labprocess import run
root = Path(__file__).resolve().parents[1]
a.evidence.resolve().relative_to(root / 'private/nano-wheel')
a.output.resolve().relative_to(root / 'private/nano-wheel')
evidence = json.loads(a.evidence.read_text())
trial = evidence.get('trial_name')
if trial is None:
    import re
    match = re.search(r'--output private/(trial-[1-9][0-9]*) ', (a.evidence.parent / 'execution.sh').read_text())
    if not match: raise ValueError('Exact trial output path required')
    trial = match.group(1)

target = a.output
target.mkdir(mode=0o700, exist_ok=False)
c = lablib.config(lab / '.local/nano.json')
c['control_path'] = lablib.control_socket(a.control_path)
directory = evidence['data_directory']
if not labremote.REMOTE_DIR.fullmatch(directory):raise ValueError('Unsafe scratch')
names = ['private/' + trial + '/' + name for name in
          ('raw-1.json', 'wheel-1.json', 'raw-2.json', 'wheel-2.json', 'result.json',
           'applied-calibration.json', 'original-calibration.json', 'firmware-sdk.log', 'recovery.json',
           'recovery.stderr', 'stages.jsonl', 'stalled-stack.log', 'progress.json')]
payload = 'set -eu\nd=' + shlex.quote(directory) + '\n'
payload += '[ -d "$d" ] && [ ! -L "$d" ] && [ "$(stat -c %u "$d")" = "$(id -u)" ]\n'
payload += 'for rel in ' + ' '.join(shlex.quote(n) for n in names) + '; do\n'
payload += '''if [ ! -e "$d/$rel" ]; then printf 'ABSENT:%s\\n' "$rel"; continue; fi
[ -f "$d/$rel" ] && [ ! -L "$d/$rel" ]
[ "$(stat -c %u "$d/$rel")" = "$(id -u)" ]
[ "$(stat -c %s "$d/$rel")" -le 8388608 ]
printf 'FILE:%s:' "$rel"
base64 < "$d/$rel" | tr -d '\\n'
printf '\\n'
done
'''
import subprocess
subprocess.run(['sh', '-n'], input=payload, text=True, check=True, timeout=5)
with lablib.lock(c['serial']):
    identity = run(lablib.ssh(c) + ['sh -s'], data=labremote.IDENTITY, timeout=20)
    if identity['exit_code']:raise RuntimeError('Identity read failed')
    lablib.verify(identity['stdout'], c['serial'])
    response = run(lablib.ssh(c) + ['sh -s'],
                   data=labremote.guard(c['serial']) + labremote.remote_lock(c['serial']) + payload,
                   timeout=60, max_output=64 * 1024**2)
    if response['exit_code'] or len(response['stdout']) > 64 * 1024**2:
        raise RuntimeError('Bounded private retrieval failed')
    files, missing = {}, []
    for line in response['stdout'].splitlines():
        if line.startswith('ABSENT:'):
            name = line.removeprefix('ABSENT:')
            if name not in names:raise ValueError('Unexpected missing name')
            missing.append(name);continue
        kind, name, encoded = line.split(':', 2)
        if kind != 'FILE' or name not in names or name in files:raise ValueError('Unexpected artifact')
        data = base64.b64decode(encoded, validate=True)
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_bytes(data)
        files[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    if len(files) + len(missing) != len(names):raise ValueError('Incomplete retrieval')
    (target / 'manifest.json').write_text(json.dumps({'files': files, 'missing': missing,
         'strict_board_identity': True, 'shared_local_remote_lock': True,
         'source': 'Saved public-data firmware outputs and bounded logs; no image retrieval'}, indent=2) + '\n')
    print(json.dumps({'status': 'PASS_READ_ONLY_RETRIEVAL', 'files': len(files),
                      'bytes': sum(f['bytes'] for f in files.values()), 'missing': missing}))
