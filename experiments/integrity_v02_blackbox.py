#!/usr/bin/env python3
"""v0.2 black-box VIO integrity evaluation on cached public data.

Signals: physical-T265 firmware pose/confidence from raw-only arms, the source
gyro/accel samples fed to that firmware, OpenLORIS encoder velocity (independent
channel) and left fisheye images. OptiTrack mocap is the only ground truth and is
used only for labels. Faults are synthetic injections into the firmware pose
stream or images (labelled synthetic); no firmware is re-run. Protocol, split
and thresholds: experiments/integrity_v02_protocol.json (fixed before test use).
"""
import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'src'))
from wheel_qualification_v02 import load_run, sha256  # noqa: E402

SEED = 20261004
DT = .02
CAL = 'office1-5-45s'
TEST = ('office1-7-35s', 'office1-6-35s')


# ---------- vectorised SO(3) helpers ----------
def quat_to_mat(q):
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    x, y, z, w = q.T
    m = np.empty((len(q), 3, 3))
    m[:, 0] = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], 1)
    m[:, 1] = np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], 1)
    m[:, 2] = np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], 1)
    return m


def mat_to_quat(m):
    out = np.empty((len(m), 4))
    for i, r in enumerate(m):
        t = np.trace(r)
        if t > 0:
            s = math.sqrt(t + 1) * 2
            out[i] = [(r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s, s / 4]
        else:
            k = int(np.argmax(np.diag(r)))
            j, l = (k + 1) % 3, (k + 2) % 3
            s = math.sqrt(1 + r[k, k] - r[j, j] - r[l, l]) * 2
            q = np.empty(4)
            q[k] = s / 4
            q[j] = (r[j, k] + r[k, j]) / s
            q[l] = (r[l, k] + r[k, l]) / s
            q[3] = (r[l, j] - r[j, l]) / s
            out[i] = q
    return out


def rotvec(m):
    c = np.clip((np.trace(m, axis1=1, axis2=2) - 1) / 2, -1, 1)
    ang = np.arccos(c)
    v = np.stack([m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]], 1)
    s = np.sin(ang)
    scale = np.where(s > 1e-9, ang / (2 * np.maximum(s, 1e-12)), .5)
    return v * scale[:, None]


def axis_angle(axis, ang):
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(ang) * k + (1 - math.cos(ang)) * k @ k


def resample_pose(t, p, q, conf, grid, max_gap=.05):
    up = np.clip(np.searchsorted(t, grid, side='right'), 1, len(t) - 1)
    lo = up - 1
    gap = t[up] - t[lo]
    w = np.clip((grid - t[lo]) / np.maximum(gap, 1e-9), 0, 1)
    pos = (1 - w)[:, None] * p[lo] + w[:, None] * p[up]
    qa, qb = q[lo], q[up].copy()
    flip = np.sum(qa * qb, 1) < 0
    qb[flip] *= -1
    qq = (1 - w)[:, None] * qa + w[:, None] * qb
    valid = (grid >= t[0]) & (grid <= t[-1]) & (gap <= max_gap)
    c = np.minimum(conf[lo], conf[up])
    return pos, quat_to_mat(qq), c, valid


def interp_cols(t, x, grid):
    return np.stack([np.interp(grid, t, x[:, k]) for k in range(x.shape[1])], 1)


def ma(x, n):
    if n <= 1:
        return x
    k = np.ones(n) / n
    if x.ndim == 1:
        return np.convolve(x, k, mode='same')
    return np.stack([np.convolve(x[:, j], k, mode='same') for j in range(x.shape[1])], 1)


# ---------- data ----------
def load(run):
    rd = load_run(run, need_arms=('raw-1',))
    arm = rd['arms']['raw-1']
    t = np.asarray([(r['timestamp_ms'] - arm['sensor_origin_ms']) * 1e-3 for r in arm['poses']])
    p = np.asarray([r['position'] for r in arm['poses']], float)
    q = np.asarray([r['quaternion_xyzw'] for r in arm['poses']], float)
    c = np.asarray([r['confidence'] for r in arm['poses']], int)
    if not np.all(np.diff(t) > 0):
        raise ValueError('Non-increasing firmware pose time in raw-1 of ' + run)
    ev = rd['events']
    gyro = [(e['timestamp_ns'], e['xyz']) for e in ev if e['topic'] == '/t265/gyro/sample']
    acc = [(e['timestamp_ns'], e['xyz']) for e in ev if e['topic'] == '/t265/accel/sample']
    gt_ = np.asarray([(s - rd['origin_ns']) * 1e-9 for s, _ in gyro]); gx = np.asarray([v for _, v in gyro])
    at_ = np.asarray([(s - rd['origin_ns']) * 1e-9 for s, _ in acc]); ax = np.asarray([v for _, v in acc])
    wt = np.asarray([(r['header']['stamp_ns'] - rd['origin_ns']) * 1e-9 for r in rd['wheel']])
    wv = np.asarray([r['linear_velocity'] for r in rd['wheel']], float)
    return dict(rd=rd, t=t, p=p, q=q, c=c, gyro_t=gt_, gyro=gx, acc_t=at_, acc=ax, wheel_t=wt, wheel_v=wv,
                raw_end=rd['raw_end'], T_base_pose=rd['T_base_pose'])


def grid_for(d):
    return np.arange(max(.75, d['t'][0]) + .5, min(d['raw_end'], d['t'][-1]) - .5, DT)


# ---------- features ----------
def kinematics(d, grid, t, p, q, c):
    h = DT
    pos, R, conf, ok = resample_pose(t, p, q, c, grid)
    pb, Rb, _, okb = resample_pose(t, p, q, c, grid - h)
    pa, Ra, _, oka = resample_pose(t, p, q, c, grid + h)
    ok &= okb & oka
    v = ma((pa - pb) / (2 * h), 10)
    a = ma(np.gradient(v, DT, axis=0), 10)
    w = ma(rotvec(np.einsum('nji,njk->nik', Rb, Ra)) / (2 * h), 10)
    gyro = ma(interp_cols(d['gyro_t'], d['gyro'], grid), 10)
    acc = ma(interp_cols(d['acc_t'], d['acc'], grid), 10)
    return dict(pos=pos, R=R, conf=conf, ok=ok, v=v, a=a, w=w, gyro=gyro, acc=acc)


def pose_steps(t, p, q, grid):
    dt = np.diff(t)
    sp = np.linalg.norm(np.diff(p, axis=0), axis=1) / dt
    R = quat_to_mat(q)
    ang = np.linalg.norm(rotvec(np.einsum('nji,njk->nik', R[:-1], R[1:])), axis=1) / dt
    stat = np.maximum(sp / 1.0, ang / 1.0)  # normalised by 1 m/s and 1 rad/s
    idx = np.clip(np.searchsorted(grid - DT / 2, t[1:]) - 1, 0, len(grid) - 1)
    out = np.zeros(len(grid))
    np.maximum.at(out, idx, stat)
    return out


def calibrate(k):
    ok = k['ok']
    wp, wg = k['w'][ok], k['gyro'][ok]
    A, B = wg - wg.mean(0), wp - wp.mean(0)
    u, _, vt = np.linalg.svd(A.T @ B)
    D = np.diag([1, 1, np.linalg.det(vt.T @ u.T)])
    R_ip = vt.T @ D @ u.T
    b_g = (wp - wg @ R_ip.T).mean(0)
    # Planar motion makes the vertical accel bias and gravity inseparable by least
    # squares, so |g| is fixed to standard gravity (physical constant, not tuned).
    # Direction: mean world-frame specific force over the calibration split.
    Rw = k['R'][ok]
    f_world = np.einsum('nij,nj->ni', Rw, k['acc'][ok] @ R_ip.T)
    direction = f_world.mean(0) / np.linalg.norm(f_world.mean(0))
    g_w = -9.80665 * direction
    b_a = (np.einsum('nji,nj->ni', Rw, k['a'][ok] - g_w) - k['acc'][ok] @ R_ip.T).mean(0)
    sol = np.r_[g_w, b_a]
    return dict(R_imu_to_pose=R_ip.tolist(), gyro_bias=b_g.tolist(), g_world=sol[:3].tolist(), accel_bias=sol[3:].tolist(),
                g_norm=float(np.linalg.norm(sol[:3])))


def statistics(d, k, cal, grid, steps):
    R_ip, b_g, g, b_a = (np.asarray(cal[x]) for x in ('R_imu_to_pose', 'gyro_bias', 'g_world', 'accel_bias'))
    s = {}
    s['S1_gyro'] = np.linalg.norm(k['w'] - (k['gyro'] @ R_ip.T + b_g), axis=1)
    f_imu = k['acc'] @ R_ip.T + b_a
    f_pose = np.einsum('nji,nj->ni', k['R'], k['a'] - g)
    s['S2_accel'] = np.linalg.norm(f_pose - f_imu, axis=1)
    lp = ma(f_imu, 50)
    gb = np.einsum('nji,j->ni', k['R'], -g)
    cosang = np.sum(lp * gb, 1) / (np.linalg.norm(lp, axis=1) * np.linalg.norm(gb, axis=1))
    s['S3_gravity_tilt'] = np.degrees(np.arccos(np.clip(cosang, -1, 1)))
    a_imu_w = np.einsum('nij,nj->ni', k['R'], f_imu) + g
    n = int(round(1 / DT))
    cum = np.vstack([np.zeros(3), np.cumsum(a_imu_w * DT, 0)])
    integ = np.full_like(k['v'], np.nan)
    integ[n:] = cum[n + 1:] - cum[1:-n]
    dv = np.full_like(k['v'], np.nan)
    dv[n:] = k['v'][n:] - k['v'][:-n]
    s['S4_dv'] = np.linalg.norm(dv - integ, axis=1)
    # wheel: base origin velocity in base frame from firmware pose
    Tbp_inv = np.linalg.inv(d['T_base_pose'])
    Rb = k['R'] @ Tbp_inv[:3, :3]
    pb = k['pos'] + np.einsum('nij,j->ni', k['R'], Tbp_inv[:3, 3])
    vb_w = np.gradient(pb, DT, axis=0)
    vb = np.einsum('nji,nj->ni', Rb, vb_w)
    enc = interp_cols(d['wheel_t'], d['wheel_v'], grid)
    s['S5_wheel'] = np.linalg.norm(ma(vb[:, :2] - enc[:, :2], 50), axis=1)
    s['S6_pose_step'] = steps
    s['S7_confidence'] = (k['conf'] < 2).astype(float)
    valid = k['ok'].copy()
    valid[:n] = False
    edge = 25
    valid[:edge] = False
    valid[-edge:] = False
    return s, valid


def features(d, grid, t, p, q, c, cal):
    k = kinematics(d, grid, t, p, q, c)
    steps = pose_steps(t, p, q, grid)
    return statistics(d, k, cal, grid, steps)


# ---------- injection ----------
def smoothstep(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def smooth_integral(x):
    """Integral of smoothstep from 0 to x (x in seconds of 1s ramp), continues linearly."""
    x = np.maximum(x, 0)
    inside = np.minimum(x, 1)
    integ = inside ** 3 - inside ** 4 / 2
    return integ + np.maximum(x - 1, 0)


def inject(t, p, q, c, kind, mag, t0, rng_dir, up):
    p, R, c = p.copy(), quat_to_mat(q), c.copy()
    after = t >= t0
    i0 = int(np.searchsorted(t, t0))
    p0 = p[min(i0, len(p) - 1)].copy()
    u = rng_dir / np.linalg.norm(rng_dir)
    if kind == 'jump_translation':
        p[after] += mag * u
    elif kind in ('jump_rotation', 'relocalization'):
        if kind == 'jump_rotation':
            C = axis_angle(u, math.radians(mag))
            p[after] = (p[after] - p0) @ C.T + p0
            R[after] = np.einsum('ij,njk->nik', C, R[after])
        else:
            C = axis_angle(up, math.radians(3))
            p[after] = (p[after] - p0) @ C.T + p0 + .10 * u
            R[after] = np.einsum('ij,njk->nik', C, R[after])
    elif kind == 'drift_velocity':
        horiz = u - np.dot(u, up) * up
        horiz /= np.linalg.norm(horiz)
        p += (mag * smooth_integral(t - t0))[:, None] * horiz
    elif kind == 'drift_yaw':
        ang = np.radians(mag) * smooth_integral(t - t0)
        for i in np.flatnonzero(after):
            C = axis_angle(up, ang[i])
            p[i] = C @ (p[i] - p0) + p0
            R[i] = C @ R[i]
    elif kind == 'drift_scale':
        sig = smoothstep(t - t0)
        p += (mag * sig)[:, None] * (p - p0)
    elif kind == 'reset':
        T0inv_R = R[i0].T
        p[after] = (p[after] - p0) @ T0inv_R.T
        R[after] = np.einsum('ij,njk->nik', T0inv_R, R[after])
        c[(t >= t0) & (t < t0 + .5)] = 0
    else:
        raise ValueError(kind)
    return p, mat_to_quat(R), c


INJECTIONS = [('jump_translation', [.02, .05, .10]), ('jump_rotation', [1, 3, 10]),
              ('drift_velocity', [.01, .03, .10]), ('drift_yaw', [.5, 2, 5]),
              ('drift_scale', [.03, .10, .30]), ('relocalization', [1]), ('reset', [1])]
UPPER = ['S1_gyro', 'S2_accel', 'S3_gravity_tilt', 'S4_dv', 'S5_wheel', 'S6_pose_step']


def thresholds_from(stats, valid):
    th = {name: float(np.percentile(stats[name][valid & np.isfinite(stats[name])], 99.5) * 1.5) for name in UPPER}
    th['S7_confidence'] = .5
    return th


def alarms(stats, th):
    return {n: np.nan_to_num(stats[n], nan=-np.inf) > th[n] for n in th}


def far(al, valid):
    minutes = valid.sum() * DT / 60
    out = {}
    for n, a in al.items():
        onsets = np.flatnonzero(a & valid & ~np.r_[False, (a & valid)[:-1]])
        out[n] = dict(alarm_samples=int((a & valid).sum()), alarm_episodes=int(len(onsets)),
                      episodes_per_min=float(len(onsets) / minutes))
    any_a = np.any([al[n] for n in al], 0)
    onsets = np.flatnonzero(any_a & valid & ~np.r_[False, (any_a & valid)[:-1]])
    out['ANY_NON_IMAGE'] = dict(alarm_samples=int((any_a & valid).sum()), alarm_episodes=int(len(onsets)),
                                episodes_per_min=float(len(onsets) / minutes))
    imu = np.any([al[n] for n in ('S1_gyro', 'S2_accel', 'S3_gravity_tilt', 'S4_dv')], 0)
    onsets = np.flatnonzero(imu & valid & ~np.r_[False, (imu & valid)[:-1]])
    out['ANY_IMU'] = dict(alarm_samples=int((imu & valid).sum()), alarm_episodes=int(len(onsets)),
                          episodes_per_min=float(len(onsets) / minutes))
    return out, minutes


def auc(score, label):
    ok = np.isfinite(score)
    s, l = score[ok], label[ok]
    pos, neg = s[l], s[~l]
    if len(pos) == 0 or len(neg) == 0:
        return None
    r = np.argsort(np.argsort(np.r_[pos, neg])) + 1
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def gt_labels(d, grid):
    from wheel_fusion_metrics import interpolate
    rd = d['rd']
    T = np.zeros((len(grid), 4, 4)); T[:, 3, 3] = 1
    pos, R, _, ok = resample_pose(d['t'], d['p'], d['q'], d['c'], grid)
    T[:, :3, :3], T[:, :3, 3] = R, pos
    end = np.zeros_like(T); end[:, 3, 3] = 1
    pe, Re, _, oke = resample_pose(d['t'], d['p'], d['q'], d['c'], grid + 1)
    end[:, :3, :3], end[:, :3, 3] = Re, pe
    g0, ok0 = interpolate(rd['gt_t'], rd['gt_pose'], grid)
    g1, ok1 = interpolate(rd['gt_t'], rd['gt_pose'], grid + 1)
    valid = ok & oke & ok0 & ok1
    rpe = np.full(len(grid), np.nan)
    for i in np.flatnonzero(valid):
        err = np.linalg.inv(np.linalg.inv(g0[i]) @ g1[i]) @ (np.linalg.inv(T[i]) @ end[i])
        rpe[i] = np.linalg.norm(err[:3, 3])
    first = np.flatnonzero(ok & ok0)[0]
    C = g0[first] @ np.linalg.inv(T[first])
    glob = np.full(len(grid), np.nan)
    m = ok & ok0
    glob[m] = np.linalg.norm(np.einsum('ij,nj->ni', C[:3, :3], pos[m]) + C[:3, 3] - g0[m][:, :3, 3], axis=1)
    return rpe, glob


def window_mean(x, n):
    out = np.full(len(x), np.nan)
    c = np.r_[0, np.cumsum(np.nan_to_num(x))]
    out[:len(x) - n] = (c[n:-1] - c[:-n - 1]) / n
    return out


# ---------- images ----------
def image_part(cv2, cal_run, test_runs):
    yy, xx = np.mgrid[0:800, 0:848]
    mask = ((xx - 424) ** 2 + (yy - 400) ** 2) <= 300 ** 2
    mask_u8 = mask.astype(np.uint8) * 255

    def q(img):
        lap = cv2.Laplacian(img, cv2.CV_64F)
        cr = cv2.goodFeaturesToTrack(img, maxCorners=2000, qualityLevel=.01, minDistance=8, mask=mask_u8)
        return float(lap[mask].var()), 0 if cr is None else int(len(cr))

    def frames(run, step):
        src = (ROOT / 'private/public-datasets/openloris') / {
            'office1-5-45s': 'office1-5-first45s', 'office1-7-35s': 'office1-7-first35s', 'office1-6-35s': 'office1-6-first35s'}[run]
        ev = json.loads((src / 'events.json').read_text())
        rows = [e for e in ev if e['topic'] == '/t265/fisheye1/image_raw'][::step]
        for e in rows:
            yield np.fromfile(src / e['path'], dtype=np.uint8).reshape(800, 848)

    cal = np.asarray([q(img) for img in frames(cal_run, 1)])
    th = dict(S8_image_lapvar=float(np.percentile(cal[:, 0], .5) / 1.5), S9_image_corners=float(np.percentile(cal[:, 1], .5) / 1.5))
    degr = [('clean', None), ('gauss_2', ('g', 2)), ('gauss_4', ('g', 4)), ('gauss_8', ('g', 8)),
            ('motion_9', ('m', 9)), ('motion_21', ('m', 21)), ('motion_41', ('m', 41)),
            ('lowtex_0.3', ('l', .3)), ('lowtex_0.1', ('l', .1))]

    def degrade(img, spec):
        if spec is None:
            return img
        kind, v = spec
        if kind == 'g':
            return cv2.GaussianBlur(img, (0, 0), v)
        if kind == 'm':
            k = np.zeros((v, v), np.float32); k[v // 2, :] = 1 / v
            return cv2.filter2D(img, -1, k)
        base = cv2.GaussianBlur(img.astype(np.float32), (0, 0), 15)
        return np.clip(base + v * (img.astype(np.float32) - base), 0, 255).astype(np.uint8)

    out = {'thresholds': th, 'calibration_frames': int(len(cal)),
           'calibration_percentiles': {'lapvar_p0.5_p50': [float(np.percentile(cal[:, 0], .5)), float(np.median(cal[:, 0]))],
                                       'corners_p0.5_p50': [float(np.percentile(cal[:, 1], .5)), float(np.median(cal[:, 1]))]},
           'runs': {}}
    for run in test_runs:
        res = {name: [] for name, _ in degr}
        for img in frames(run, 5):
            for name, spec in degr:
                res[name].append(q(degrade(img, spec)))
        summary = {}
        for name, vals in res.items():
            v = np.asarray(vals)
            summary[name] = dict(frames=int(len(v)), median_lapvar=float(np.median(v[:, 0])), median_corners=float(np.median(v[:, 1])),
                                 alarm_rate_lapvar=float(np.mean(v[:, 0] < th['S8_image_lapvar'])),
                                 alarm_rate_corners=float(np.mean(v[:, 1] < th['S9_image_corners'])),
                                 alarm_rate_either=float(np.mean((v[:, 0] < th['S8_image_lapvar']) | (v[:, 1] < th['S9_image_corners']))))
        out['runs'][run] = summary
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--skip-images', action='store_true')
    args = ap.parse_args()
    args.output.resolve().relative_to(ROOT / 'private')
    args.output.mkdir(parents=True, exist_ok=False)
    started = time.time()
    rng = np.random.default_rng(SEED)
    # 1) calibration split only
    dc = load(CAL)
    gc = grid_for(dc)
    kc = kinematics(dc, gc, dc['t'], dc['p'], dc['q'], dc['c'])
    cal = calibrate(kc)
    sc, vc = statistics(dc, kc, cal, gc, pose_steps(dc['t'], dc['p'], dc['q'], gc))
    th = thresholds_from(sc, vc)
    up = -np.asarray(cal['g_world']) / np.linalg.norm(cal['g_world'])
    cal_far, cal_min = far(alarms(sc, th), vc)
    frozen = dict(calibration=cal, thresholds=th, frozen_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    (args.output / 'frozen-thresholds.json').write_text(json.dumps(frozen, indent=1) + '\n')
    nominal_dist = {n: [float(np.nanpercentile(sc[n][vc], x)) for x in (50, 95, 99.5)] for n in UPPER}
    result = dict(status='RUNNING', calibration_run=CAL, calibration=cal, thresholds=th, calibration_far=cal_far,
                  calibration_minutes=cal_min, calibration_nominal_p50_p95_p995=nominal_dist, test={})
    # 2) test runs
    for run in TEST:
        d = load(run)
        g = grid_for(d)
        s, v = features(d, g, d['t'], d['p'], d['q'], d['c'], cal)
        al = alarms(s, th)
        f, minutes = far(al, v)
        rpe, glob = gt_labels(d, g)
        nominal = {n: [float(np.nanpercentile(s[n][v], x)) for x in (50, 95, 99.5)] for n in UPPER}
        # natural drift (exploratory threshold-free AUC + fixed-threshold rates)
        n1 = int(round(1 / DT))
        natural = {}
        lab_local = rpe > .025
        lab_global = glob > .10
        for name in ('S1_gyro', 'S2_accel', 'S3_gravity_tilt', 'S4_dv', 'S5_wheel'):
            wm = window_mean(s[name], n1)
            ok = v & np.isfinite(rpe) & np.isfinite(wm)
            okg = v & np.isfinite(glob)
            natural[name] = dict(
                local_label_positive=int(lab_local[ok].sum()), local_label_total=int(ok.sum()),
                auc_local_rpe_gt_25mm=auc(wm[ok], lab_local[ok]),
                tpr_local=float(al[name][ok & lab_local].mean()) if (ok & lab_local).any() else None,
                fpr_local=float(al[name][ok & ~lab_local].mean()) if (ok & ~lab_local).any() else None,
                global_label_positive=int(lab_global[okg].sum()), global_label_total=int(okg.sum()),
                auc_global_gt_100mm=auc(s[name][okg], lab_global[okg]),
                tpr_global=float(al[name][okg & lab_global].mean()) if (okg & lab_global).any() else None,
                fpr_global=float(al[name][okg & ~lab_global].mean()) if (okg & ~lab_global).any() else None)
        # injections
        onsets = np.arange(5.0, g[-1] - 6.0 + 1e-9, 2.5)
        inj = {}
        for kind, mags in INJECTIONS:
            for mag in mags:
                key = f'{kind}:{mag}'
                rows = []
                for t0 in onsets:
                    direction = rng.normal(size=3)
                    pi, qi, ci = inject(d['t'], d['p'], d['q'], d['c'], kind, mag, t0, direction, up)
                    si, vi = features(d, g, d['t'], pi, qi, ci, cal)
                    ai = alarms(si, th)
                    win = (g >= t0) & (g <= t0 + 5) & vi
                    row = {'t0': float(t0)}
                    for name in list(th) + ['ANY_IMU', 'ANY_NON_IMAGE']:
                        if name == 'ANY_IMU':
                            a = np.any([ai[x] for x in ('S1_gyro', 'S2_accel', 'S3_gravity_tilt', 'S4_dv')], 0)
                            a0 = np.any([al[x] for x in ('S1_gyro', 'S2_accel', 'S3_gravity_tilt', 'S4_dv')], 0)
                        elif name == 'ANY_NON_IMAGE':
                            a = np.any([ai[x] for x in th], 0); a0 = np.any([al[x] for x in th], 0)
                        else:
                            a, a0 = ai[name], al[name]
                        hit = np.flatnonzero(a & win)
                        row[name] = dict(detected=bool(len(hit)), delay_s=float(g[hit[0]] - t0) if len(hit) else None,
                                         nominal_alarm_in_window=bool((a0 & win).any()))
                    rows.append(row)
                summ = {}
                for name in list(th) + ['ANY_IMU', 'ANY_NON_IMAGE']:
                    det = [r[name]['detected'] for r in rows]
                    nom = [r[name]['nominal_alarm_in_window'] for r in rows]
                    delays = [r[name]['delay_s'] for r in rows if r[name]['delay_s'] is not None]
                    summ[name] = dict(detection_rate=float(np.mean(det)), nominal_window_alarm_rate=float(np.mean(nom)),
                                      median_delay_s=float(np.median(delays)) if delays else None)
                inj[key] = dict(onsets=len(rows), summary=summ, rows=rows)
        result['test'][run] = dict(grid_samples=int(v.sum()), minutes=minutes, far=f, nominal_p50_p95_p995=nominal,
                                   natural_drift=natural, injections=inj,
                                   gt_label_summary=dict(local_rpe_gt_25mm_fraction=float(np.nanmean(rpe > .025)),
                                                         rpe_median_m=float(np.nanmedian(rpe)),
                                                         global_gt_100mm_fraction=float(np.nanmean(glob > .1)),
                                                         global_max_m=float(np.nanmax(glob))))
        print(run, 'done', round(time.time() - started, 1), flush=True)
    if not args.skip_images:
        import cv2
        cv2.setNumThreads(1)
        result['images'] = image_part(cv2, CAL, TEST)
    result['status'] = 'COMPLETED'
    result['elapsed_s'] = time.time() - started
    result['protocol_sha256'] = sha256(ROOT / 'experiments/integrity_v02_protocol.json')
    result['code_sha256'] = sha256(Path(__file__))
    (args.output / 'result.json').write_text(json.dumps(result, indent=1) + '\n')
    print(json.dumps(dict(th=th, cal=cal, far={r: result['test'][r]['far'] for r in TEST}), indent=1))


if __name__ == '__main__':
    main()
