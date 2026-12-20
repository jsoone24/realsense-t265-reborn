#!/usr/bin/env python3
"""Same private recording and CPU settings on desktop and Nano; no SDK dependency."""
import argparse
import hashlib
import json
import platform
import resource
from pathlib import Path
import cv2
import numpy as np
from t265_reborn.pipeline import run
from t265_reborn.recording import RecordingSource, digest_file
from t265_reborn.sources import ResizedSource


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recording', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    result = {'schema': 1, 'machine': platform.machine(), 'python': platform.python_version(),
              'numpy': np.__version__, 'opencv': cv2.__version__, 'opencv_threads': cv2.getNumThreads(),
              'input_manifest_sha256': digest_file(args.recording / 'manifest.json'), 'repeats': [],
              'scope': 'Recorded real images; CPU edge processing, no independent accuracy reference'}
    for repeat in range(3):
        source = ResizedSource(RecordingSource(args.recording), 424, 400)
        target = args.output / str(repeat)
        summary = run(source, target, profile='edge', max_frames=30)
        # Hash decoded output, not ZIP container timestamps. Raw outputs stay private.
        with np.load(target / 'last-depth.npz', allow_pickle=False) as data:
            valid = data['valid']
            depth = np.where(valid, data['depth'], 0).astype('<f4')
            summary['last_valid_sha256'] = hashlib.sha256(valid.tobytes()).hexdigest()
            summary['last_depth_sha256'] = hashlib.sha256(depth.tobytes()).hexdigest()
        summary['repeat'] = repeat
        summary['process_high_water_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        result['repeats'].append(summary)
    result['status'] = 'PASS' if all(r['frames'] == 30 and r['integrated_frames'] == 30
                                    for r in result['repeats']) else 'FAIL'
    (args.output / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print('RECORDED_EDGE_RESULT=' + json.dumps(result, allow_nan=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
