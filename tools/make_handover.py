#!/usr/bin/env python3
"""Build a provenance-preserving research handover package (no large data, no images).

Packs listed repository files (committed or not) and optional external worktree files
into private/handover/<owner>/<label>/package.tar.gz with MANIFEST.json: per-file
SHA256, git HEAD and whether each file is committed/modified/untracked, worktree base
commits, protocol hashes, known failures/limits and the read-only data paths a
receiving repo must configure locally. A keeps its copies unchanged.
"""
import argparse, hashlib, io, json, subprocess, tarfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args, cwd=ROOT):
    return subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, timeout=30).stdout.strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--owner', required=True, help='Receiving research line, e.g. B-depth, C-integrity')
    p.add_argument('--label', required=True)
    p.add_argument('--spec', type=Path, required=True, help='JSON: files, worktrees, data_paths, known_failures, notes')
    a = p.parse_args()
    spec = json.loads(a.spec.read_text())
    out = ROOT/'private/handover'/a.owner/a.label
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = {'schema': 1, 'owner': a.owner, 'label': a.label, 'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                'source_repo_head': git('rev-parse', 'HEAD'), 'files': [], 'worktrees': [],
                'data_paths_read_only': spec.get('data_paths', {}), 'known_failures': spec.get('known_failures', []),
                'notes': spec.get('notes', ''), 'platform_policy': (
                    'A keeps its copies unchanged until the receiving repo confirms reproduction; only a verified '
                    'specific version may return to A as an optional backend. A must not depend on research main.')}
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
        for rel in spec.get('files', []):
            path = ROOT/rel
            status = git('status', '--porcelain', '--', rel)
            state = 'committed' if not status else ('untracked' if status.startswith('??') else 'modified')
            manifest['files'].append({'path': rel, 'sha256': sha(path), 'bytes': path.stat().st_size, 'state': state,
                                      'last_commit': git('log', '-1', '--format=%H', '--', rel) or None})
            tar.add(path, arcname='repo/'+rel)
        for wt in spec.get('worktrees', []):
            base = Path(wt['path'])
            entry = {'path': str(base), 'base_commit': git('rev-parse', 'HEAD', cwd=base),
                     'status': git('status', '--porcelain', cwd=base).splitlines(), 'files': []}
            for rel in wt['files']:
                fp = base/rel
                if fp.stat().st_size > wt.get('max_bytes', 5_000_000):
                    entry['files'].append({'path': rel, 'sha256': sha(fp), 'bytes': fp.stat().st_size, 'packed': False})
                    continue
                entry['files'].append({'path': rel, 'sha256': sha(fp), 'bytes': fp.stat().st_size, 'packed': True})
                tar.add(fp, arcname=f"worktree-{base.name}/{rel}")
            manifest['worktrees'].append(entry)
        data = json.dumps(manifest, indent=2).encode()
        info = tarfile.TarInfo('MANIFEST.json'); info.size = len(data); info.mtime = int(time.time())
        tar.addfile(info, io.BytesIO(data))
    (out/'package.tar.gz').write_bytes(buffer.getvalue())
    (out/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    print(json.dumps({'package': str(out/'package.tar.gz'), 'sha256': hashlib.sha256(buffer.getvalue()).hexdigest(),
                      'files': len(manifest['files']), 'worktree_files': sum(len(w['files']) for w in manifest['worktrees'])}))


if __name__ == '__main__':
    main()
