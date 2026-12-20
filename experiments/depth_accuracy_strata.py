#!/usr/bin/env python3
"""Stratified T265 stereo depth error against independent D435 references (R1, v0.2).

Re-runs the unchanged v0.1 StereoDepth profiles on the existing native D435
reference samples and characterises signed error, robust spread, coverage and
failure conditions by reference distance, field-of-view position, rectified-left
texture and reference depth discontinuity. A reference-free rectified epipolar
check (feature tracking left->right) is included so calibration hypotheses can be
tested without fitting to D435. D435 is a reference with its own error model, not
ground truth; results are MEASURED SENSOR AGREEMENT, not absolute accuracy.

No matcher parameter or threshold is changed; OptiTrack only compensates the
reference-to-camera motion at evaluation time, as in v0.1.
"""
import argparse
from dataclasses import replace
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from t265_reborn.depth import StereoDepth  # noqa: E402
from t265_reborn.geometry import cloud, rasterize_depth, transform  # noqa: E402
from t265_reborn.model import StereoFrame  # noqa: E402
from t265_reborn.sources import ResizedSource  # noqa: E402
from wheel_fusion_metrics import interpolate  # noqa: E402

_spec = importlib.util.spec_from_file_location('v01_reference', ROOT/'experiments'/'openloris_depth_reference.py')
V01 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V01)

PROFILES = ((212, 200), (424, 400))
DISTANCE_BINS = (0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0)
ANGLE_BINS = (0, 10, 20, 30, 40, 50, 60)
TEXTURE_BINS = (0, 4, 8, 16, 32, 64, np.inf)
WINDOW = 5  # equals the frozen SGBM block size
# Nominal D435 values for the reference-noise term only (Intel D400 datasheet:
# 50 mm baseline, ~0.08 px subpixel RMS). Not measured here; sensitivity only.
D435_BASELINE_M = 0.050
D435_SUBPIXEL_PX = 0.08
SIGMA_D_CANDIDATES_PX = (1/16/np.sqrt(12), 0.1, 0.25)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def robust_sigma(x):
    return float(1.4826*np.median(np.abs(x-np.median(x)))) if len(x) else None


def summarize(err, ref, valid_mask, d_err=None):
    """err/ref over valid pixels; valid_mask over all reference-supported pixels."""
    out = dict(reference_pixels=int(valid_mask.size), coverage=float(valid_mask.mean()) if valid_mask.size else None,
               common_pixels=int(err.size))
    if err.size:
        a = np.abs(err)
        out.update(median_signed_m=float(np.median(err)), median_abs_m=float(np.median(a)),
                   robust_sigma_m=robust_sigma(err), p90_abs_m=float(np.percentile(a, 90)),
                   rmse_m=float(np.sqrt(np.mean(err**2))), within_10percent=float(np.mean(a <= .1*ref)),
                   median_relative=float(np.median(err/ref)))
        if d_err is not None:
            out.update(median_disparity_error_px=float(np.median(d_err)), robust_sigma_disparity_px=robust_sigma(d_err))
    return out


def binned(values, bins, columns, label):
    rows = []
    idx = np.digitize(values, bins)-1
    for i in range(len(bins)-1):
        sel = idx == i
        row = {label: [float(bins[i]), float(bins[i+1]) if np.isfinite(bins[i+1]) else None]}
        row.update(_stats(columns, sel))
        rows.append(row)
    return rows


def _stats(c, sel):
    v = c['valid'][sel]
    m = sel & c['valid']
    return summarize(c['err'][m], c['ref'][m], v, c['derr'][m])


def epipolar(left, right, roi, cx, cy, f):
    """Reference-free vertical residual of rectified rows via forward/backward LK."""
    p = cv2.goodFeaturesToTrack(left, 600, .01, 6, mask=roi.astype(np.uint8))
    if p is None:
        return np.zeros((0, 4))
    win = (21, 21) if left.shape[1] > 300 else (11, 11)
    q, ok, _ = cv2.calcOpticalFlowPyrLK(left, right, p, None, winSize=win, maxLevel=3)
    b, ok2, _ = cv2.calcOpticalFlowPyrLK(right, left, q, None, winSize=win, maxLevel=3)
    good = (ok[:, 0] == 1) & (ok2[:, 0] == 1) & (np.linalg.norm((b-p)[:, 0], axis=1) < .3)
    d = (q-p)[good, 0]
    return np.column_stack([p[good, 0, 0]-cx, p[good, 0, 1]-cy, d[:, 0], d[:, 1]])/np.array([f, f, 1, 1])


def texture_map(image):
    g = image.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)/8
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)/8
    return cv2.blur(np.sqrt(gx*gx+gy*gy), (WINDOW, WINDOW))


def edge_map(ref):
    finite = np.isfinite(ref)
    big = np.where(finite, ref, -np.inf)
    small = np.where(finite, ref, np.inf)
    kernel = np.ones((WINDOW, WINDOW), np.uint8)
    hi = cv2.dilate(big.astype(np.float32), kernel)
    lo = cv2.erode(small.astype(np.float32), kernel)
    holes = cv2.erode(finite.astype(np.uint8), kernel) == 0
    return holes | ((hi-lo) > .1*np.where(finite, ref, np.inf))


def robust_fit(A, y, iterations=20):
    """Huber IRLS; descriptive decomposition only, never applied to outputs."""
    w = np.ones(len(y))
    coef = np.zeros(A.shape[1])
    for _ in range(iterations):
        coef = np.linalg.lstsq(A*w[:, None], y*w, rcond=None)[0]
        r = y-A@coef
        s = max(1.4826*np.median(np.abs(r)), 1e-6)
        k = 1.345*s
        w = np.sqrt(np.where(np.abs(r) <= k, 1, k/np.maximum(np.abs(r), 1e-12)))
    return coef, float(1.4826*np.median(np.abs(y-A@coef)))


def run_profile(reference, data, source, native_cal, base_left, base_depth, kd, gt_times, gt_matrices,
                width, height, rng_seed, arrays_dir=None):
    origin = data['source_origin_ns']
    empty = SimpleNamespace(calibration=native_cal)
    resize = ResizedSource(empty, width, height)
    stereo = StereoDepth(resize.calibration, disparities=32, block_size=5, max_depth=8., lr_check=True)
    f, B = float(stereo.K[0, 0]), float(stereo.baseline)
    cx, cy = float(stereo.K[0, 2]), float(stereo.K[1, 2])
    v, u = np.mgrid[0:height, 0:width]
    angle = np.degrees(np.arctan(np.hypot(u-cx, v-cy)/f))
    grid = (np.minimum(3*v//height, 2)*3+np.minimum(3*u//width, 2)).astype(np.int8)
    cols = {k: [] for k in ('err', 'ref', 'valid', 'derr', 'angle', 'grid', 'texture', 'edge', 'sample', 'xn', 'yn', 'pred_all')}
    epi = []
    per_sample = []
    full = dict(pred=[], ref=[], left=[])
    v01_errors = []
    times = []
    for sample in data['samples']:
        key = sample['sample']
        ltime = (sample['left']['timestamp_ns']-origin)*1e-9
        dtime = (sample['depth']['header']['stamp_ns']-origin)*1e-9
        if abs(sample['depth_minus_left_ns']) > 20000000:
            raise ValueError('Camera gap exceeds frozen 20 ms')
        poses, ok = interpolate(gt_times, gt_matrices, [ltime, dtime, ltime-.05, ltime+.05], max_gap=.025)
        if not ok[:2].all():
            raise ValueError('OptiTrack bracket missing; v0.1 excluded none')
        frame = StereoFrame(V01.load_image(source, sample['left']), V01.load_image(source, sample['right']), ltime,
                            'openloris-source', sample['left']['frame_number'], native_cal.digest,
                            provenance='public-source-fisheye; no estimated or GT pose input')

        class OneFrame:
            calibration = native_cal

            def __iter__(self):
                return iter([frame])
        begin = time.perf_counter()
        depth = stereo.compute(next(iter(ResizedSource(OneFrame(), width, height))))
        times.append((time.perf_counter()-begin)*1000)
        meta = sample['depth']
        p = (reference/meta['path']).resolve()
        if not p.is_relative_to((reference/'depth').resolve()):
            raise ValueError('Reference image path escape')
        raw = p.read_bytes()
        if digest(raw) != meta['sha256']:
            raise ValueError('Reference pixels changed')
        dtype = np.dtype('>u2' if meta['bigendian'] else '<u2')
        z = np.ndarray((meta['height'], meta['width']), dtype=dtype, buffer=raw, strides=(meta['step'], 2)).astype(np.float64)*data['depth_scale_m']
        z[z <= 0] = np.nan
        rect = np.eye(4)
        rect[:3, :3] = depth.R_rect_left
        corrected = rect@np.linalg.inv(base_left)@np.linalg.inv(poses[0])@poses[1]@base_depth
        ref = rasterize_depth(transform(cloud(z, kd), corrected), depth.K, (height, width), 8.)
        full['pred'].append(depth.depth.astype(np.float32))
        full['ref'].append(ref.astype(np.float32))
        full['left'].append(depth.left)
        common = np.isfinite(depth.depth) & np.isfinite(ref)
        v01_errors.append(depth.depth[common].astype(float)-ref[common])
        support = np.isfinite(ref)
        pred = depth.depth[support].astype(float)
        r = ref[support]
        valid = np.isfinite(pred)
        err = np.where(valid, pred-r, np.nan)
        derr = np.where(valid, f*B/np.where(valid, pred, 1)-f*B/r, np.nan)
        tex = texture_map(depth.left)
        edge = edge_map(ref)
        cols['err'].append(err.astype(np.float32))
        cols['ref'].append(r.astype(np.float32))
        cols['valid'].append(valid)
        cols['derr'].append(derr.astype(np.float32))
        cols['angle'].append(angle[support].astype(np.float32))
        cols['grid'].append(grid[support])
        cols['texture'].append(tex[support])
        cols['edge'].append(edge[support])
        cols['sample'].append(np.full(int(support.sum()), key, np.int16))
        cols['xn'].append(((u[support]-cx)/f).astype(np.float32))
        cols['yn'].append(((v[support]-cy)/f).astype(np.float32))
        cols['pred_all'].append(np.isfinite(depth.depth).mean())
        e = epipolar(depth.left, depth.right, stereo.roi[0] & stereo.roi[1], cx, cy, f)
        epi.append(e)
        # Evaluation-time body motion (OptiTrack) for failure-condition context only.
        speed = angular = None
        if ok[2:].all():
            dT = np.linalg.inv(poses[2])@poses[3]
            speed = float(np.linalg.norm(dT[:3, 3])/.1)
            angular = float(np.degrees(np.arccos(np.clip((np.trace(dT[:3, :3])-1)/2, -1, 1)))/.1)
        sel = valid & ~edge[support]
        per_sample.append(dict(sample=key, relative_s=ltime, depth_minus_left_ms=sample['depth_minus_left_ns']/1e6,
                               base_speed_m_s=speed, base_angular_deg_s=angular,
                               mean_left_texture=float(tex[stereo.roi[0]].mean()),
                               reference_pixels=int(support.sum()), coverage=float(valid.mean()),
                               median_signed_m=float(np.median(err[valid])) if valid.any() else None,
                               median_abs_m=float(np.median(np.abs(err[valid]))) if valid.any() else None,
                               nonedge_median_disparity_error_px=float(np.median(derr[sel])) if sel.any() else None,
                               epipolar_tracks=int(len(e)),
                               epipolar_median_dy_px=float(np.median(e[:, 3])) if len(e) else None))
        if arrays_dir is not None:
            np.savez_compressed(arrays_dir/f'{width}x{height}-{key:02d}.npz', predicted=depth.depth, reference=ref.astype(np.float32),
                                left=depth.left, texture=tex.astype(np.float32), edge=edge)
    c = {k: (np.concatenate(x) if k != 'pred_all' else np.array(x)) for k, x in cols.items()}
    allv = np.concatenate(v01_errors)
    v01 = dict(pixels=int(allv.size), median_abs_m=float(np.median(np.abs(allv))), rmse_m=float(np.sqrt(np.mean(allv**2))),
               median_signed_m=float(np.median(allv)))
    return stereo, f, B, c, np.concatenate(epi), per_sample, v01, times, full


def analyse(stereo, f, B, c, epi, kd):
    all_sel = np.ones(c['ref'].size, bool)
    textured = c['texture'] >= 8
    clean = ~c['edge'] & textured
    out = dict(overall=_stats(c, all_sel), non_edge=_stats(c, ~c['edge']), edge=_stats(c, c['edge']),
               textured_non_edge=_stats(c, clean))
    out['by_distance'] = binned(c['ref'], DISTANCE_BINS, c, 'reference_z_m')
    sub = {k: (v[clean] if k != 'pred_all' else v) for k, v in c.items()}
    out['by_distance_textured_non_edge'] = binned(sub['ref'], DISTANCE_BINS, sub, 'reference_z_m')
    out['by_radial_angle'] = binned(c['angle'], ANGLE_BINS, c, 'radial_angle_deg')
    out['by_radial_angle_textured_non_edge_1_to_3m'] = binned(
        c['angle'][clean & (c['ref'] >= 1) & (c['ref'] < 3)], ANGLE_BINS,
        {k: v[clean & (c['ref'] >= 1) & (c['ref'] < 3)] for k, v in c.items() if k != 'pred_all'}, 'radial_angle_deg')
    out['by_texture'] = binned(c['texture'], TEXTURE_BINS, c, 'gradient_grey_per_px')
    mid = (c['ref'] >= 1) & (c['ref'] < 3) & ~c['edge']
    out['by_texture_non_edge_1_to_3m'] = binned(c['texture'][mid], TEXTURE_BINS,
                                                {k: v[mid] for k, v in c.items() if k != 'pred_all'}, 'gradient_grey_per_px')
    out['by_grid_3x3_rowmajor'] = [dict(cell=i, **_stats(c, c['grid'] == i)) for i in range(9)]
    out['by_grid_3x3_textured_non_edge_1_to_3m'] = [dict(cell=i, **_stats(c, (c['grid'] == i) & clean & (c['ref'] >= 1) & (c['ref'] < 3))) for i in range(9)]
    # Theoretical random error vs measured robust spread on textured non-edge pixels.
    fd = float(kd[0, 0])
    theory = []
    for row in out['by_distance_textured_non_edge']:
        lo, hi = row['reference_z_m']
        zc = float(np.sqrt(lo*hi))
        t = dict(reference_z_m=[lo, hi], z_center_m=zc,
                 t265_sigma_z_m={f'{s:.3f}px': zc*zc*s/(f*B) for s in SIGMA_D_CANDIDATES_PX},
                 d435_nominal_sigma_z_m=zc*zc*D435_SUBPIXEL_PX/(fd*D435_BASELINE_M),
                 expected_disparity_px=f*B/zc,
                 measured_robust_sigma_m=row.get('robust_sigma_m'),
                 measured_robust_sigma_disparity_px=row.get('robust_sigma_disparity_px'),
                 measured_median_disparity_error_px=row.get('median_disparity_error_px'))
        # Reference noise mapped to T265 disparity units (Z^2 cancels).
        t['d435_nominal_sigma_in_t265_disparity_px'] = D435_SUBPIXEL_PX*f*B/(fd*D435_BASELINE_M)
        theory.append(t)
    out['error_model'] = theory
    # Descriptive systematic decomposition on textured, non-edge pixels 0.5-4 m.
    m = clean & c['valid'] & (c['ref'] >= .5) & (c['ref'] < 4)
    z = c['ref'][m].astype(float)
    dz = c['err'][m].astype(float)
    X = c['xn'][m]*z
    Y = c['yn'][m]*z
    models = {}
    for name, A in (('constant_dz', np.column_stack([np.ones_like(z)])),
                    ('scale', np.column_stack([z])),
                    ('disparity_offset_z2', np.column_stack([z*z])),
                    ('offset_scale_z2', np.column_stack([np.ones_like(z), z, z*z])),
                    ('offset_scale_z2_tilt', np.column_stack([np.ones_like(z), z, z*z, X, Y]))):
        coef, resid = robust_fit(A, dz)
        models[name] = dict(coefficients=coef.tolist(), robust_residual_sigma_m=resid)
    k = models['disparity_offset_z2']['coefficients'][0]
    models['disparity_offset_z2']['implied_disparity_offset_px'] = float(-k*f*B)
    models['disparity_offset_z2']['implied_angle_mrad'] = float(-k*B*1000)
    ft = models['offset_scale_z2_tilt']['coefficients']
    models['offset_scale_z2_tilt']['interpretation'] = (
        'dz = c0 + c1*Z + c2*Z^2 + c3*X + c4*Y; c2 ~ -disparity_offset/(f*B); c3,c4 ~ relative rotation (rad) '
        'between stereo and reference frames about y/x; descriptive only')
    models['offset_scale_z2_tilt']['implied_disparity_offset_px'] = float(-ft[2]*f*B)
    # Disparity-domain view: binned median disparity error vs reference disparity.
    dref = f*B/z
    dd = c['derr'][m].astype(float)
    coef, resid = robust_fit(np.column_stack([np.ones_like(dref), dref]), dd)
    models['disparity_affine'] = dict(coefficients=coef.tolist(), robust_residual_sigma_px=resid,
                                      interpretation='d_pred - d_ref = a + b*d_ref; b ~ relative focal/baseline scale error, a ~ constant disparity offset')
    models['pixels'] = int(m.sum())
    out['systematic_decomposition'] = models
    if len(epi):
        coef = np.linalg.lstsq(np.column_stack([np.ones(len(epi)), epi[:, 0], epi[:, 1]]), epi[:, 3], rcond=None)[0]
        out['epipolar_reference_free'] = dict(tracks=int(len(epi)), median_dy_px=float(np.median(epi[:, 3])),
                                              median_abs_dy_px=float(np.median(np.abs(epi[:, 3]))),
                                              p90_abs_dy_px=float(np.percentile(np.abs(epi[:, 3]), 90)),
                                              fit_dy_px_vs_normalized_xy=coef.tolist(),
                                              note='LK tracking residual includes tracker noise; nonzero mean/slope indicates rectification error')
    return out


SYNTHETIC_DISPARITIES_PX = (0.75, 1.3, 2.0, 2.6, 3.5, 4.25, 5.6, 7.0, 8.5, 11.2, 14.0, 20.4)


def synthetic_matcher(stereo, lefts):
    """Matcher-only bias: symmetric +/-d/2 subpixel shifts of real rectified-left texture.

    Known constant disparity, no calibration/rectification involved. The
    validity logic mirrors StereoDepth.compute (positive, in-image, LR check).
    """
    rows = []
    h, w = lefts[0].shape
    for d in SYNTHETIC_DISPARITIES_PX:
        errs = []
        cov = []
        for img in lefts:
            g = img.astype(np.float32)
            sh = lambda dx: cv2.warpAffine(g, np.float32([[1, 0, dx], [0, 1, 0]]), (w, h), flags=cv2.INTER_LINEAR,
                                           borderMode=cv2.BORDER_REFLECT)
            left = np.clip(np.rint(sh(d/2)), 0, 255).astype(np.uint8)
            right = np.clip(np.rint(sh(-d/2)), 0, 255).astype(np.uint8)
            disp = stereo.left_matcher.compute(left, right).astype(np.float32)/16
            dr = stereo.right_matcher.compute(right, left).astype(np.float32)/16
            y, x = np.indices(disp.shape)
            xr = np.rint(x-disp).astype(np.int32)
            xc = np.clip(xr, 0, w-1)
            valid = (disp > 0) & (xr >= 0) & (xr < w) & (dr[y, xc] > -stereo.disparities) & (np.abs(disp+dr[y, xc]) <= 1.5)
            core = np.zeros_like(valid)
            core[8:-8, stereo.disparities+8:-8] = True
            core &= (texture_map(left) >= 8) & stereo.roi[0]
            cov.append(valid[core].mean())
            errs.append(disp[valid & core]-d)
        e = np.concatenate(errs)
        rows.append(dict(true_disparity_px=d, coverage_textured=float(np.mean(cov)), pixels=int(e.size),
                         median_error_px=float(np.median(e)), mean_error_px=float(np.mean(e)), robust_sigma_px=robust_sigma(e),
                         fraction_abs_gt_1px=float(np.mean(np.abs(e) > 1))))
    return rows


def motion_stereo(stereo, source, data, native_cal, base_left, gt_times, gt_matrices, width, height, refs, preds):
    """D435-free check: left-camera-only two-view triangulation with OptiTrack baseline.

    Uses only left intrinsics, base->left extrinsic and OptiTrack relative motion;
    independent of the T265 stereo extrinsic, right camera, SGBM and D435.
    Fixed quality gates (set before results): baseline >= 0.20 m within 2 s,
    parallax >= 2 deg, reprojection <= 1 px, forward-backward LK <= 0.3 px.
    """
    origin = data['source_origin_ns']
    events = json.loads((source/'events.json').read_text())
    lefts = [e for e in events if e['topic'] == '/t265/fisheye1/image_raw']
    by_num = {e['frame_number']: i for i, e in enumerate(lefts)}
    f, B = float(stereo.K[0, 0]), float(stereo.baseline)
    cx, cy = float(stereo.K[0, 2]), float(stereo.K[1, 2])
    Rr = np.eye(4)
    Rr[:3, :3] = stereo.R1
    sx = width/native_cal.width
    rows = []
    dstereo = []
    dd435 = []
    zs = []
    skipped = 0
    for sample, ref, pred in zip(data['samples'], refs, preds):
        i0 = by_num[sample['left']['frame_number']]
        t0 = (lefts[i0]['timestamp_ns']-origin)*1e-9
        P0, ok0 = interpolate(gt_times, gt_matrices, [t0], max_gap=.025)
        if not ok0.all():
            skipped += 1
            continue
        chosen = None
        for k in range(1, 61):
            if i0+k >= len(lefts):
                break
            t1 = (lefts[i0+k]['timestamp_ns']-origin)*1e-9
            P1, ok1 = interpolate(gt_times, gt_matrices, [t1], max_gap=.025)
            if ok1.all() and np.linalg.norm(P1[0][:3, 3]-P0[0][:3, 3]) >= .20:
                chosen = (i0+k, P1[0])
                break
        if chosen is None:
            skipped += 1
            continue
        # T_rect0_rect1: rectified-left at t1 into rectified-left at t0.
        T01 = Rr@np.linalg.inv(base_left)@np.linalg.inv(P0[0])@chosen[1]@base_left@Rr.T
        T10 = np.linalg.inv(T01)

        def rect(event):
            img = cv2.resize(V01.load_image(source, event), (width, height), interpolation=cv2.INTER_AREA)
            return cv2.remap(img, *stereo.maps[0], cv2.INTER_LINEAR)
        a, b = rect(lefts[i0]), rect(lefts[chosen[0]])
        pts = cv2.goodFeaturesToTrack(a, 800, .01, 5, mask=stereo.roi[0].astype(np.uint8))
        if pts is None:
            skipped += 1
            continue
        q, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, pts, None, winSize=(21, 21), maxLevel=4)
        back, ok2, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, winSize=(21, 21), maxLevel=4)
        good = (ok[:, 0] == 1) & (ok2[:, 0] == 1) & (np.linalg.norm((back-pts)[:, 0], axis=1) <= .3)
        p0 = pts[good, 0]
        p1 = q[good, 0]
        if len(p0) < 10:
            skipped += 1
            continue
        n0 = ((p0-[cx, cy])/f).T
        n1 = ((p1-[cx, cy])/f).T
        X = cv2.triangulatePoints(np.eye(4)[:3], T10[:3], n0, n1)
        X = (X[:3]/X[3]).T
        X1 = X@T10[:3, :3].T+T10[:3, 3]
        r0 = np.linalg.norm(((X[:, :2]/X[:, 2:3]).T-n0)*f, axis=0)
        r1 = np.linalg.norm(((X1[:, :2]/X1[:, 2:3]).T-n1)*f, axis=0)
        c1 = T01[:3, 3]
        v0 = X/np.linalg.norm(X, axis=1, keepdims=True)
        v1 = (X-c1)/np.linalg.norm(X-c1, axis=1, keepdims=True)
        parallax = np.degrees(np.arccos(np.clip((v0*v1).sum(1), -1, 1)))
        keep = (X[:, 2] > .3) & (X1[:, 2] > .3) & (r0 <= 1) & (r1 <= 1) & (parallax >= 2)
        u = np.rint(p0[keep, 0]).astype(int)
        v = np.rint(p0[keep, 1]).astype(int)
        zm = X[keep, 2]
        zp = pred[v, u]
        zr = ref[v, u]
        okp = np.isfinite(zp)
        okr = np.isfinite(zr)
        dstereo.append(f*B/zp[okp]-f*B/zm[okp])
        dd435.append(f*B/zr[okr]-f*B/zm[okr])
        zs.append(zm[okp])
        rows.append(dict(sample=sample['sample'], frames_ahead=int(chosen[0]-i0),
                         baseline_m=float(np.linalg.norm(T01[:3, 3])), triangulated=int(keep.sum()),
                         with_stereo=int(okp.sum()), with_d435=int(okr.sum()),
                         median_stereo_minus_motion_disparity_px=float(np.median(dstereo[-1])) if okp.any() else None,
                         median_d435_minus_motion_disparity_px=float(np.median(dd435[-1])) if okr.any() else None))
    ds = np.concatenate(dstereo) if dstereo else np.array([])
    dr = np.concatenate(dd435) if dd435 else np.array([])
    z = np.concatenate(zs) if zs else np.array([])
    by_z = []
    for lo, hi in ((.3, 1.), (1., 2.), (2., 4.), (4., 8.)):
        s = (z >= lo) & (z < hi)
        by_z.append(dict(motion_z_m=[lo, hi], points=int(s.sum()),
                         median_stereo_minus_motion_disparity_px=float(np.median(ds[s])) if s.any() else None))
    return dict(samples_used=len(rows), samples_skipped=skipped, points_with_stereo=int(ds.size), points_with_d435=int(dr.size),
                median_stereo_minus_motion_disparity_px=float(np.median(ds)) if ds.size else None,
                robust_sigma_stereo_minus_motion_px=robust_sigma(ds),
                median_d435_minus_motion_disparity_px=float(np.median(dr)) if dr.size else None,
                robust_sigma_d435_minus_motion_px=robust_sigma(dr),
                per_sample_median_stereo_minus_motion_px=[r['median_stereo_minus_motion_disparity_px'] for r in rows],
                per_sample_median_d435_minus_motion_px=[r['median_d435_minus_motion_disparity_px'] for r in rows],
                by_motion_z=by_z, per_sample=rows,
                gates='baseline>=0.20m within 60 frames; parallax>=2deg; reprojection<=1px; LK fwd-bwd<=0.3px; fixed before results')


def counterfactual(c, f, B, delta):
    """DIAGNOSTIC ONLY, NOT ADOPTED: apply a frozen constant disparity offset."""
    m = c['valid']
    dpred = np.where(m, c['derr']+f*B/c['ref'], np.nan)
    dcorr = dpred-delta
    z = np.where(m & (dcorr > 0), f*B/np.where(dcorr > 0, dcorr, 1), np.nan)
    z[z > 8.] = np.nan
    cc = dict(c)
    cc['valid'] = np.isfinite(z)
    cc['err'] = (z-c['ref']).astype(np.float32)
    cc['derr'] = (np.where(cc['valid'], f*B/np.where(cc['valid'], z, 1), np.nan)-f*B/c['ref']).astype(np.float32)
    clean = ~c['edge'] & (c['texture'] >= 8)
    sub = {k: v[clean] for k, v in cc.items() if k != 'pred_all'}
    return dict(delta_px=float(delta), overall=_stats(cc, np.ones(c['ref'].size, bool)), textured_non_edge=_stats(cc, clean),
                by_distance=binned(c['ref'], DISTANCE_BINS, cc, 'reference_z_m'),
                by_distance_textured_non_edge=binned(sub['ref'], DISTANCE_BINS, sub, 'reference_z_m'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference', action='append', required=True, help='name=path to a v0.1 extracted D435 reference directory')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--protocol', type=Path, required=True)
    p.add_argument('--save-arrays', action='store_true')
    p.add_argument('--diagnosis-run', default='office1-5', help='run whose frozen offsets feed the held-out counterfactual')
    a = p.parse_args()
    out = a.output.resolve()
    if not out.is_relative_to(ROOT/'private'):
        raise ValueError('Keep derived results under the worktree private/')
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    cv2.setNumThreads(1)
    started = time.monotonic()
    report = dict(status='EXECUTED_STRATIFIED_SENSOR_AGREEMENT',
                  scope='WSL CPU OpenCV SGBM vs independent D435 reference; agreement, not absolute accuracy',
                  protocol_sha256=digest(a.protocol.read_bytes()), runs={},
                  matcher=dict(disparities=32, block_size=5, lr_check=True, max_depth_m=8., fisheye_fov_degrees=90.),
                  parameters_changed_from_v01=False, numpy=np.__version__, opencv=cv2.__version__,
                  bins=dict(distance_m=DISTANCE_BINS, radial_angle_deg=ANGLE_BINS, texture=[x if np.isfinite(x) else None for x in TEXTURE_BINS],
                            textured_threshold=8, window=WINDOW),
                  d435_noise_assumption=dict(baseline_m=D435_BASELINE_M, subpixel_px=D435_SUBPIXEL_PX, status='NOMINAL_DATASHEET_NOT_MEASURED'),
                  sources={n: digest((ROOT/n).read_bytes()) for n in (
                      'experiments/depth_accuracy_strata.py', 'experiments/openloris_depth_reference.py',
                      'src/t265_reborn/depth.py', 'src/t265_reborn/geometry.py', 'src/t265_reborn/sources.py')})
    offsets = {}
    for spec in a.reference:
        name, path = spec.split('=', 1)
        reference = Path(path)
        data = json.loads((reference/'result.json').read_text())
        if data['status'] != 'EXTRACTED_SENSOR_REFERENCE':
            raise ValueError('Successful raw reference required')
        source = Path(data['source'])
        manifest = json.loads((source/'result.json').read_text())
        if manifest['artifacts'] != data['source_artifacts']:
            raise ValueError('Reference source snapshot changed')
        for art in ('calibration', 'groundtruth', 'events'):
            if digest((source/(art+'.json')).read_bytes()) != manifest['artifacts'][art]:
                raise ValueError('Source artifact changed: '+art)
        cal = json.loads((source/'calibration.json').read_text())
        native_cal, base_left, base_depth = V01.source_stereo_calibration(cal)
        info = data['calibration']['/d400/depth/camera_info']
        if info['header']['frame'] != 'd400_depth' or not np.allclose(info['D'], 0):
            raise ValueError('Verified undistorted native D435 frame required')
        kd = np.array(info['K']).reshape(3, 3)
        gt = json.loads((source/'groundtruth.json').read_text())
        origin = data['source_origin_ns']
        gt_times = np.array([(row['header']['stamp_ns']-origin)*1e-9 for row in gt])
        gt_matrices = np.array([V01.matrix(row) for row in gt])
        run = dict(input_result_sha256=digest((reference/'result.json').read_bytes()),
                   source_calibration_sha256=digest((source/'calibration.json').read_bytes()),
                   samples=len(data['samples']), d435_K=kd.tolist(), profiles={})
        for width, height in PROFILES:
            arrays = None
            if a.save_arrays:
                arrays = out/f'{name}-arrays'
                arrays.mkdir(exist_ok=True, mode=0o700)
            stereo, f, B, c, epi, per_sample, v01, times, full = run_profile(
                reference, data, source, native_cal, base_left, base_depth, kd, gt_times, gt_matrices, width, height, 0, arrays)
            prof = dict(rectified_f_px=f, baseline_m=B, fB_px_m=f*B, min_depth_at_max_disparity_m=f*B/32,
                        depth_at_1px_disparity_m=f*B, reproduced_v01_common_aggregate=v01,
                        mean_predicted_valid_fraction=float(c['pred_all'].mean()),
                        processing_median_ms=float(np.median(times)), backend=stereo.backend,
                        per_sample=per_sample)
            prof.update(analyse(stereo, f, B, c, epi, kd))
            prof['synthetic_matcher_bias'] = synthetic_matcher(stereo, full['left'][::4])
            prof['motion_stereo_check'] = motion_stereo(stereo, source, data, native_cal, base_left, gt_times, gt_matrices,
                                                        width, height, full['ref'], full['pred'])
            del full
            run['profiles'][f'{width}x{height}'] = prof
            key = f'{width}x{height}'
            if name == a.diagnosis_run:
                offsets[key] = dict(d435_fitted=prof['textured_non_edge']['median_disparity_error_px'],
                                    motion_stereo=prof['motion_stereo_check']['median_stereo_minus_motion_disparity_px'])
            elif key in offsets:
                prof['counterfactual_constant_offset'] = dict(
                    status='DIAGNOSTIC_COUNTERFACTUAL_NOT_ADOPTED', offsets_from=a.diagnosis_run,
                    **{label: counterfactual(c, f, B, value) for label, value in offsets[key].items()})
            del c
        report['runs'][name] = run
    report['elapsed_s'] = time.monotonic()-started
    (out/'result.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    print(json.dumps({n: {k: {'v01': v['reproduced_v01_common_aggregate'], 'td': v['textured_non_edge'].get('median_abs_m'),
                              'epi': v.get('epipolar_reference_free', {}).get('median_dy_px')}
                          for k, v in r['profiles'].items()} for n, r in report['runs'].items()}, indent=1))
    print('elapsed_s', report['elapsed_s'])


if __name__ == '__main__':
    main()
