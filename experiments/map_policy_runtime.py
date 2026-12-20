#!/usr/bin/env python3
"""Per-frame runtime of D8 insertion policies at 424x400 (WSL CPU, single process, cv2 1 thread).

Each policy is timed alone on the same 150 office1-7 frames (15 Hz stride),
after the depth map is computed; reports filter-only and filter+integrate ms.
"""
import json
from pathlib import Path
import sys
import time

import numpy as np
import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from map_quality_common import ROOT, Run  # noqa: E402
from octomap_quality_d8 import POLICIES  # noqa: E402


def main():
    out = ROOT/'private/map-quality/runtime-1'
    out.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    run = Run('office1-7')
    frames = [fn for fn in run.frame_numbers if run.stamp(fn) >= .75 and (fn-1) % 2 == 0][100:250]
    data, depth_ms = [], []
    for fn in frames:
        pose = run.firmware_pose(run.stamp(fn))
        t = time.perf_counter(); frame, depth = run.depth(fn, pose); depth_ms.append((time.perf_counter()-t)*1000)
        data.append((frame, depth))
    result = {'frames': len(frames), 'depth_with_load_resize_ms_median': float(np.median(depth_ms)),
              'cpu': open('/proc/cpuinfo').read().split('model name')[1].split('\n')[0].strip(': '),
              'loadavg_start': open('/proc/loadavg').read().split()[:3], 'policies': {}}
    for name, factory in POLICIES.items():
        m = factory()
        total = []
        for frame, depth in data:
            t = time.perf_counter(); m.integrate(frame, depth, run.cal_fw); total.append((time.perf_counter()-t)*1000)
        filt = getattr(m, 'filter_ms', [])
        result['policies'][name] = dict(total_ms_median=float(np.median(total)), total_ms_p95=float(np.percentile(total, 95)),
                                        filter_ms_median=float(np.median(filt)) if filt else 0.,
                                        filter_ms_p95=float(np.percentile(filt, 95)) if filt else 0.)
    result['loadavg_end'] = open('/proc/loadavg').read().split()[:3]
    (out/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=1))


if __name__ == '__main__':
    main()
