#!/usr/bin/env python3
"""v0.2 wheel qualification: segment-level analysis of already captured firmware arms.

Analysis only. Reads the frozen Office1-5/1-7 four-arm outputs (newly generated
physical T265 poses), OpenLORIS OptiTrack ground truth, encoder samples and
left fisheye images. Ground truth is used only for scoring/conditions, never as
input to anything. No firmware call, no new trial, no frozen gate change. The
segment gate defined in experiments/wheel_qualification_v02_protocol.json is
EXPLORATORY.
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
from t265_reborn.geometry import quaternion_matrix  # noqa: E402
from t265_reborn.wheel import rotation_vector  # noqa: E402
from wheel_fusion_metrics import interpolate  # noqa: E402

SHARED = (ROOT / 'private')
RUNS = {
    'office1-5-45s': 'office1-5-first45s',
    'office1-7-35s': 'office1-7-first35s',
    'office1-6-35s': 'office1-6-first35s',
}
ARMS = ('raw-1', 'wheel-1', 'raw-2', 'wheel-2')
SEED = 20261004


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def matrix(q, t):
    m = np.eye(4)
    m[:3, :3] = quaternion_matrix(q)
    m[:3, 3] = t
    return m


def load_run(run, need_arms=ARMS):
    source = SHARED / 'public-datasets/openloris' / RUNS[run]
    raw_input = json.loads((source / 'raw-input.json').read_text())
    origin_ns = raw_input['raw_origin_ns']
    events = json.loads((source / 'events.json').read_text())
    raw_end = max((e['timestamp_ns'] - origin_ns) * 1e-9 for e in events)
    truth = json.loads((source / 'groundtruth.json').read_text())
    wheel = json.loads((source / 'wheel.json').read_text())
    native = SHARED / 'nano-wheel' / (run + '-evaluation-1') / 'native'
    manifest = json.loads((SHARED / 'nano-wheel' / (run + '-manifest.json')).read_text())
    first_art = Path(manifest['trials'][0]['artifacts'])
    T_base_pose = np.asarray(json.loads((first_art / 'result.json').read_text())['T_base_pose'])
    gt_t = np.asarray([(r['header']['stamp_ns'] - origin_ns) * 1e-9 for r in truth])
    gt_base = np.asarray([matrix(r['quaternion_xyzw'], r['translation']) for r in truth])
    arms = {}
    hashes = {}
    for label in need_arms:
        path = native / (label + '.json')
        if not path.exists():
            continue
        hashes[label] = sha256(path)
        data = json.loads(path.read_text())
        arms[label] = data
    hashes['groundtruth'] = sha256(source / 'groundtruth.json')
    hashes['wheel'] = sha256(source / 'wheel.json')
    hashes['events'] = sha256(source / 'events.json')
    return dict(run=run, source=source, origin_ns=origin_ns, events=events, raw_end=raw_end,
                gt_t=gt_t, gt_base=gt_base, gt_pose=gt_base @ T_base_pose, T_base_pose=T_base_pose,
                wheel=wheel, arms=arms, hashes=hashes)


def arm_trajectory(data, raw_end, min_conf=2, warmup=.75):
    times, values, conf = [], [], []
    for row in data['poses']:
        rel = (row['timestamp_ms'] - data['sensor_origin_ms']) * .001
        if row['confidence'] < min_conf or not warmup <= rel <= raw_end:
            continue
        times.append(rel)
        values.append(matrix(row['quaternion_xyzw'], row['position']))
        conf.append(row['confidence'])
    return np.asarray(times), np.asarray(values), np.asarray(conf)


def common_grid(run_data, labels):
    traj = {lab: arm_trajectory(run_data['arms'][lab], run_data['raw_end']) for lab in labels}
    start = max(t[0][0] for t in traj.values())
    finish = min(t[0][-1] for t in traj.values())
    grid = np.arange(start, finish, .02)
    valid = np.ones(len(grid), bool)
    aligned = {}
    for lab, (t, v, _) in traj.items():
        aligned[lab], ok = interpolate(t, v, grid)
        valid &= ok
    gt, ok = interpolate(run_data['gt_t'], run_data['gt_pose'], grid)
    valid &= ok
    return grid[valid], {k: v[valid] for k, v in aligned.items()}, gt[valid], traj


def rpe_pairs(grid, est, gt_t, gt_pose, delta=1.):
    end_est, ok_e = interpolate(grid, est, grid + delta)
    end_gt, ok_g = interpolate(gt_t, gt_pose, grid + delta)
    start_gt, ok_s = interpolate(gt_t, gt_pose, grid)
    ok = ok_e & ok_g & ok_s
    trans = np.full(len(grid), np.nan)
    rot = np.full(len(grid), np.nan)
    disp_est = np.full(len(grid), np.nan)
    disp_gt = np.full(len(grid), np.nan)
    for i in np.flatnonzero(ok):
        rel_e = np.linalg.inv(est[i]) @ end_est[i]
        rel_g = np.linalg.inv(start_gt[i]) @ end_gt[i]
        err = np.linalg.inv(rel_g) @ rel_e
        trans[i] = np.linalg.norm(err[:3, 3])
        rot[i] = np.linalg.norm(rotation_vector(err[:3, :3])) * 180 / math.pi
        disp_est[i] = np.linalg.norm(rel_e[:3, 3])
        disp_gt[i] = np.linalg.norm(rel_g[:3, 3])
    return trans, rot, disp_est, disp_gt


def gt_motion(run_data, query, h=.025):
    c, ok = interpolate(run_data['gt_t'], run_data['gt_base'], query)
    b, ok_b = interpolate(run_data['gt_t'], run_data['gt_base'], query - h)
    a, ok_a = interpolate(run_data['gt_t'], run_data['gt_base'], query + h)
    ok &= ok_b & ok_a
    vw = (a[:, :3, 3] - b[:, :3, 3]) / (2 * h)
    vb = np.einsum('nji,nj->ni', c[:, :3, :3], vw)
    rate = np.asarray([np.linalg.norm(rotation_vector(b[i, :3, :3].T @ a[i, :3, :3])) / (2 * h) for i in range(len(query))])
    return vb, rate, ok


def moving_average(x, n):
    if n <= 1:
        return x
    k = np.ones(n) / n
    return np.convolve(x, k, mode='same')


def image_stats(run_data, cv2, step=1):
    rows = [e for e in run_data['events'] if e['topic'] == '/t265/fisheye1/image_raw']
    yy, xx = np.mgrid[0:800, 0:848]
    mask = ((xx - 424) ** 2 + (yy - 400) ** 2) <= 300 ** 2
    mask_u8 = mask.astype(np.uint8) * 255
    out = []
    for e in rows[::step]:
        img = np.fromfile(run_data['source'] / e['path'], dtype=np.uint8).reshape(800, 848)
        out.append(dict(t=(e['timestamp_ns'] - run_data['origin_ns']) * 1e-9, exposure=e.get('exposure'),
                        **quality(img, cv2, mask, mask_u8)))
    return out


def quality(img, cv2, mask, mask_u8):
    lap = cv2.Laplacian(img, cv2.CV_64F)
    corners = cv2.goodFeaturesToTrack(img, maxCorners=2000, qualityLevel=.01, minDistance=8, mask=mask_u8)
    vals = img[mask]
    return dict(lapvar=float(lap[mask].var()), corners=0 if corners is None else int(len(corners)),
                mean=float(vals.mean()), saturated=float(np.mean(vals >= 250)))


def spearman(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) < 4 or np.std(x) == 0 or np.std(y) == 0:
        return None
    rx, ry = np.argsort(np.argsort(x)), np.argsort(np.argsort(y))
    return float(np.corrcoef(rx, ry)[0, 1])


def ranks(x):
    x = np.asarray(x, float)
    r = np.full(len(x), np.nan)
    ok = np.isfinite(x)
    r[ok] = np.argsort(np.argsort(x[ok])) / max(1, ok.sum() - 1)
    return r


def pooled_corr(groups):
    xs, ys = [], []
    for x, y in groups:
        xs.append(ranks(x)); ys.append(ranks(y))
    x, y = np.concatenate(xs), np.concatenate(ys)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 6 or np.std(x[ok]) == 0 or np.std(y[ok]) == 0:
        return None
    return float(np.corrcoef(x[ok], y[ok])[0, 1])


def circular_p(groups, observed, rng, draws=2000):
    if observed is None:
        return None
    count = 0
    for _ in range(draws):
        shifted = [(x, np.roll(y, rng.integers(1, len(y)))) for x, y in groups]
        value = pooled_corr(shifted)
        if value is not None and abs(value) >= abs(observed) - 1e-12:
            count += 1
    return (count + 1) / (draws + 1)


def bootstrap_mean(values, rng, draws=2000):
    v = np.asarray([x for x in values if np.isfinite(x)])
    if len(v) < 2:
        return dict(n=int(len(v)), mean=float(v.mean()) if len(v) else None, ci95=None)
    means = [rng.choice(v, len(v)).mean() for _ in range(draws)]
    return dict(n=int(len(v)), mean=float(v.mean()), ci95=[float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))])


def analyse_run(run, cv2):
    rd = load_run(run)
    grid, aligned, gt, traj = common_grid(rd, ARMS)
    pairs = {lab: rpe_pairs(grid, aligned[lab], rd['gt_t'], rd['gt_pose']) for lab in ARMS}
    vb, rate, ok_m = gt_motion(rd, grid)
    speed = np.linalg.norm(vb[:, :2], axis=1)
    accel = np.abs(np.gradient(moving_average(speed, 10), grid))
    wt = np.asarray([(r['header']['stamp_ns'] - rd['origin_ns']) * 1e-9 for r in rd['wheel']])
    wv = np.asarray([r['linear_velocity'][0] for r in rd['wheel']])
    w_vb, _, w_ok = gt_motion(rd, wt)
    conf = {lab: traj[lab][2] for lab in ('raw-1', 'raw-2')}
    conf_t = {lab: traj[lab][0] for lab in ('raw-1', 'raw-2')}
    sends = {lab: rd['arms'][lab]['wheel_send'] for lab in ('wheel-1', 'wheel-2')}
    imgs = image_stats(rd, cv2)
    it = np.asarray([x['t'] for x in imgs])
    edges = np.arange(grid[0], grid[-1] + 1e-9, 2.0)
    segments = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = (grid >= lo) & (grid < hi)
        valid = sel & np.all([np.isfinite(pairs[l][0]) for l in ARMS], axis=0)
        if valid.sum() < 50:
            continue
        rms = {l: float(np.sqrt(np.mean(pairs[l][0][valid] ** 2))) for l in ARMS}
        rrot = {l: float(np.sqrt(np.mean(pairs[l][1][valid] ** 2))) for l in ARMS}
        d1, d2 = rms['wheel-1'] - rms['raw-1'], rms['wheel-2'] - rms['raw-2']
        D = (rms['wheel-1'] + rms['wheel-2'] - rms['raw-1'] - rms['raw-2']) / 2
        n_raw, n_wheel = rms['raw-2'] - rms['raw-1'], rms['wheel-2'] - rms['wheel-1']
        noise = max(abs(n_raw), abs(n_wheel), .0005)
        gate = 'HELP' if d1 < 0 and d2 < 0 and abs(D) > 3 * noise else ('HARM' if d1 > 0 and d2 > 0 and abs(D) > 3 * noise else 'NONE')
        msel = sel & ok_m
        wsel = (wt >= lo) & (wt < hi) & w_ok
        gtf = w_vb[wsel, 0]
        enc = wv[wsel]
        moving = np.abs(gtf) > .1
        scale = float(np.sum(enc[moving] * gtf[moving]) / np.sum(gtf[moving] ** 2)) if moving.sum() >= 5 else float('nan')
        lat = [s['lateness_ms'] for lab in sends for s in sends[lab] if lo <= s['timestamp_s'] < hi]
        comp = [s['usb_completion_lateness_ms'] for lab in sends for s in sends[lab] if lo <= s['timestamp_s'] < hi]
        isel = (it >= lo) & (it < hi)
        c3 = np.concatenate([conf[l][(conf_t[l] >= lo) & (conf_t[l] < hi)] for l in conf])
        de, dg = pairs['raw-1'][2][valid], pairs['raw-1'][3][valid]
        de2 = pairs['raw-2'][2][valid]
        mv = dg > .1
        raw_scale = float(np.median(np.abs(np.r_[de[mv], de2[mv]] / np.r_[dg[mv], dg[mv]] - 1))) if mv.sum() >= 10 else float('nan')
        raw_scale_signed = float(np.median(np.r_[de[mv], de2[mv]] / np.r_[dg[mv], dg[mv]] - 1)) if mv.sum() >= 10 else float('nan')
        wd1 = pairs['wheel-1'][2][valid]
        wheel_scale_signed = float(np.median(wd1[mv] / dg[mv] - 1)) if mv.sum() >= 10 else float('nan')
        segments.append(dict(
            start_s=float(lo), end_s=float(hi), pairs=int(valid.sum()), rpe_t_rms_m=rms, rpe_r_rms_deg=rrot,
            d_paired_m=[d1, d2], D_m=D, noise_raw_m=n_raw, noise_wheel_m=n_wheel, exploratory_gate=gate,
            gt_speed_mps=float(speed[msel].mean()), gt_yaw_rate_radps=float(rate[msel].mean()),
            gt_accel_mps2=float(np.percentile(accel[msel], 90)), stop_fraction=float(np.mean(speed[msel] < .05)),
            turning=bool(rate[msel].mean() > .25),
            encoder_residual_rms_mps=float(np.sqrt(np.mean((enc - gtf) ** 2))) if wsel.sum() else float('nan'),
            encoder_scale_ratio=scale,
            encoder_lateral_gt_mps=float(np.sqrt(np.mean(w_vb[wsel, 1] ** 2))) if wsel.sum() else float('nan'),
            wheel_send_jitter_ms=float(np.std(lat)) if lat else float('nan'),
            wheel_usb_completion_max_ms=float(np.max(comp)) if comp else float('nan'),
            image_laplacian_var=float(np.median([imgs[i]['lapvar'] for i in np.flatnonzero(isel)])),
            image_corners=float(np.median([imgs[i]['corners'] for i in np.flatnonzero(isel)])),
            image_mean_intensity=float(np.median([imgs[i]['mean'] for i in np.flatnonzero(isel)])),
            image_saturated_fraction=float(np.median([imgs[i]['saturated'] for i in np.flatnonzero(isel)])),
            exposure_us=float(np.median([imgs[i]['exposure'] for i in np.flatnonzero(isel)])),
            confidence3_fraction_raw=float(np.mean(c3 == 3)) if len(c3) else float('nan'),
            raw_scale_error=raw_scale, raw_scale_signed=raw_scale_signed, wheel1_scale_signed=wheel_scale_signed))
    # Whole-run descriptive timing and encoder audit
    lat_all = [s['lateness_ms'] for lab in sends for s in sends[lab]]
    comp_all = [s['usb_completion_lateness_ms'] for lab in sends for s in sends[lab]]
    send_dt = np.diff([s['timestamp_s'] for s in sends['wheel-1']])
    enc_dt = np.diff(wt[wt >= 0])
    allm = np.abs(w_vb[w_ok, 0]) > .1
    audit = dict(
        encoder_samples=int(len(wt)), encoder_dt_ms_median=float(np.median(enc_dt) * 1e3), encoder_dt_ms_p99=float(np.percentile(enc_dt, 99) * 1e3),
        send_schedule_dt_ms_median=float(np.median(send_dt) * 1e3),
        host_lateness_ms_p50_p95_max=[float(np.percentile(lat_all, 50)), float(np.percentile(lat_all, 95)), float(np.max(lat_all))],
        usb_completion_lateness_ms_p50_p95_max=[float(np.percentile(comp_all, 50)), float(np.percentile(comp_all, 95)), float(np.max(comp_all))],
        encoder_scale_ratio_run=float(np.sum(wv[w_ok][allm] * w_vb[w_ok, 0][allm]) / np.sum(w_vb[w_ok, 0][allm] ** 2)),
        encoder_forward_residual_rms_mps=float(np.sqrt(np.mean((wv[w_ok] - w_vb[w_ok, 0]) ** 2))),
        gt_lateral_rms_mps=float(np.sqrt(np.mean(w_vb[w_ok, 1] ** 2))),
        firmware_wheel_timestamp='Firmware stamps wheel packet on receipt; original encoder time unobservable inside firmware')
    # best-lag between encoder forward velocity and mocap forward velocity (clock offset proxy)
    lags = np.arange(-.15, .1501, .005)
    lag_rms = []
    for lag in lags:
        vbl, _, okl = gt_motion(rd, wt + lag)
        lag_rms.append(float(np.sqrt(np.mean((wv[okl] - vbl[okl, 0]) ** 2))))
    audit['encoder_vs_mocap_best_lag_s'] = float(lags[int(np.argmin(lag_rms))])
    audit['encoder_vs_mocap_rms_at_best_lag_mps'] = float(min(lag_rms))
    audit['lag_definition'] = 'positive lag: encoder sample matches mocap at later time (encoder leads)'
    whole = {lab: dict(rpe_t_rms_m=float(np.sqrt(np.nanmean(pairs[lab][0] ** 2))),
                       scale_signed_median=float(np.nanmedian(np.where(pairs[lab][3] > .1, pairs[lab][2] / pairs[lab][3] - 1, np.nan))))
             for lab in ARMS}
    return dict(run=run, hashes=rd['hashes'], grid_poses=int(len(grid)), segments=segments, audit=audit, whole_run_pairs=whole,
                image_frames=len(imgs))


def audit_only(run):
    rd = load_run(run)
    wt = np.asarray([(r['header']['stamp_ns'] - rd['origin_ns']) * 1e-9 for r in rd['wheel']])
    wv = np.asarray([r['linear_velocity'][0] for r in rd['wheel']])
    w_vb, _, w_ok = gt_motion(rd, wt)
    out = dict(run=run, status='DESCRIPTIVE_ONLY_INVALID_COMPARISON', hashes=rd['hashes'])
    for lab in ('wheel-1', 'wheel-2'):
        if lab in rd['arms']:
            ls = [s['lateness_ms'] for s in rd['arms'][lab]['wheel_send']]
            cs = [s['usb_completion_lateness_ms'] for s in rd['arms'][lab]['wheel_send']]
            out[lab + '_host_lateness_ms_p95_max'] = [float(np.percentile(ls, 95)), float(max(ls))]
            out[lab + '_usb_completion_ms_p95_max'] = [float(np.percentile(cs, 95)), float(max(cs))]
    allm = np.abs(w_vb[w_ok, 0]) > .1
    out['encoder_scale_ratio_run'] = float(np.sum(wv[w_ok][allm] * w_vb[w_ok, 0][allm]) / np.sum(w_vb[w_ok, 0][allm] ** 2))
    out['encoder_forward_residual_rms_mps'] = float(np.sqrt(np.mean((wv[w_ok] - w_vb[w_ok, 0]) ** 2)))
    return out


CONDITIONS = ['gt_speed_mps', 'gt_yaw_rate_radps', 'gt_accel_mps2', 'stop_fraction', 'encoder_residual_rms_mps',
              'encoder_scale_ratio', 'encoder_lateral_gt_mps', 'wheel_send_jitter_ms', 'wheel_usb_completion_max_ms',
              'image_laplacian_var', 'image_corners', 'image_mean_intensity', 'image_saturated_fraction', 'exposure_us',
              'confidence3_fraction_raw', 'raw_scale_error']


def statistics(results):
    rng = np.random.default_rng(SEED)
    out = {'correlations': {}, 'stratified': {}, 'repeat_variability': {}}
    alpha = .05 / len(CONDITIONS)
    for cond in CONDITIONS:
        groups, per_run = [], {}
        for r in results:
            x = np.asarray([s[cond] for s in r['segments']], float)
            y = np.asarray([s['D_m'] for s in r['segments']], float)
            groups.append((x, y))
            per_run[r['run']] = spearman(x, y)
        pooled = pooled_corr(groups)
        p = circular_p(groups, pooled, rng)
        signs = [np.sign(v) for v in per_run.values() if v is not None]
        same = len(signs) == len(results) and len(set(signs)) == 1
        label = ('SUPPORTED' if p is not None and p < alpha and same else
                 'SUGGESTIVE' if p is not None and p < .05 and same else 'NO_EVIDENCE')
        out['correlations'][cond] = dict(per_run_spearman=per_run, pooled_rank_corr=pooled, circular_shift_p=p,
                                         same_sign_both_runs=same, label=label,
                                         meaning='negative correlation: larger condition -> more wheel benefit (D more negative)')
    segs = [s for r in results for s in r['segments']]
    speeds = np.asarray([s['gt_speed_mps'] for s in segs])
    t1, t2 = np.percentile(speeds, [100 / 3, 200 / 3])
    c3 = np.median([s['confidence3_fraction_raw'] for s in segs])
    strata = {
        'turning': lambda s: s['turning'], 'straight': lambda s: not s['turning'],
        'stops_gt20pct': lambda s: s['stop_fraction'] > .2, 'moving': lambda s: s['stop_fraction'] <= .2,
        'speed_low': lambda s: s['gt_speed_mps'] < t1, 'speed_mid': lambda s: t1 <= s['gt_speed_mps'] < t2,
        'speed_high': lambda s: s['gt_speed_mps'] >= t2,
        'conf3_low': lambda s: s['confidence3_fraction_raw'] < c3, 'conf3_high': lambda s: s['confidence3_fraction_raw'] >= c3,
    }
    for name, f in strata.items():
        out['stratified'][name] = {'pooled': bootstrap_mean([s['D_m'] for s in segs if f(s)], rng)}
        for r in results:
            out['stratified'][name][r['run']] = bootstrap_mean([s['D_m'] for s in r['segments'] if f(s)], rng)
    out['strata_cutpoints'] = dict(speed_tertiles_mps=[float(t1), float(t2)], confidence3_median=float(c3))
    for r in results:
        D = np.asarray([s['D_m'] for s in r['segments']])
        noise = np.asarray([max(abs(s['noise_raw_m']), abs(s['noise_wheel_m'])) for s in r['segments']])
        gates = [s['exploratory_gate'] for s in r['segments']]
        out['repeat_variability'][r['run']] = dict(
            segments=len(D), mean_D_m=float(D.mean()), median_D_m=float(np.median(D)),
            rms_repeat_noise_m=float(np.sqrt(np.mean(noise ** 2))),
            mean_D_over_noise=float(abs(D.mean()) / np.sqrt(np.mean(noise ** 2))),
            segments_help=gates.count('HELP'), segments_harm=gates.count('HARM'), segments_none=gates.count('NONE'),
            fraction_D_negative=float(np.mean(D < 0)), mean_D_ci95=bootstrap_mean(D, rng)['ci95'])
    return out


def posthoc(result):
    """POST-HOC EXPLORATORY (defined after seeing segment results): VIO-vs-wheel scale gap.

    gap = |raw 1s displacement scale error (signed median)| - |encoder scale ratio - 1|.
    Positive gap: raw VIO scale error exceeds encoder scale error. Not pre-registered.
    """
    rng = np.random.default_rng(SEED + 1)
    groups, per_run, rows = [], {}, []
    for r in result['results']:
        x = np.asarray([abs(s['raw_scale_signed']) - abs(s['encoder_scale_ratio'] - 1) for s in r['segments']], float)
        y = np.asarray([s['D_m'] for s in r['segments']], float)
        groups.append((x, y)); per_run[r['run']] = spearman(x, y)
        rows += [dict(run=r['run'], start_s=s['start_s'], gap=float(g), D_m=s['D_m']) for s, g in zip(r['segments'], x)]
    pooled = pooled_corr(groups)
    pos = [row['D_m'] for row in rows if np.isfinite(row['gap']) and row['gap'] > 0]
    neg = [row['D_m'] for row in rows if np.isfinite(row['gap']) and row['gap'] <= 0]
    implied = {r['run']: r['audit']['encoder_forward_residual_rms_mps'] ** 2 for r in result['results']}
    return dict(label='POST_HOC_EXPLORATORY', definition=posthoc.__doc__.strip(), per_run_spearman=per_run,
                pooled_rank_corr=pooled, circular_shift_p=circular_p(groups, pooled, rng),
                D_gap_positive=bootstrap_mean(pos, rng), D_gap_nonpositive=bootstrap_mean(neg, rng),
                residual_variance_vs_declared=dict(declared_variance=4.445126050420168e-05,
                                                   encoder_minus_mocap_forward_residual_variance=implied,
                                                   note='Residual includes mocap differentiation/clock/calibration error; upper-bound-like, not wheel covariance'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--posthoc-from', type=Path)
    args = p.parse_args()
    args.output.resolve().relative_to(ROOT / 'private')
    if args.posthoc_from:
        out = posthoc(json.loads(args.posthoc_from.read_text()))
        args.output.write_text(json.dumps(out, indent=1) + '\n')
        print(json.dumps(out, indent=1))
        return
    args.output.mkdir(parents=True, exist_ok=False)
    import cv2
    cv2.setNumThreads(1)
    started = time.time()
    results = [analyse_run(run, cv2) for run in ('office1-5-45s', 'office1-7-35s')]
    stats = statistics(results)
    descriptive = audit_only('office1-6-35s')
    protocol = ROOT / 'experiments/wheel_qualification_v02_protocol.json'
    out = dict(status='COMPLETED_ANALYSIS', protocol_sha256=sha256(protocol), code_sha256=sha256(Path(__file__)),
               results=results, statistics=stats, office1_6=descriptive, elapsed_s=time.time() - started)
    (args.output / 'result.json').write_text(json.dumps(out, indent=1, allow_nan=True) + '\n')
    summary = dict(repeat=stats['repeat_variability'],
                   corr={k: (v['pooled_rank_corr'], v['circular_shift_p'], v['label']) for k, v in stats['correlations'].items()})
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
