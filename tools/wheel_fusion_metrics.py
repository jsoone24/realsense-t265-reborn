"""Independent-GT ATE/RPE for newly generated firmware trajectories.

SE(3) alignment has no scale fit; RPE uses the sensor orientation and1s intervals.
This module does not construct wheel velocity from any pose/ground-truth field.
"""
import math
import numpy as np
from t265_reborn.geometry import quaternion_matrix
from t265_reborn.wheel import rotation_vector


def quaternion(rotation):
    vector = rotation_vector(rotation)
    angle = np.linalg.norm(vector)
    return np.r_[vector * (math.sin(angle / 2) / angle) if angle > 1e-12 else vector / 2,
                 math.cos(angle / 2)]


def interpolate(times, matrices, query, max_gap=.025):
    times = np.asarray(times, dtype=float)
    matrices = np.asarray(matrices, dtype=float)
    query = np.asarray(query, dtype=float)
    if len(times) < 2 or not np.all(np.diff(times) > 0):
        raise ValueError('Trajectory timestamps must be strictly increasing')
    upper = np.searchsorted(times, query, side='right')
    upper = np.clip(upper, 1, len(times) - 1)
    lower = upper - 1
    gap = times[upper] - times[lower]
    valid = (query >= times[0]) & (query <= times[-1]) & (gap <= max_gap)
    result = []
    for i, lo, hi in zip(range(len(query)), lower, upper):
        weight = float(np.clip((query[i] - times[lo]) / gap[i], 0, 1))
        a, b = quaternion(matrices[lo, :3, :3]), quaternion(matrices[hi, :3, :3])
        dot = float(a @ b)
        if dot < 0:
            b, dot = -b, -dot
        if dot > .9995:
            q = (1 - weight) * a + weight * b
        else:
            angle = math.acos(float(np.clip(dot, -1, 1)))
            q = (math.sin((1 - weight) * angle) * a + math.sin(weight * angle) * b) / math.sin(angle)
        q /= np.linalg.norm(q)
        t = np.eye(4)
        t[:3, :3] = quaternion_matrix(q)
        t[:3, 3] = (1 - weight) * matrices[lo, :3, 3] + weight * matrices[hi, :3, 3]
        result.append(t)
    return np.asarray(result), valid


def metrics(times, estimated, gt_times, gt, delta_s=1., max_gap=.025):
    times, estimated = np.asarray(times), np.asarray(estimated)
    truth, valid = interpolate(gt_times, gt, times, max_gap)
    times, estimated, truth = times[valid], estimated[valid], truth[valid]
    if len(times) < 20 or times[-1] - times[0] < delta_s:
        raise ValueError('Insufficient independently associated poses')
    ep, gp = estimated[:, :3, 3], truth[:, :3, 3]
    covariance = (ep - ep.mean(0)).T @ (gp - gp.mean(0))
    u, singular, vh = np.linalg.svd(covariance)
    correction = np.diag([1, 1, np.linalg.det(vh.T @ u.T)])
    rotation = vh.T @ correction @ u.T
    translation = gp.mean(0) - rotation @ ep.mean(0)
    errors = np.linalg.norm(ep @ rotation.T + translation - gp, axis=1)
    first_rotation = truth[0, :3, :3] @ estimated[0, :3, :3].T
    first_translation = gp[0] - first_rotation @ ep[0]
    first_errors = np.linalg.norm(ep @ first_rotation.T + first_translation - gp, axis=1)
    end_est, valid_est = interpolate(times, estimated, times + delta_s, max_gap)
    end_gt, valid_gt = interpolate(gt_times, gt, times + delta_s, max_gap)
    rpe_t, rpe_r = [], []
    for start_est, start_gt, finish_est, finish_gt, use in zip(estimated, truth, end_est, end_gt, valid_est & valid_gt):
        if not use:
            continue
        relative_est = np.linalg.inv(start_est) @ finish_est
        relative_gt = np.linalg.inv(start_gt) @ finish_gt
        error = np.linalg.inv(relative_gt) @ relative_est
        rpe_t.append(np.linalg.norm(error[:3, 3]))
        rpe_r.append(np.linalg.norm(rotation_vector(error[:3, :3])) * 180 / math.pi)
    if not rpe_t:
        raise ValueError('No valid RPE intervals')
    return {'associated_poses': len(times), 'span_s': float(times[-1] - times[0]),
            'ate_rmse_m': float(np.sqrt(np.mean(errors**2))),
            'ate_max_m': float(errors.max()), 'alignment': 'SE3 translation/rotation; no scale fit',
            'first_pose_alignment_ate_rmse_m': float(np.sqrt(np.mean(first_errors**2))),
            'alignment_singular_values': singular.tolist(),
            'rpe_delta_s': delta_s, 'rpe_pairs': len(rpe_t),
            'rpe_translation_rmse_m': float(np.sqrt(np.mean(np.asarray(rpe_t)**2))),
            'rpe_rotation_rmse_deg': float(np.sqrt(np.mean(np.asarray(rpe_r)**2))),
            'maximum_association_gap_s': max_gap}
