#!/usr/bin/env python3
"""EXPLORATORY (not pre-registered; cannot change D4 verdicts): coverage-matched controls for T1.

Is T1's lower gross-error rate more than what single-frame filters give at the
same retention? Controls per target: (a) nearest-first range cut at T1's
retention, (b) the M1 confidence mask (discontinuity + low texture), (c) random
subset at T1's retention.
"""
import json
from pathlib import Path
import sys

import numpy as np
import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from map_quality_common import ROOT, Run  # noqa: E402
from t265_reborn.geometry import world_rectified  # noqa: E402
from t265_reborn.map_quality import HistoryEntry, temporal_confirm, confidence_mask  # noqa: E402
from temporal_fusion_d4 import reference_view  # noqa: E402


def main():
    out = ROOT/'private/map-quality/d4-controls-1'
    out.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    rng = np.random.default_rng(7)
    result = {'label': 'EXPLORATORY', 'runs': {}}
    for name in ('office1-5', 'office1-7'):
        run = Run(name)
        R1, K, B = run.stereo.R1, run.stereo.K, run.stereo.baseline
        acc = {k: [0, 0] for k in ('t0', 't1', 'range', 'conf', 'random', 't1_and_conf')}
        far = {k: [0, 0] for k in ('t0', 't1')}
        for s in run.reference_samples():
            f = s.frame_number
            entries = []
            for fn in [f-2*i for i in range(5)]:
                pose = run.firmware_pose(run.stamp(fn))
                frame, d = run.depth(fn, pose)
                entries.append((d, HistoryEntry(d.depth, world_rectified(pose, run.cal_fw, R1), pose.confidence, 0, frame.timestamp_s)))
            d0, cur = entries[0]
            ref, _ = reference_view(run, s, R1, K)
            fused, _ = temporal_confirm(cur, [e[1] for e in entries[1:]], K, B, k=2, mode='current')
            sup = np.isfinite(ref)
            v0 = np.isfinite(d0.depth) & sup
            m1 = np.isfinite(fused) & sup
            keep_n = int(m1.sum())
            z = np.where(v0, d0.depth, np.inf).ravel()
            order = np.argsort(z, kind='stable')[:keep_n]
            mr = np.zeros(z.shape, bool); mr[order] = True; mr = mr.reshape(v0.shape)
            mc = confidence_mask(d0) & sup
            idx = np.flatnonzero(v0); pick = rng.choice(idx, keep_n, replace=False)
            mrand = np.zeros(v0.size, bool); mrand[pick] = True; mrand = mrand.reshape(v0.shape)
            err = np.abs(d0.depth-ref) > .25*ref
            for k, m in (('t0', v0), ('t1', m1), ('range', mr), ('conf', mc), ('random', mrand), ('t1_and_conf', m1 & mc)):
                acc[k][0] += int((err & m).sum()); acc[k][1] += int(m.sum())
            for k, m in (('t0', v0), ('t1', m1)):
                mm = m & (ref < 2.)
                far[k][0] += int((err & mm).sum()); far[k][1] += int(mm.sum())
        base = acc['t0'][0]/acc['t0'][1]
        result['runs'][name] = {k: dict(gross_rate=v[0]/max(v[1], 1), retention=v[1]/acc['t0'][1],
                                        ratio_vs_t0=(v[0]/max(v[1], 1))/base) for k, v in acc.items()}
        result['runs'][name]['below_2m'] = {k: dict(gross_rate=v[0]/max(v[1], 1), pixels=v[1]) for k, v in far.items()}
    (out/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=1))


if __name__ == '__main__':
    main()
