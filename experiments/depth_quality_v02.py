#!/usr/bin/env python3
"""v0.2 D1/D2/D3 stereo depth quality against independent D435 references.

D1 extends the R1 strata (experiments/depth_accuracy_strata.py) with distance to
reference depth edges and grey edges, OptiTrack motion at frame time, local
valid density, invalid-cause attribution and offset-removed DIAGNOSTIC columns.
D2 measures foreground bleeding at reference depth discontinuities and compares
fixed boundary-aware candidates. D3 compares a fixed photometric ensemble.

Everything is pre-registered in a protocol JSON whose hash is recorded in the
output; no candidate parameter is fitted. D435 is a reference with its own error
(including its own edge artefacts), not ground truth. T265 firmware pose is not
used. OptiTrack only motion-compensates the reference (as v0.1/R1) and supplies
motion strata. Transforms of the same 8-bit image add no scene information: any
D3 gain is matching robustness, not HDR.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import warnings
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('r1_strata', ROOT/'experiments'/'depth_accuracy_strata.py')
R1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R1)
V01 = R1.V01
from t265_reborn.depth import StereoDepth  # noqa: E402
from t265_reborn.geometry import cloud, rasterize_depth, transform  # noqa: E402
from t265_reborn.model import StereoFrame  # noqa: E402
from t265_reborn.sources import ResizedSource  # noqa: E402
try:
    from t265_reborn import _native  # noqa: E402
except ImportError:
    import _native  # noqa: E402

DELTA = {(424, 400): -0.598764181137085, (212, 200): -0.28670060634613037}  # R1 frozen, DIAGNOSTIC only
HBIN = 0.002
NB = 10000  # histogram bins (20 px) + overflow
BAND = 6
WIN = 13
CANNY = (25, 75)
SEED = 20261004
BOOT = 2000
RETAIN = (1.0, .9, .8, .7, .6, .5, .4, .3)
DIST_BINS = R1.DISTANCE_BINS
ANGLE_BINS = (0, 20, 35, 60)
TEX_BINS = R1.TEXTURE_BINS
EDGE_DIST_BINS = (0, 1, 2, 3, 4, 6, 10, np.inf)
GREY_DIST_BINS = (0, 1, 2, 3, 5, 10, np.inf)
SPEED_BINS = (0, .1, .2, .4, np.inf)
ANG_BINS = (0, 10, 20, 40, 80, np.inf)
BLUR_BINS = (0, .25, .5, 1, 2, np.inf)
DENS_BINS = (0, .25, .5, .75, .9, 1.0001)
CAUSES = ('valid', 'left_no_range_band', 'ref_nearer_than_search', 'sgbm_no_match', 'lr_fail', 'other')


def digest(b):
    return hashlib.sha256(b).hexdigest()


def J(d):
    return np.maximum(2.0, 0.2*d)


# ---------------------------------------------------------------- matching
class Matcher:
    def __init__(self, D, block=5, uniq=10, mode=cv2.STEREO_SGBM_MODE_SGBM):
        kw = dict(numDisparities=D, blockSize=block, P1=8*block**2, P2=32*block**2, disp12MaxDiff=1,
                  uniquenessRatio=uniq, speckleWindowSize=50, speckleRange=2, preFilterCap=31, mode=mode)
        self.left = cv2.StereoSGBM_create(minDisparity=0, **kw)
        self.right = cv2.StereoSGBM_create(minDisparity=1-D, **kw)

    def __call__(self, left, right):
        return (self.left.compute(left, right).astype(np.float32)/16,
                self.right.compute(right, left).astype(np.float32)/16)


class Geometry:
    def __init__(self, stereo):
        self.s = stereo
        self.D = stereo.disparities
        self.f = float(stereo.K[0, 0])
        self.B = float(stereo.baseline)
        self.fB = self.f*self.B
        h, w = stereo.roi[0].shape
        self.y, self.x = np.indices((h, w))

    def validity(self, d, dr, lr_tol=1.5):
        """Mirror of StereoDepth.compute validity (regression-gated)."""
        s = self.s
        raw = d > 0
        valid = raw & s.roi[0]
        xr = np.rint(self.x-d).astype(np.int32)
        inside = (xr >= 0) & (xr < d.shape[1])
        xc = np.clip(xr, 0, d.shape[1]-1)
        valid &= inside & s.roi[1][self.y, xc]
        pre_lr = valid.copy()
        drx = dr[self.y, xc]
        resid = np.abs(d+drx)
        lr_ok = (drx > -self.D) & (resid <= lr_tol)
        valid &= lr_ok
        z = _native.depth_from_disparity(d, self.f, self.B, s.offset, s.max_depth)
        valid &= np.isfinite(z)
        return valid, dict(raw=raw, pre_lr=pre_lr, lr_ok=lr_ok, resid=np.where(drx > -self.D, resid, np.inf))

    def zfinite(self, d):
        z = _native.depth_from_disparity(np.ascontiguousarray(d, np.float32), self.f, self.B, self.s.offset, self.s.max_depth)
        return np.isfinite(z)


def jump_pairs(d, valid):
    """Stereo 4-neighbour jumps |dp-dq| >= max(2, 0.2*max). Yields (hy, hx, sy, sx) high pixel + step into high side."""
    out = []
    for axis in (1, 0):
        if axis == 1:
            a, b, va, vb = d[:, :-1], d[:, 1:], valid[:, :-1], valid[:, 1:]
        else:
            a, b, va, vb = d[:-1], d[1:], valid[:-1], valid[1:]
        both = va & vb
        hi = np.maximum(a, b)
        jmp = both & (np.abs(a-b) >= J(hi))
        ya, xa = np.nonzero(jmp & (a > b))  # a is high: high pixel at a, step away from b
        yb, xb = np.nonzero(jmp & (b > a))
        if axis == 1:
            out.append((ya, xa, 0, -1))
            out.append((yb, xb+1, 0, 1))
        else:
            out.append((ya, xa, -1, 0))
            out.append((yb+1, xb, 1, 0))
    return out


def high_side_mask(d, valid):
    h = np.zeros(d.shape, bool)
    for y, x, _, _ in jump_pairs(d, valid):
        h[y, x] = True
    return h


def walk_invalidate(valid, d, steps, edge=None):
    """C4 (edge None): invalidate first `steps` high-side pixels. C5: snap to first grey edge within `steps`."""
    out = valid.copy()
    H, W = valid.shape
    for y, x, sy, sx in jump_pairs(d, valid):
        if not len(y):
            continue
        if edge is None:
            for j in range(steps):
                yy, xx = y+sy*j, x+sx*j
                ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
                out[yy[ok], xx[ok]] = False
            continue
        found = np.full(len(y), -1)
        for j in range(steps):
            yy, xx = y+sy*j, x+sx*j
            ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
            hit = np.zeros(len(y), bool)
            hit[ok] = edge[yy[ok], xx[ok]]
            found[(found < 0) & hit] = j
        for j in range(steps):
            sel = found > j  # pixels strictly between jump and the edge
            yy, xx = y[sel]+sy*j, x[sel]+sx*j
            ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
            out[yy[ok], xx[ok]] = False
    return out


def occlusion(d, valid):
    q = np.where(valid, np.indices(d.shape)[1]-d, np.inf).astype(np.float64)
    rev = np.minimum.accumulate(q[:, ::-1], axis=1)[:, ::-1]
    right_min = np.full_like(q, np.inf)
    right_min[:, :-1] = rev[:, 1:]
    return valid & ~(right_min <= q-0.5)


def variants(left, right):
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    lut_b = np.clip(np.rint(255*(np.arange(256)/255)**0.5), 0, 255).astype(np.uint8)
    lut_d = np.clip(np.rint(255*(np.arange(256)/255)**2.0), 0, 255).astype(np.uint8)
    both = np.concatenate([left.ravel(), right.ravel()])
    lo, hi = np.percentile(both, [1, 99])
    scale = 255/max(hi-lo, 1e-6)
    cn = lambda im: np.clip(np.rint((im.astype(np.float32)-lo)*scale), 0, 255).astype(np.uint8)
    return [('V0_original', left, right), ('V1_clahe', clahe.apply(left), clahe.apply(right)),
            ('V2_gamma_bright', cv2.LUT(left, lut_b), cv2.LUT(right, lut_b)),
            ('V3_gamma_dark', cv2.LUT(left, lut_d), cv2.LUT(right, lut_d)),
            ('V4_contrast_norm', cn(left), cn(right))]


def consensus(stack, min_agree=2):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        m = np.nanmedian(stack, axis=0)
        agree = np.abs(stack-m[None]) <= 1.0
        n = agree.sum(0)
        out = np.nanmedian(np.where(agree, stack, np.nan), axis=0)
    return np.where(n >= min_agree, out, np.nan).astype(np.float32), n >= min_agree


def run_candidates(geo, left, right, texture, grey_edge, matchers):
    """Returns {name: (disparity, valid, ms, extra)} on one rectified pair."""
    res = {}
    t0 = time.perf_counter()
    d, dr = matchers['base'](left, right)
    v, aux = geo.validity(d, dr)
    tb = (time.perf_counter()-t0)*1000
    res['B0_baseline'] = (d, v, tb, dict(aux=aux))
    for name, tol in (('C1_lr10', 1.0), ('C2_lr05', 0.5)):
        t0 = time.perf_counter()
        d1, dr1 = matchers['base'](left, right)
        v1, _ = geo.validity(d1, dr1, tol)
        res[name] = (d1, v1, (time.perf_counter()-t0)*1000, {})

    def post(name, fn):
        t0 = time.perf_counter()
        d1, dr1 = matchers['base'](left, right)
        v1, a1 = geo.validity(d1, dr1)
        v2, extra = fn(d1, v1, a1)
        res[name] = (d1, v2, (time.perf_counter()-t0)*1000, extra)
    post('C3_occlusion', lambda d1, v1, a1: (occlusion(d1, v1), {}))
    post('C4_disc_band', lambda d1, v1, a1: (walk_invalidate(v1, d1, 2), {}))
    post('C5_edge_snap', lambda d1, v1, a1: (walk_invalidate(v1, d1, 4, grey_edge), {}))

    def conf(d1, v1, a1):
        h = high_side_mask(d1, v1)
        dist = cv2.distanceTransform((~h).astype(np.uint8), cv2.DIST_L2, 5)
        c = (np.clip(texture/16, 0, 1)*np.clip(1-np.where(np.isfinite(a1['resid']), a1['resid'], 9)/1.5, 0, 1)
             * np.clip(dist/3, 0, 1)).astype(np.float32)
        c[~v1] = 0
        return v1 & (c >= .25), dict(confidence=c)
    post('C9_confidence', conf)
    for name, key in (('C6_uniq15', 'uniq15'), ('C7_block3', 'block3'), ('C8_hh', 'hh')):
        t0 = time.perf_counter()
        d1, dr1 = matchers[key](left, right)
        v1, _ = geo.validity(d1, dr1)
        res[name] = (d1, v1, (time.perf_counter()-t0)*1000, {})
    # D3 photometric variants (independent disparity each, baseline settings)
    t0 = time.perf_counter()
    vs = variants(left, right)
    tvar = (time.perf_counter()-t0)*1000
    var = []
    for name, l, r in vs:
        t0 = time.perf_counter()
        d1, dr1 = matchers['base'](l, r)
        v1, a1 = geo.validity(d1, dr1)
        ms = (time.perf_counter()-t0)*1000
        var.append((name, d1, v1, a1['resid'], ms))
        if name != 'V0_original':
            res[name] = (d1, v1, ms+tvar/4, {})
    tsum = sum(x[4] for x in var)+tvar
    stack = np.stack([np.where(v1, d1, np.nan) for _, d1, v1, _, _ in var])
    t0 = time.perf_counter()
    f1, v_f1 = consensus(stack)
    v_f1 &= geo.zfinite(np.nan_to_num(f1, nan=-1))
    res['F1_consensus'] = (np.nan_to_num(f1, nan=-1), v_f1, tsum+(time.perf_counter()-t0)*1000, {})
    t0 = time.perf_counter()
    alt, v_alt = consensus(stack[1:])
    base_v = var[0][2]
    f2 = np.where(base_v, var[0][1], alt)
    v_f2 = base_v | v_alt
    v_f2 &= geo.zfinite(np.nan_to_num(f2, nan=-1))
    res['F2_fill'] = (np.nan_to_num(f2, nan=-1).astype(np.float32), v_f2, tsum+(time.perf_counter()-t0)*1000, {})
    t0 = time.perf_counter()
    resid = np.stack([np.where(v1, rr, np.inf) for _, _, v1, rr, _ in var])
    k = np.argmin(resid, axis=0)
    v_f3 = np.isfinite(np.take_along_axis(resid, k[None], 0)[0])
    f3 = np.take_along_axis(np.stack([x[1] for x in var]), k[None], 0)[0]
    res['F3_min_lr'] = (f3.astype(np.float32), v_f3, tsum+(time.perf_counter()-t0)*1000, {})
    return res


# ---------------------------------------------------------------- evaluation context
def boundary_context(ref, fB):
    dref = np.where(np.isfinite(ref), fB/np.where(np.isfinite(ref), ref, 1), np.nan)
    fin = np.isfinite(dref)
    fge = np.zeros(ref.shape, bool)
    bge = np.zeros(ref.shape, bool)
    for axis in (1, 0):
        if axis == 1:
            a, b, fa, fb_ = dref[:, :-1], dref[:, 1:], fin[:, :-1], fin[:, 1:]
        else:
            a, b, fa, fb_ = dref[:-1], dref[1:], fin[:-1], fin[1:]
        both = fa & fb_
        with np.errstate(invalid='ignore'):
            m1 = both & (a-b >= J(a))
            m2 = both & (b-a >= J(b))
        if axis == 1:
            fge[:, :-1] |= m1
            bge[:, 1:] |= m1
            fge[:, 1:] |= m2
            bge[:, :-1] |= m2
        else:
            fge[:-1] |= m1
            bge[1:] |= m1
            fge[1:] |= m2
            bge[:-1] |= m2
    dist_fg = np.rint(cv2.distanceTransform((~fge).astype(np.uint8), cv2.DIST_L2, 5))
    dist_bg = np.rint(cv2.distanceTransform((~bge).astype(np.uint8), cv2.DIST_L2, 5))
    kernel = np.ones((WIN, WIN), np.uint8)
    dfg = cv2.dilate(np.where(fin, dref, -np.inf).astype(np.float32), kernel)
    dbg = cv2.erode(np.where(fin, dref, np.inf).astype(np.float32), kernel)
    with np.errstate(invalid='ignore'):
        bband = np.where(fin & (dfg-dref >= J(dfg)) & (dist_fg >= 1) & (dist_fg <= BAND), dist_fg, 0).astype(np.int8)
        fband = np.where(fin & (dref-dbg >= J(dref)) & (dist_bg >= 1) & (dist_bg <= BAND), dist_bg, 0).astype(np.int8)
    return dict(dref=dref, support=fin, fge=fge, bge=bge, dist_fg=dist_fg, dist_bg=dist_bg, dfg=dfg, dbg=dbg,
                bband=bband, fband=fband)


def hist(x):
    return np.bincount(np.minimum((x/HBIN).astype(np.int64), NB), minlength=NB+1).astype(np.int32)


def evaluate(d, valid, ctx, delta):
    s = ctx['support']
    vs = valid & s
    dd = (d-ctx['dref'])[vs]
    a = np.abs(dd)
    ao = np.abs(dd-delta)
    ne = vs & ctx['nonedge']
    out = dict(S=int(s.sum()), V=int(vs.sum()), bad=int((a > 1).sum()), good=int((a <= 1).sum()),
               bad_or=int((ao > 1).sum()), Vn=int(ne.sum()),
               hist_abs=hist(a), hist_abs_or=hist(ao), hist_ne=hist(np.abs((d-ctx['dref'])[ne])))
    bb, fb = ctx['bband'], ctx['fband']
    with np.errstate(invalid='ignore'):
        bled = valid & (bb > 0) & (d >= (ctx['dref']+ctx['dfg'])/2)
        ero = valid & (fb > 0) & (d <= (ctx['dref']+ctx['dbg'])/2)
    out['B_k'] = np.array([(bb == k).sum() for k in range(1, BAND+1)])
    out['VB_k'] = np.array([(valid & (bb == k)).sum() for k in range(1, BAND+1)])
    out['bled_k'] = np.array([(bled & (bb == k)).sum() for k in range(1, BAND+1)])
    out['F'] = int((fb > 0).sum())
    out['VF'] = int((valid & (fb > 0)).sum())
    out['eroded'] = int(ero.sum())
    sf = high_side_mask(d, valid)
    sf_s = sf & s
    out['st_fge'] = int(sf_s.sum())
    out['st_fge_match'] = int((sf_s & (ctx['dist_fg'] <= 2)).sum())
    dist_st = cv2.distanceTransform((~sf).astype(np.uint8), cv2.DIST_L2, 5)
    out['ref_fge'] = int(ctx['fge'].sum())
    out['ref_fge_match'] = int((ctx['fge'] & (dist_st <= 2)).sum())
    return out


def thin(valid, score, n, rng=None):
    idx = np.flatnonzero(valid)
    if n >= len(idx):
        return valid.copy()
    sc = score.ravel()[idx]
    if rng is not None:
        order = np.lexsort((rng.random(len(idx)), -sc))
    else:
        order = np.argsort(-sc, kind='stable')
    out = np.zeros(valid.size, bool)
    out[idx[order[:n]]] = True
    return out.reshape(valid.shape)


def sparsify(d, valid, ctx, score, rng):
    vs = valid & ctx['support']
    n = int(vs.sum())
    bad, kept = [], []
    for q in RETAIN:
        m = thin(vs, score, int(round(q*n)), rng)
        a = np.abs(d-ctx['dref'])[m]
        bad.append(int((a > 1).sum()))
        kept.append(int(m.sum()))
    return np.array(bad), np.array(kept)


# ---------------------------------------------------------------- per-run processing
def load_run(path):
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
    return SimpleNamespace(reference=reference, data=data, source=source, native_cal=native_cal, base_left=base_left,
                           base_depth=base_depth, kd=kd, gt_times=gt_times, gt_matrices=gt_matrices,
                           input_sha256=digest((reference/'result.json').read_bytes()))


def frames(run, width, height):
    data = run.data
    origin = data['source_origin_ns']
    resize = ResizedSource(SimpleNamespace(calibration=run.native_cal), width, height)
    stereo = StereoDepth(resize.calibration, disparities=32, block_size=5, max_depth=8., lr_check=True)
    for sample in data['samples']:
        ltime = (sample['left']['timestamp_ns']-origin)*1e-9
        dtime = (sample['depth']['header']['stamp_ns']-origin)*1e-9
        if abs(sample['depth_minus_left_ns']) > 20000000:
            raise ValueError('Camera gap exceeds frozen 20 ms')
        poses, ok = R1.interpolate(run.gt_times, run.gt_matrices, [ltime, dtime, ltime-.05, ltime+.05], max_gap=.025)
        if not ok[:2].all():
            raise ValueError('OptiTrack bracket missing')
        frame = StereoFrame(V01.load_image(run.source, sample['left']), V01.load_image(run.source, sample['right']), ltime,
                            'openloris-source', sample['left']['frame_number'], run.native_cal.digest,
                            provenance='public-source-fisheye; no estimated or GT pose input')
        depth = stereo.compute(resize.resize(frame))
        meta = sample['depth']
        p = (run.reference/meta['path']).resolve()
        if not p.is_relative_to((run.reference/'depth').resolve()):
            raise ValueError('Reference image path escape')
        raw = p.read_bytes()
        if digest(raw) != meta['sha256']:
            raise ValueError('Reference pixels changed')
        dtype = np.dtype('>u2' if meta['bigendian'] else '<u2')
        z = np.ndarray((meta['height'], meta['width']), dtype=dtype, buffer=raw, strides=(meta['step'], 2)).astype(np.float64)*data['depth_scale_m']
        z[z <= 0] = np.nan
        rect = np.eye(4)
        rect[:3, :3] = depth.R_rect_left
        corrected = rect@np.linalg.inv(run.base_left)@np.linalg.inv(poses[0])@poses[1]@run.base_depth
        ref = rasterize_depth(transform(cloud(z, run.kd), corrected), depth.K, (height, width), 8.)
        speed = angular = None
        if ok[2:].all():
            dT = np.linalg.inv(poses[2])@poses[3]
            speed = float(np.linalg.norm(dT[:3, 3])/.1)
            angular = float(np.degrees(np.arccos(np.clip((np.trace(dT[:3, :3])-1)/2, -1, 1)))/.1)
        yield stereo, sample, depth, ref, dict(speed=speed, angular=angular, exposure=sample['left']['exposure'])


def frame_context(stereo, geo, depth, ref):
    ctx = boundary_context(ref, geo.fB)
    tex = R1.texture_map(depth.left)
    r1edge = R1.edge_map(ref)
    ctx['texture'] = tex
    ctx['r1edge'] = r1edge
    ctx['nonedge'] = ctx['support'] & (ctx['bband'] == 0) & (ctx['fband'] == 0) & ~r1edge
    grey = cv2.Canny(depth.left, CANNY[0], CANNY[1], apertureSize=3, L2gradient=True) > 0
    ctx['grey'] = grey
    ctx['grey_dist'] = cv2.distanceTransform((~grey).astype(np.uint8), cv2.DIST_L2, 5)
    ctx['grey_ref_edge_agree'] = (int(ctx['fge'].sum()), int((ctx['fge'] & (ctx['grey_dist'] <= 2)).sum()))
    return ctx


def d1_columns(stereo, geo, depth, ref, ctx, aux, motion, width, height):
    s = ctx['support']
    f = geo.f
    cx, cy = float(stereo.K[0, 2]), float(stereo.K[1, 2])
    v, u = np.indices((height, width))
    angle = np.degrees(np.arctan(np.hypot(u-cx, v-cy)/f))
    valid = depth.valid
    dens = cv2.blur(valid.astype(np.float32), (9, 9))
    cause = np.zeros(ref.shape, np.int8)
    inv = ~valid
    left_band = u < stereo.disparities
    near = ref < geo.fB/stereo.disparities
    cause[inv] = 5
    cause[inv & ~aux['lr_ok'] & aux['pre_lr']] = 4
    cause[inv & ~aux['raw']] = 3
    cause[inv & near] = 2
    cause[inv & left_band] = 1
    om = motion['angular']
    blur = None if om is None else np.radians(om)*motion['exposure']*1e-6*f
    n = int(s.sum())
    pred = depth.depth[s].astype(np.float64)
    r = ref[s]
    vv = valid[s]
    with np.errstate(invalid='ignore', divide='ignore'):
        derr = np.where(vv, depth.disparity[s]-geo.fB/r, np.nan)
    edist = np.minimum(ctx['dist_fg'], ctx['dist_bg'])[s]
    side = np.where(ctx['bband'][s] > 0, 1, np.where(ctx['fband'][s] > 0, 2, 0)).astype(np.int8)
    full = lambda x: np.full(n, np.nan if x is None else x, np.float32)
    return dict(err=np.where(vv, pred-r, np.nan).astype(np.float32), ref=r.astype(np.float32), valid=vv,
                derr=derr.astype(np.float32), angle=angle[s].astype(np.float32), texture=ctx['texture'][s],
                r1edge=ctx['r1edge'][s], edist=edist.astype(np.float32), side=side,
                gdist=ctx['grey_dist'][s].astype(np.float32), speed=full(motion['speed']), angular=full(om),
                blur=full(blur), dens=dens[s], cause=cause[s])


def strat(c, sel, delta):
    v = c['valid'][sel]
    m = sel & c['valid']
    out = dict(n_support=int(sel.sum()), coverage=float(v.mean()) if v.size else None, n_valid=int(m.sum()))
    if m.sum():
        e = c['err'][m].astype(float)
        dd = c['derr'][m].astype(float)
        out.update(median_signed_mm=1000*float(np.median(e)), median_abs_mm=1000*float(np.median(np.abs(e))),
                   median_dd_px=float(np.median(dd)), robust_sigma_dd_px=R1.robust_sigma(dd),
                   median_abs_dd_offset_removed_px=float(np.median(np.abs(dd-delta))),
                   bad1=float(np.mean(np.abs(dd) > 1)), bad1_offset_removed=float(np.mean(np.abs(dd-delta) > 1)))
    return out


def table(c, values, bins, delta, label, mask=None):
    rows = []
    idx = np.digitize(values, bins)-1
    for i in range(len(bins)-1):
        sel = idx == i
        if mask is not None:
            sel &= mask
        rows.append({label: [float(bins[i]), float(bins[i+1]) if np.isfinite(bins[i+1]) else None], **strat(c, sel, delta)})
    return rows


def d1_analysis(c, delta, f, D):
    allm = np.ones(c['ref'].size, bool)
    clean = ~c['r1edge'] & (c['texture'] >= 8)
    out = dict(overall=strat(c, allm, delta), textured_non_edge=strat(c, clean, delta))
    out['by_distance'] = table(c, c['ref'], DIST_BINS, delta, 'ref_z_m')
    out['by_distance_textured_non_edge'] = table(c, c['ref'], DIST_BINS, delta, 'ref_z_m', clean)
    mid = (c['ref'] >= 1) & (c['ref'] < 3)
    out['by_angle_center_mid_periphery'] = table(c, c['angle'], ANGLE_BINS, delta, 'radial_angle_deg')
    out['by_angle_textured_non_edge_1_3m'] = table(c, c['angle'], ANGLE_BINS, delta, 'radial_angle_deg', clean & mid)
    out['by_texture_non_edge_1_3m'] = table(c, c['texture'], TEX_BINS, delta, 'gradient', ~c['r1edge'] & mid)
    for name, code in (('background_side', 1), ('foreground_side', 2), ('other', 0)):
        out[f'by_ref_edge_distance_{name}'] = table(c, c['edist'], EDGE_DIST_BINS, delta, 'px', c['side'] == code)
    out['by_ref_edge_distance_all_1_3m'] = table(c, c['edist'], EDGE_DIST_BINS, delta, 'px', mid)
    out['by_grey_edge_distance_1_3m'] = table(c, c['gdist'], GREY_DIST_BINS, delta, 'px', mid)
    out['by_grey_edge_distance_textured_nonedge_1_3m'] = table(c, c['gdist'], GREY_DIST_BINS, delta, 'px', mid & clean)
    fin = np.isfinite(c['angular'])
    out['by_speed_1_3m'] = table(c, np.nan_to_num(c['speed'], nan=-1), SPEED_BINS, delta, 'm_s', mid & fin)
    out['by_angular_rate_1_3m'] = table(c, np.nan_to_num(c['angular'], nan=-1), ANG_BINS, delta, 'deg_s', mid & fin)
    out['by_blur_proxy_1_3m'] = table(c, np.nan_to_num(c['blur'], nan=-1), BLUR_BINS, delta, 'px', mid & fin)
    out['by_blur_proxy_textured_nonedge_1_3m'] = table(c, np.nan_to_num(c['blur'], nan=-1), BLUR_BINS, delta, 'px', mid & fin & clean)
    out['by_local_valid_density_1_3m'] = table(c, c['dens'], DENS_BINS, delta, 'fraction', mid)
    out['invalid_cause_fraction_of_support'] = {k: float(np.mean(c['cause'] == i)) for i, k in enumerate(CAUSES)}
    out['invalid_cause_1_3m'] = {k: float(np.mean(c['cause'][mid] == i)) for i, k in enumerate(CAUSES)}
    # Decomposition: calibration offset vs matcher spread/failures/bleeding.
    m = clean & c['valid'] & (c['ref'] >= .5) & (c['ref'] < 4)
    dd = c['derr'][m].astype(float)
    v = c['valid']
    ddall = c['derr'][v].astype(float)
    bad_or = np.abs(ddall-delta) > 1
    near_edge = c['edist'][v] <= 3
    out['decomposition'] = dict(
        frozen_offset_px=delta, frozen_offset_mrad=1000*delta/f,
        clean_0p5_4m_median_dd_px=float(np.median(dd)), clean_0p5_4m_robust_sigma_dd_px=R1.robust_sigma(dd),
        clean_0p5_4m_median_abs_dd_raw_px=float(np.median(np.abs(dd))),
        clean_0p5_4m_median_abs_dd_offset_removed_px=float(np.median(np.abs(dd-delta))),
        clean_0p5_4m_bad1_raw=float(np.mean(np.abs(dd) > 1)), clean_0p5_4m_bad1_offset_removed=float(np.mean(np.abs(dd-delta) > 1)),
        all_valid_bad1_raw=float(np.mean(np.abs(ddall) > 1)), all_valid_bad1_offset_removed=float(bad_or.mean()),
        share_of_offset_removed_bad_within_3px_of_ref_edge=float(near_edge[bad_or].mean()) if bad_or.any() else None,
        share_of_valid_within_3px_of_ref_edge=float(near_edge.mean()),
        share_of_offset_removed_bad_beyond_4m=float((c['ref'][v][bad_or] >= 4).mean()) if bad_or.any() else None,
        share_of_offset_removed_bad_low_texture_lt4=float((c['texture'][v][bad_or] < 4).mean()) if bad_or.any() else None,
        pixels_clean=int(m.sum()))
    return out


# ---------------------------------------------------------------- statistics
def sum_w(W, arr):
    arr = np.asarray(arr)
    return W@arr.reshape(len(arr), -1).astype(np.float64)


def med_from_hist(H):
    H = np.atleast_2d(H)
    cum = np.cumsum(H, axis=1)
    tot = cum[:, -1:]
    idx = np.argmax(cum >= tot/2, axis=1)
    return (idx+.5)*HBIN


METRICS = ('coverage', 'bad1', 'good_coverage', 'median_abs_dd_px', 'nonedge_median_abs_dd_px', 'bad1_offset_removed',
           'median_abs_dd_offset_removed_px', 'bleed_rate', 'bleed_width_px', 'background_band_coverage', 'erosion_rate',
           'edge_precision', 'edge_recall', 'edge_f')


def metrics(rows, W):
    """rows: list of per-frame dicts; W: (R, n) frame weights. Returns {metric: (R,)}."""
    g = lambda k: sum_w(W, [r[k] for r in rows])
    S, V, bad, good, bad_or, VB, bled, B = g('S')[:, 0], g('V')[:, 0], g('bad')[:, 0], g('good')[:, 0], g('bad_or')[:, 0], g('VB_k'), g('bled_k'), g('B_k')
    with np.errstate(invalid='ignore', divide='ignore'):
        p = g('st_fge_match')[:, 0]/g('st_fge')[:, 0]
        rc = g('ref_fge_match')[:, 0]/g('ref_fge')[:, 0]
        out = dict(coverage=V/S, bad1=bad/V, good_coverage=good/S, bad1_offset_removed=bad_or/V,
                   median_abs_dd_px=med_from_hist(g('hist_abs')), nonedge_median_abs_dd_px=med_from_hist(g('hist_ne')),
                   median_abs_dd_offset_removed_px=med_from_hist(g('hist_abs_or')),
                   bleed_rate=bled.sum(1)/VB.sum(1), bleed_width_px=np.nansum(bled/VB, axis=1),
                   background_band_coverage=VB.sum(1)/B.sum(1), erosion_rate=g('eroded')[:, 0]/g('VF')[:, 0],
                   edge_precision=p, edge_recall=rc, edge_f=2*p*rc/(p+rc))
    return out


def boot_weights(n, rng):
    W = np.zeros((BOOT, n))
    idx = rng.integers(0, n, size=(BOOT, n))
    for i in range(BOOT):
        W[i] = np.bincount(idx[i], minlength=n)
    return W


def compare(cand, base, Wb, keys):
    one = np.ones((1, len(cand)))
    pc, pb = metrics(cand, one), metrics(base, one)
    bc, bb = metrics(cand, Wb), metrics(base, Wb)
    out = {}
    for k in keys:
        dlt = bc[k]-bb[k]
        dlt = dlt[np.isfinite(dlt)]
        out[k] = dict(candidate=float(pc[k][0]), baseline=float(pb[k][0]), delta=float(pc[k][0]-pb[k][0]),
                      ci95=[float(np.percentile(dlt, 2.5)), float(np.percentile(dlt, 97.5))] if dlt.size else None)
    return out


def auc_compare(sp_a, sp_b, Wb):
    """Sparsification AUC (mean bad1 over retention levels) for rankings a vs b; pooled per-frame counts."""
    def auc(sp, W):
        bad = W@np.array([s[0] for s in sp], float)
        kept = W@np.array([s[1] for s in sp], float)
        return np.mean(bad/kept, axis=1), bad/kept
    one = np.ones((1, len(sp_a)))
    a1, ca = auc(sp_a, one)
    b1, cb = auc(sp_b, one)
    ab, _ = auc(sp_a, Wb)
    bb, _ = auc(sp_b, Wb)
    d = ab-bb
    return dict(auc_confidence=float(a1[0]), auc_texture=float(b1[0]), delta=float(a1[0]-b1[0]),
                ci95=[float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))],
                curve_confidence=ca[0].tolist(), curve_texture=cb[0].tolist(), retain=list(RETAIN))


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--reference', action='append', required=True, help='name=path')
    ap.add_argument('--protocol', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--max-frames', type=int, default=0, help='smoke test only')
    a = ap.parse_args()
    out = a.output.resolve()
    if not out.is_relative_to(ROOT/'private'):
        raise ValueError('Keep derived results under the worktree private/')
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    cv2.setNumThreads(1)
    started = time.monotonic()
    report = dict(status='EXECUTED_PREREGISTERED_D1_D2_D3', protocol_sha256=digest(a.protocol.read_bytes()),
                  scope='WSL x86 CPU, OpenCV SGBM vs independent D435 reference; sensor agreement, not absolute accuracy',
                  opencv=cv2.__version__, numpy=np.__version__, runs={},
                  sources={n: digest((ROOT/n).read_bytes()) for n in (
                      'experiments/depth_quality_v02.py', 'experiments/depth_accuracy_strata.py',
                      'experiments/openloris_depth_reference.py', 'src/t265_reborn/depth.py', 'src/t265_reborn/geometry.py',
                      'src/t265_reborn/sources.py')})
    D2 = ('C1_lr10', 'C2_lr05', 'C3_occlusion', 'C4_disc_band', 'C5_edge_snap', 'C6_uniq15', 'C7_block3', 'C8_hh', 'C9_confidence')
    D3 = ('V1_clahe', 'V2_gamma_bright', 'V3_gamma_dark', 'V4_contrast_norm', 'F1_consensus', 'F2_fill', 'F3_min_lr')
    for spec in a.reference:
        name, path = spec.split('=', 1)
        run = load_run(path)
        rrep = dict(input_result_sha256=run.input_sha256, samples=len(run.data['samples']), profiles={})
        for width, height in ((424, 400), (212, 200)):
            delta = DELTA[(width, height)]
            cols = []
            per = {}
            times = {}
            ctrl, cov_tab, spars = {}, {}, ([], [])
            regression = dict(frames=0, disparity_equal=0, valid_equal=0)
            agree = [0, 0]
            matchers = geo = None
            for i, (stereo, sample, depth, ref, motion) in enumerate(frames(run, width, height)):
                if a.max_frames and i >= a.max_frames:
                    break
                if geo is None:
                    geo = Geometry(stereo)
                    D = stereo.disparities
                    matchers = dict(base=Matcher(D), uniq15=Matcher(D, uniq=15), block3=Matcher(D, block=3),
                                    hh=Matcher(D, mode=cv2.STEREO_SGBM_MODE_HH))
                ctx = frame_context(stereo, geo, depth, ref)
                agree[0] += ctx['grey_ref_edge_agree'][0]
                agree[1] += ctx['grey_ref_edge_agree'][1]
                d0, dr0 = matchers['base'](depth.left, depth.right)
                v0, aux = geo.validity(d0, dr0)
                regression['frames'] += 1
                regression['disparity_equal'] += int(np.array_equal(d0, depth.disparity))
                regression['valid_equal'] += int(np.array_equal(v0, depth.valid))
                if not (np.array_equal(d0, depth.disparity) and np.array_equal(v0, depth.valid)):
                    raise RuntimeError('Baseline re-implementation does not reproduce StereoDepth; abort')
                cols.append(d1_columns(stereo, geo, depth, ref, ctx, aux, motion, width, height))
                if (width, height) != (424, 400):
                    continue
                res = run_candidates(geo, depth.left, depth.right, ctx['texture'], ctx['grey'], matchers)
                if not (np.array_equal(res['B0_baseline'][0], depth.disparity) and np.array_equal(res['B0_baseline'][1], depth.valid)):
                    raise RuntimeError('Candidate baseline mismatch; abort')
                bd, bv = res['B0_baseline'][0], res['B0_baseline'][1]
                for cname, (d, v, ms, extra) in res.items():
                    per.setdefault(cname, []).append(evaluate(d, v, ctx, delta))
                    times.setdefault(cname, []).append(ms)
                    # D2(b) matched-coverage control: baseline thinned to this candidate's valid count by texture.
                    ctrl.setdefault(cname, []).append(evaluate(bd, thin(bv, ctx['texture'], int(v.sum())), ctx, delta))
                    for target in (.6, .7):
                        vs = v & ctx['support']
                        m = thin(vs, ctx['texture'], int(round(target*ctx['support'].sum())))
                        cov_tab.setdefault((cname, target), []).append(evaluate(d, m, ctx, delta))
                rng = np.random.default_rng(SEED+i)
                conf = res['C9_confidence'][3]['confidence']
                # rank the baseline valid set by C9 confidence (recomputed on baseline valid = same matcher) vs texture
                spars[0].append(sparsify(bd, bv, ctx, conf, np.random.default_rng(SEED+i)))
                spars[1].append(sparsify(bd, bv, ctx, ctx['texture'], rng))
            c = {k: np.concatenate([x[k] for x in cols]) for k in cols[0]}
            prof = dict(regression_gate=regression, f_px=geo.f, baseline_m=geo.B, delta_diagnostic_px=delta,
                        grey_edge_agreement=dict(ref_fge=agree[0], within_2px_of_grey_edge=agree[1],
                                                 fraction=agree[1]/agree[0] if agree[0] else None),
                        motion_per_frame=[dict(speed=float(x['speed'][0]) if len(x['speed']) else None,
                                               angular=float(x['angular'][0]) if len(x['angular']) else None,
                                               blur_px=float(x['blur'][0]) if len(x['blur']) else None) for x in cols],
                        d1=d1_analysis(c, delta, geo.f, geo.D))
            del c, cols
            if per:
                n = len(per['B0_baseline'])
                Wb = boot_weights(n, np.random.default_rng(SEED))
                one = np.ones((1, n))
                base = per['B0_baseline']
                cand = {}
                for cname in per:
                    pm = metrics(per[cname], one)
                    entry = dict(point={k: float(v[0]) for k, v in pm.items()},
                                 runtime_median_ms=float(np.median(times[cname])),
                                 runtime_p90_ms=float(np.percentile(times[cname], 90)))
                    VB = np.sum([r['VB_k'] for r in per[cname]], 0)
                    bl = np.sum([r['bled_k'] for r in per[cname]], 0)
                    entry['bleed_by_distance'] = dict(B_k=np.sum([r['B_k'] for r in per[cname]], 0).tolist(), valid_k=VB.tolist(),
                                                      bled_k=bl.tolist(), rate_k=(bl/np.maximum(VB, 1)).tolist())
                    if cname != 'B0_baseline':
                        entry['vs_baseline'] = compare(per[cname], base, Wb, METRICS)
                        entry['vs_matched_coverage_control'] = compare(per[cname], ctrl[cname], Wb, ('bleed_rate', 'bleed_width_px', 'bad1', 'median_abs_dd_px', 'coverage'))
                    entry['matched_coverage'] = {str(t): {k: float(v[0]) for k, v in metrics(cov_tab[(cname, t)], one).items()
                                                          if k in ('coverage', 'bad1', 'median_abs_dd_px', 'bad1_offset_removed', 'bleed_rate')}
                                                 for t in (.6, .7)}
                    cand[cname] = entry
                prof['candidates'] = cand
                prof['c9_sparsification_vs_texture'] = auc_compare(spars[0], spars[1], Wb)
                prof['verdicts'] = verdicts(cand, D2, D3)
            rrep['profiles'][f'{width}x{height}'] = prof
        report['runs'][name] = rrep
    report['cross_run_verdicts'] = cross(report, D2, D3)
    report['elapsed_s'] = time.monotonic()-started
    (out/'result.json').write_text(json.dumps(clean(report), indent=1, allow_nan=False)+'\n')
    print(json.dumps(report['cross_run_verdicts'], indent=1))
    print('elapsed_s', report['elapsed_s'])


def clean(o):
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if np.isfinite(o) else None
    return o


def verdicts(cand, D2, D3):
    v = {}
    for c in D2:
        e = cand[c]
        vb, vc = e['vs_baseline'], e['vs_matched_coverage_control']
        a = vb['bleed_rate']['ci95'][1] < 0
        skip_b = vb['coverage']['delta'] >= 0
        b = True if skip_b else vc['bleed_rate']['ci95'][1] < 0
        cc = vb['nonedge_median_abs_dd_px']['ci95'][1] < .02
        v[c] = dict(a_bleed_lower=a, b_beats_matched_coverage_control=b, b_skipped_coverage_not_lower=skip_b,
                    c_nonedge_noninferior=cc, pass_run=bool(a and b and cc), coverage_loss=-vb['coverage']['delta'])
    for c in D3:
        vb = cand[c]['vs_baseline']
        a = vb['good_coverage']['ci95'][0] > 0
        b = vb['bad1']['ci95'][1] < .01
        cc = vb['median_abs_dd_px']['ci95'][1] < .02
        d = vb['bleed_rate']['ci95'][1] < .01
        v[c] = dict(a_good_coverage_higher=a, b_bad1_noninferior=b, c_median_noninferior=cc, d_bleed_noninferior=d,
                    pass_run=bool(a and b and cc and d))
    return v


def cross(report, D2, D3):
    runs = [r['profiles']['424x400'] for r in report['runs'].values() if 'verdicts' in r['profiles']['424x400']]
    out = {}
    for c in D2+D3:
        ok = all(r['verdicts'][c]['pass_run'] for r in runs)
        e = dict(PASS=bool(ok and len(runs) == 2), per_run=[r['verdicts'][c]['pass_run'] for r in runs])
        if c in D2 and ok:
            e['default_candidate'] = all(r['verdicts'][c]['coverage_loss'] <= .05 for r in runs)
        out[c] = e
    out['C9_useful_ranking'] = bool(len(runs) == 2 and all(r['c9_sparsification_vs_texture']['ci95'][1] < 0 for r in runs))
    return out


if __name__ == '__main__':
    main()
