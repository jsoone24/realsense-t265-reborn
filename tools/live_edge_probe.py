#!/usr/bin/env python3
"""Bounded on-device capture -> neutral record -> CPU edge processing comparison.

Real frames stay in private storage on the collector host. The owned RAM buffer
holds at most60 stereo pairs; compression and depth run after the sensor closes.
This tests a short recording workflow, not sustained simultaneous processing.
"""
import json
from pathlib import Path
import platform
import resource
import shutil
import time
import cv2
from t265_reborn.sdk import SDKSource
from t265_reborn.recording import Recorder, RecordingSource, digest_file
from t265_reborn.sources import ResizedSource
from t265_reborn.pipeline import run


def main():
    output = Path('private/live-edge')
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    if shutil.disk_usage(output).free < 256 * 1024 * 1024:
        raise RuntimeError('At least256MiB scratch space required')
    cv2.setNumThreads(1)
    frames = []
    with SDKSource(wait_s=10, queue_size=8) as source:
        start = time.monotonic()
        skipped = 0
        for frame in source:
            if frame.pose is not None:
                frames.append(frame)
            else:
                skipped += 1
            if len(frames) == 60 or time.monotonic() - start >= 10:
                break
        capture = {'observation_seconds': time.monotonic() - start,
                   'received_counts': dict(source.received_counts), 'dropped': source.dropped,
                   'callback_max_ms': source.callback_max_ms, 'discontinuities': list(source.discontinuities),
                   'skipped_before_pose_alignment': skipped, 'owned_pairs': len(frames),
                   'owned_image_bytes': sum(f.left.nbytes + f.right.nbytes for f in frames)}
    # Context exit has already stopped/closed the physical sensor.
    with Recorder(output / 'recording', source.calibration) as recorder:
        for frame in frames:
            recorder.append(frame)
    del frames
    summaries = []
    for width, height, policy, count in ((424, 400, 'none', 60), (212, 200, 'none', 60),
                                        (424, 400, 'fixed', 30)):
        replay = ResizedSource(RecordingSource(output / 'recording'), width, height)
        summary = run(replay, output / f'{width}-{policy}', profile='edge', policy=policy,
                      max_frames=count)
        summary['process_high_water_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        summaries.append(summary)
    result = {'schema': 1, 'machine': platform.machine(), 'capture': capture,
              'record_manifest_sha256': digest_file(output / 'recording/manifest.json'),
              'record_bytes': sum(f.stat().st_size for f in (output / 'recording').iterdir()),
              'processing': summaries,
              'scope': 'Short local recording workflow; no sustained30fps, energy or accuracy claim'}
    result['status'] = 'PASS' if (capture['owned_pairs'] == 60 and capture['dropped'] == 0
        and not capture['discontinuities'] and all(s['frames'] == n for s, n in zip(summaries, (60, 60, 30)))
        and summaries[-1]['checks'] > 0) else 'FAIL'
    (output / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print('NANO_LIVE_RESULT=' + json.dumps(result, allow_nan=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
