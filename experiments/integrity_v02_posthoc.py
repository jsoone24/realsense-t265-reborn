#!/usr/bin/env python3
"""POST-HOC EXPLORATORY controls for integrity_v02_blackbox (defined after test results).

1) Motion-intensity control: AUC of black-box motion magnitudes (pose-derived speed,
   gyro magnitude) against the same natural local-drift labels. If these match the
   detector AUCs, the detector AUCs reflect motion intensity rather than drift.
2) Rates for an IMU combination excluding S2 (S1|S3|S4), whose test FAR failed.
No thresholds are changed; frozen thresholds are read from the main run.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments'))
import integrity_v02_blackbox as m  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--main-run', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    args.output.resolve().relative_to(ROOT / 'private')
    main_result = json.loads((args.main_run / 'result.json').read_text())
    cal, th = main_result['calibration'], main_result['thresholds']
    out = {'label': 'POST_HOC_EXPLORATORY', 'runs': {}}
    for run in m.TEST:
        d = m.load(run)
        g = m.grid_for(d)
        k = m.kinematics(d, g, d['t'], d['p'], d['q'], d['c'])
        s, v = m.statistics(d, k, cal, g, m.pose_steps(d['t'], d['p'], d['q'], g))
        rpe, glob = m.gt_labels(d, g)
        n1 = int(round(1 / m.DT))
        lab = rpe > .025
        controls = {'pose_speed': np.linalg.norm(k['v'], axis=1), 'gyro_magnitude': np.linalg.norm(k['gyro'], axis=1)}
        res = {}
        for name, x in list(controls.items()) + [(n, s[n]) for n in ('S1_gyro', 'S5_wheel')]:
            wm = m.window_mean(x, n1)
            ok = v & np.isfinite(rpe) & np.isfinite(wm)
            res[name] = m.auc(wm[ok], lab[ok])
        # partial control: S5 normalised by pose speed
        wm5 = m.window_mean(s['S5_wheel'], n1)
        wms = m.window_mean(controls['pose_speed'], n1)
        ok = v & np.isfinite(rpe) & np.isfinite(wm5) & (wms > .1)
        res['S5_wheel_over_speed_moving_only'] = m.auc(wm5[ok] / wms[ok], lab[ok])
        res['moving_only_samples'] = int(ok.sum())
        al = m.alarms(s, th)
        combo = al['S1_gyro'] | al['S3_gravity_tilt'] | al['S4_dv']
        minutes = v.sum() * m.DT / 60
        onsets = np.flatnonzero(combo & v & ~np.r_[False, (combo & v)[:-1]])
        out['runs'][run] = dict(auc_local_rpe_gt_25mm=res, imu_without_s2_far_per_min=float(len(onsets) / minutes),
                                minutes=float(minutes))
    args.output.write_text(json.dumps(out, indent=1) + '\n')
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
