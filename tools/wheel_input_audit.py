#!/usr/bin/env python3
"""Audit measured encoder velocity against independent mocap, without USB.

Ground truth is used only for an offline residual. It never replaces encoder
measurements or becomes input to send_wheel_odometry(). Residuals combine wheel,
mocap, differentiation, calibration and clock errors, not pure wheel covariance.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from t265_reborn.wheel import encoder_samples
from openloris_sdk_bag import transform
from wheel_fusion_metrics import interpolate


def velocity_audit(wheel, truth, origin_ns, half_window_s=.025):
    if not np.isfinite(half_window_s) or not .01 <= half_window_s <= .1:
        raise ValueError('Finite differentiation half-window in [.01,.1] seconds required')
    if not all(row['header']['frame'] == 'gt_map' and row['child'] == 'base_link' for row in truth):
        raise ValueError('Independent gt_map -> base_link mocap required')
    times = np.asarray([(row['header']['stamp_ns'] - origin_ns) * 1e-9 for row in truth])
    matrices = np.asarray([transform(row) for row in truth])
    query = np.asarray([sample.timestamp_s for sample in wheel])
    centre, valid = interpolate(times, matrices, query)
    before, valid_before = interpolate(times, matrices, query - half_window_s)
    after, valid_after = interpolate(times, matrices, query + half_window_s)
    valid &= valid_before & valid_after
    if np.count_nonzero(valid) < 20:
        raise ValueError('Insufficient wheel/mocap timestamp overlap')
    world_velocity = (after[:, :3, 3] - before[:, :3, 3]) / (2 * half_window_s)
    # Each GT rotation maps body(base_link) into gt_map. Compare in body frame.
    body_velocity = np.einsum('nji,nj->ni', centre[:, :3, :3], world_velocity)[valid]
    measured = np.asarray([sample.velocity for sample in wheel])[valid]
    residual = measured - body_velocity
    correlation = (float(np.corrcoef(measured[:, 0], body_velocity[:, 0])[0, 1])
                   if min(np.std(measured[:, 0]), np.std(body_velocity[:, 0])) > 1e-8 else None)
    return {'associated_samples': int(np.count_nonzero(valid)), 'input_samples': len(wheel),
            'differentiation_half_window_s': half_window_s,
            'clock_association': 'Original ROS header timestamps; GT interpolation gap<=25ms',
            'velocity_frame': 'base_link; independent GT rotations map body into gt_map',
            'residual_mean_xyz_mps': residual.mean(axis=0).tolist(),
            'residual_rmse_xyz_mps': np.sqrt(np.mean(residual**2, axis=0)).tolist(),
            'residual_vector_rmse_mps': float(np.sqrt(np.mean(np.sum(residual**2, axis=1)))),
            'residual_vector_max_mps': float(np.linalg.norm(residual, axis=1).max()),
            'forward_pearson_correlation': correlation,
            'wheel_max_abs_forward_mps': float(np.abs(measured[:, 0]).max()),
            'gt_max_abs_forward_mps': float(np.abs(body_velocity[:, 0]).max()),
            'gt_lateral_vertical_rmse_mps': np.sqrt(np.mean(body_velocity[:, 1:]**2, axis=0)).tolist(),
            'pure_wheel_covariance': 'NOT_ESTIMATED: residual also contains mocap/differentiation/calibration/clock errors',
            'groundtruth_sent_to_firmware': False,
            'residuals': [{'timestamp_s': float(t), 'wheel_xyz_mps': w.tolist(),
                           'gt_body_xyz_mps': g.tolist(), 'residual_xyz_mps': r.tolist()}
                          for t, w, g, r in zip(query[valid], measured, body_velocity, residual)]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--half-window-s', type=float, default=.025)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    args.input.resolve().relative_to(root / 'private/public-datasets')
    args.output.resolve().relative_to(root / 'private')
    if args.output.exists():raise ValueError('New private evidence file required')
    extraction = json.loads((args.input / 'result.json').read_text())
    files = ('wheel', 'groundtruth', 'events')
    for name in files:
        if hashlib.sha256((args.input / (name + '.json')).read_bytes()).hexdigest() != extraction['artifacts'][name]:
            raise ValueError('Extracted source integrity mismatch: ' + name)
    events = json.loads((args.input / 'events.json').read_text())
    origin = min(row['timestamp_ns'] for row in events)
    wheel = encoder_samples(json.loads((args.input / 'wheel.json').read_text()), origin)
    result = velocity_audit(wheel, json.loads((args.input / 'groundtruth.json').read_text()), origin, args.half_window_s)
    result.update(status='PASS_OFFLINE_AUDIT', source_artifact_sha256={name: extraction['artifacts'][name] for name in files})
    args.output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'residuals'}))


if __name__ == '__main__':main()
