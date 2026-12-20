#!/usr/bin/env python3
"""v0.2 D8: OctoMap insertion policies vs an independent D435+OptiTrack reference map.

Protocol: private/map-quality/protocol.json (pre-registered; hash in the result).
T265 maps use firmware pose (alignment transform only). The reference map uses
D435 depth + OptiTrack + published tf_static extrinsics. Firmware world is
aligned to the mocap world by an SE(3) fitted on camera trajectories only.
Rows labelled DIAGNOSTIC-ORACLE-POSE use OptiTrack poses and are never candidates.
"""
import argparse
from dataclasses import replace
import itertools
import json
from pathlib import Path
import sys
import time

import numpy as np
import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from map_quality_common import ROOT, Run, digest, source_hashes  # noqa: E402
from t265_reborn.geometry import world_rectified  # noqa: E402
from t265_reborn.mapping import OctomapMapper  # noqa: E402
from t265_reborn.map_quality import PolicyMapper  # noqa: E402

RES = .08
LIVE = dict(resolution=RES, max_nodes=2000000, max_points=2048)
POLICIES = {
    'M0': lambda: OctomapMapper(max_range=4., **LIVE),
    'M1': lambda: PolicyMapper(('confidence',), max_range=4., **LIVE),
    'M2': lambda: PolicyMapper(('voxel-confirm',), max_range=4., **LIVE),
    'M3': lambda: PolicyMapper((), max_range=2., **LIVE),
    'M4': lambda: PolicyMapper(('confidence', 'voxel-confirm'), max_range=4., **LIVE),
    'M5': lambda: PolicyMapper(('temporal-confirm',), max_range=4., **LIVE),
}
SNAPSHOT_EVERY = 25
TAUS = (.16, .32)
HALO = .48


def keys3(idx):
    idx = idx.astype(np.int64)+(1 << 20)
    return (idx[:, 0] << 42) | (idx[:, 1] << 21) | idx[:, 2]


def fit_alignment(F, G):
    """SE(3) T_g_f from paired camera poses (trajectory only; map content unused)."""
    M = sum(g[:3, :3]@f[:3, :3].T for f, g in zip(F, G))
    u, _, vt = np.linalg.svd(M)
    R = u@np.diag([1, 1, np.linalg.det(u@vt)])@vt
    pf = np.array([f[:3, 3] for f in F]); pg = np.array([g[:3, 3] for g in G])
    t = (pg-pf@R.T).mean(0)
    T = np.eye(4); T[:3, :3] = R; T[:3, 3] = t
    res = np.linalg.norm(pf@R.T+t-pg, axis=1)
    rot = [np.degrees(np.arccos(np.clip((np.trace((R@f[:3, :3]).T@g[:3, :3])-1)/2, -1, 1))) for f, g in zip(F, G)]
    return T, dict(position_rmse_m=float(np.sqrt(np.mean(res**2))), position_max_m=float(res.max()),
                   position_final_m=float(res[-1]), rotation_median_deg=float(np.median(rot)),
                   rotation_max_deg=float(np.max(rot)), poses=len(F))


class Grid:
    def __init__(self, lo, hi):
        self.lo = np.floor(lo/RES).astype(int)-8
        self.shape = tuple((np.floor(hi/RES).astype(int)+8-self.lo+1).tolist())

    def cells(self, pts):
        return np.floor(pts/RES).astype(int)-self.lo

    def dense(self, pts):
        g = np.zeros(self.shape, bool)
        c = self.cells(pts)
        g[c[:, 0], c[:, 1], c[:, 2]] = True
        return g

    def center(self, cells):
        return (cells+self.lo+.5)*RES


def distance_grid(occ, radius_cells):
    """Min centre distance (m) to an occupied cell, capped at radius; brute-force shifts (no scipy)."""
    dist = np.full(occ.shape, np.inf, np.float32)
    r = radius_cells
    offs = sorted(((dx, dy, dz) for dx, dy, dz in itertools.product(range(-r, r+1), repeat=3)
                   if dx*dx+dy*dy+dz*dz <= r*r), key=lambda o: o[0]**2+o[1]**2+o[2]**2)
    for dx, dy, dz in offs:
        d = np.float32(RES*np.sqrt(dx*dx+dy*dy+dz*dz))
        src = occ[max(0, -dx):occ.shape[0]-max(0, dx), max(0, -dy):occ.shape[1]-max(0, dy), max(0, -dz):occ.shape[2]-max(0, dz)]
        dst = dist[max(0, dx):occ.shape[0]-max(0, -dx), max(0, dy):occ.shape[1]-max(0, -dy), max(0, dz):occ.shape[2]-max(0, -dz)]
        np.minimum(dst, np.where(src, d, np.inf), out=dst)
    return dist


def lookup(grid_arr, cells):
    return grid_arr[cells[:, 0], cells[:, 1], cells[:, 2]]


def reference_map(run):
    samples = run.reference_samples()
    occupied, frames = [], []
    for s in samples:
        mats, ok = run.gt_base([s.depth_t])
        if not ok[0]:
            continue
        Tw = mats[0]@run.base_depth
        v, u = np.nonzero((s.z >= .3) & (s.z <= 4.))
        z = s.z[v, u]
        pc = np.column_stack(((u-s.K[0, 2])*z/s.K[0, 0], (v-s.K[1, 2])*z/s.K[1, 1], z))
        pw = pc@Tw[:3, :3].T+Tw[:3, 3]
        idx = np.floor(pw/RES).astype(np.int64)
        k, cnt = np.unique(keys3(idx), return_counts=True)
        keep = k[cnt >= 3]
        occupied.append(keep)
        frames.append(dict(T=Tw, K=s.K, z=s.z, t=s.depth_t))
    keys = np.unique(np.concatenate(occupied))
    off = 1 << 20
    idx = np.column_stack(((keys >> 42) & ((1 << 21)-1), (keys >> 21) & ((1 << 21)-1), keys & ((1 << 21)-1)))-off
    return (idx+.5)*RES, frames


def reference_free(points, frames, tau):
    free = np.zeros(len(points), bool)
    for f in frames:
        Ti = np.linalg.inv(f['T'])
        pc = points@Ti[:3, :3].T+Ti[:3, 3]
        z = pc[:, 2]
        ok = z > .05
        u = np.full(len(points), -1); v = np.full(len(points), -1)
        u[ok] = np.floor(pc[ok, 0]*f['K'][0, 0]/z[ok]+f['K'][0, 2]+.5)
        v[ok] = np.floor(pc[ok, 1]*f['K'][1, 1]/z[ok]+f['K'][1, 2]+.5)
        h, w = f['z'].shape
        ok &= (u >= 0) & (u < w) & (v >= 0) & (v < h)
        zr = np.full(len(points), np.nan); zr[ok] = f['z'][v[ok], u[ok]]
        ok &= (zr >= .3) & (zr <= 4.)
        free |= ok & (z < zr-tau)
    return free


def covered(points, cam_poses, K, shape, max_range=4.):
    cov = np.zeros(len(points), bool)
    h, w = shape
    for T in cam_poses:
        Ti = np.linalg.inv(T)
        pc = points@Ti[:3, :3].T+Ti[:3, 3]
        z = pc[:, 2]
        ok = (z > .05) & (np.linalg.norm(pc, axis=1) <= max_range)
        u = pc[:, 0]*K[0, 0]/np.where(ok, z, 1)+K[0, 2]
        v = pc[:, 1]*K[1, 1]/np.where(ok, z, 1)+K[1, 2]
        cov |= ok & (u >= -.5) & (u < w-.5) & (v >= -.5) & (v < h-.5)
    return cov


def normals(ref_cells, ref_dense):
    r = 3
    offs = [o for o in itertools.product(range(-r, r+1), repeat=3) if 0 < o[0]**2+o[1]**2+o[2]**2 <= r*r]
    n = len(ref_cells)
    cnt = np.zeros(n); s1 = np.zeros((n, 3)); s2 = np.zeros((n, 3, 3))
    shape = np.array(ref_dense.shape)
    for o in offs:
        c = ref_cells+np.array(o)
        inside = np.all((c >= 0) & (c < shape), axis=1)
        hit = np.zeros(n, bool); hit[inside] = lookup(ref_dense, c[inside])
        oo = np.array(o, float)*RES
        cnt += hit; s1 += hit[:, None]*oo; s2 += hit[:, None, None]*np.outer(oo, oo)
    good = cnt >= 6
    mean = s1/np.maximum(cnt, 1)[:, None]
    cov = s2/np.maximum(cnt, 1)[:, None, None]-mean[:, :, None]*mean[:, None, :]
    w, vec = np.linalg.eigh(cov)
    planar = good & (w[:, 0]/np.maximum(w.sum(1), 1e-12) < .10)
    return vec[:, :, 0], planar


def thickness(ref_centers, nrm, planar, occ_dense, grid):
    steps = np.arange(-.40, .4001, .04)
    shape = np.array(occ_dense.shape)
    prof = np.zeros((int(planar.sum()), len(steps)), bool)
    c0, n0 = ref_centers[planar], nrm[planar]
    for j, s in enumerate(steps):
        cells = grid.cells(c0+s*n0)
        inside = np.all((cells >= 0) & (cells < shape), axis=1)
        prof[inside, j] = lookup(occ_dense, cells[inside])
    hit = prof.any(1)
    first = np.argmax(prof, 1); last = len(steps)-1-np.argmax(prof[:, ::-1], 1)
    thick = (last-first)*.04+RES
    dup = np.zeros(len(prof), bool)
    for i in np.nonzero(hit)[0]:
        p = prof[i]; runs = 0; gap = 0; seen = False
        for x in p:
            if x:
                if not seen or gap >= 2:
                    runs += 1
                seen, gap = True, 0
            elif seen:
                gap += 1
        dup[i] = runs >= 2
    return dict(normals=int(planar.sum()), with_hit=int(hit.sum()),
                median_thickness_m=float(np.median(thick[hit])) if hit.any() else None,
                p90_thickness_m=float(np.percentile(thick[hit], 90)) if hit.any() else None,
                duplicate_fraction=float(dup[hit].mean()) if hit.any() else None)


MAX_FRAMES = None  # smoke-test only (pipeline check); full runs process every protocol frame


def run_maps(run, out_dir):
    cv2.setNumThreads(1)
    R1 = run.stereo.R1
    frames = [fn for fn in run.frame_numbers if run.stamp(fn) >= .75 and (fn-1) % 2 == 0][:MAX_FRAMES]
    mappers = {(p, src): f() for p, f in POLICIES.items() for src in ('fw', 'gt')}
    stats = {k: dict(ms=[], resets=0, epoch_resets=0, integrated=0, growth=[], removal=[], prev=None, union=None,
                     reasons={}) for k in mappers}
    F, G, processed, skipped = [], [], 0, {'no_firmware_pose': 0, 'no_optitrack': 0}
    depth_ms = []
    for i, fn in enumerate(frames):
        t = run.stamp(fn)
        fw = run.firmware_pose(t)
        if fw is None:
            skipped['no_firmware_pose'] += 1; continue
        gt = run.gt_pose(t)
        t0 = time.perf_counter()
        frame, depth = run.depth(fn, fw)
        depth_ms.append((time.perf_counter()-t0)*1000)
        processed += 1
        if gt is not None:
            F.append(world_rectified(fw, run.cal_fw, R1)); G.append(world_rectified(gt, run.cal_gt, R1))
        else:
            skipped['no_optitrack'] += 1
        for (p, src), m in mappers.items():
            if src == 'gt':
                if gt is None: continue
                fr, cal = replace(frame, pose=gt), run.cal_gt
            else:
                fr, cal = frame, run.cal_fw
            b = time.perf_counter()
            r = m.integrate(fr, depth, cal, max_pose_age_s=.015)
            st = stats[(p, src)]
            st['ms'].append((time.perf_counter()-b)*1000)
            st['resets'] += r.get('reason') == 'capacity-reset'
            st['epoch_resets'] += bool(r.get('epoch_reset'))
            st['integrated'] += bool(r.get('integrated'))
            st['reasons'][r.get('reason')] = st['reasons'].get(r.get('reason'), 0)+1
            st['last'] = r
        if processed % SNAPSHOT_EVERY == 0:
            snapshot(mappers, stats, processed)
    snapshot(mappers, stats, processed)
    finals = {k: np.asarray(m.occupied(100000), np.float64).reshape(-1, 3) for k, m in mappers.items()}
    return frames, processed, skipped, depth_ms, F, G, finals, stats


def snapshot(mappers, stats, processed):
    for k, m in mappers.items():
        occ = np.asarray(m.occupied(100000), np.float64).reshape(-1, 3)
        keys = np.unique(keys3(np.floor(occ/RES+1e-6)))
        st = stats[k]
        last = st.get('last', {})
        st['growth'].append(dict(processed=processed, occupied=int(len(keys)), nodes=last.get('nodes'),
                                 memory_bytes=last.get('memory_bytes')))
        if st['prev'] is not None and len(st['prev']):
            st['removal'].append(float(len(np.setdiff1d(st['prev'], keys, assume_unique=True))/len(st['prev'])))
        st['union'] = keys if st['union'] is None else np.union1d(st['union'], keys)
        st['prev'] = keys
        st['final_keys'] = keys


def evaluate(run, out_dir):
    frames, processed, skipped, depth_ms, F, G, finals, stats = run_maps(run, out_dir)
    T_gf, align = fit_alignment(F, G)
    ref_pts, ref_frames = reference_map(run)
    aligned = {}
    for (p, src), pts in finals.items():
        aligned[(p, src)] = pts@T_gf[:3, :3].T+T_gf[:3, 3] if src == 'fw' else pts
    allpts = np.vstack([ref_pts]+[a for a in aligned.values() if len(a)])
    grid = Grid(allpts.min(0), allpts.max(0))
    ref_dense = grid.dense(ref_pts)
    dist_ref = distance_grid(ref_dense, int(np.ceil(HALO/RES))+1)
    ref_cells = grid.cells(ref_pts)
    K, shape = run.stereo.K, (run.cal.height, run.cal.width)
    cov = covered(ref_pts, G, K, shape)
    nrm, planar = normals(ref_cells, ref_dense)
    blocks_ref = np.floor(ref_pts/1.).astype(int)
    out = {}
    per_block = {}
    for key, pts in aligned.items():
        p, src = key
        cells = grid.cells(pts)
        d = lookup(dist_ref, cells)
        occ_dense = grid.dense(pts) if len(pts) else np.zeros(grid.shape, bool)
        dist_t = distance_grid(occ_dense, int(np.ceil(max(TAUS)/RES))+1)
        dref_t = lookup(dist_t, ref_cells)
        st = stats[key]
        res = dict(occupied=int(len(pts)), capacity_resets=st['resets'], epoch_resets=st['epoch_resets'],
                   integrated=st['integrated'], reasons=st['reasons'],
                   integrate_ms_median=float(np.median(st['ms'])), integrate_ms_p95=float(np.percentile(st['ms'], 95)),
                   final_nodes=st.get('last', {}).get('nodes'), final_memory_bytes=st.get('last', {}).get('memory_bytes'),
                   growth=st['growth'], removal_rate_mean=float(np.mean(st['removal'])) if st['removal'] else None,
                   transient_fraction=float(1-len(np.intersect1d(st['union'], st['final_keys']))/max(len(st['union']), 1)),
                   thickness=thickness(ref_pts, nrm, planar, occ_dense, grid))
        blocks_t = np.floor(pts/1.).astype(int)
        for tau in TAUS:
            supported = d <= tau+1e-6
            free = reference_free(pts, ref_frames, tau) & ~supported
            denom = supported | free
            miss = cov & ~(dref_t <= tau+1e-6)
            res[f'tau{tau:g}'] = dict(
                supported=int(supported.sum()), false=int(free.sum()), unverifiable=int((~denom).sum()),
                false_occupied_rate=float(free.sum()/max(denom.sum(), 1)),
                false_halo=int((free & (d <= HALO)).sum()), false_floater=int((free & (d > HALO)).sum()),
                covered_reference=int(cov.sum()), missing=int(miss.sum()),
                missing_surface_rate=float(miss.sum()/max(cov.sum(), 1)))
            per_block[(key, tau)] = (block_counts(blocks_t, free, denom), block_counts(blocks_ref, miss, cov))
        out[f'{p}-{src}'] = res
    boot = bootstrap(per_block)
    return dict(frames_considered=len(frames), processed=processed, skipped=skipped,
                depth_ms_median=float(np.median(depth_ms)), alignment=align, T_mocap_firmware=T_gf.tolist(),
                reference=dict(occupied_voxels=int(len(ref_pts)), frames=len(ref_frames),
                               covered_by_t265=int(cov.sum()), planar_normals=int(planar.sum())),
                grid_shape=list(grid.shape), maps=out, bootstrap=boot)


def block_counts(blocks, num, den):
    d = {}
    for b, n, m in zip(map(tuple, blocks), num, den):
        if m:
            x = d.setdefault(b, [0, 0]); x[0] += int(n); x[1] += 1
    return d


def bootstrap(per_block, resamples=1000, seed=20261004):
    rng = np.random.default_rng(seed)
    out = {}
    for tau in TAUS:
        for src in ('fw', 'gt'):
            base_fo, base_ms = per_block[(('M0', src), tau)]
            for p in POLICIES:
                if p == 'M0':
                    continue
                fo, ms = per_block[((p, src), tau)]
                bfo = sorted(set(base_fo) | set(fo)); bms = sorted(set(base_ms) | set(ms))
                A = np.array([[base_fo.get(b, [0, 0])[0], base_fo.get(b, [0, 0])[1], fo.get(b, [0, 0])[0], fo.get(b, [0, 0])[1]] for b in bfo], float)
                Bm = np.array([[base_ms.get(b, [0, 0])[0], base_ms.get(b, [0, 0])[1], ms.get(b, [0, 0])[0], ms.get(b, [0, 0])[1]] for b in bms], float)
                ia = rng.integers(0, len(A), (resamples, len(A))); ib = rng.integers(0, len(Bm), (resamples, len(Bm)))
                sa = A[ia].sum(1); sb = Bm[ib].sum(1)
                ratio = (sa[:, 2]/np.maximum(sa[:, 3], 1))/np.maximum(sa[:, 0]/np.maximum(sa[:, 1], 1), 1e-12)
                diff = sb[:, 2]/np.maximum(sb[:, 3], 1)-sb[:, 0]/np.maximum(sb[:, 1], 1)
                pa = A.sum(0); pb = Bm.sum(0)
                out[f'{p}-{src}-tau{tau:g}'] = dict(
                    fo_ratio=float((pa[2]/max(pa[3], 1))/max(pa[0]/max(pa[1], 1), 1e-12)),
                    fo_ratio_ci=[float(np.percentile(ratio, 2.5)), float(np.percentile(ratio, 97.5))],
                    missing_diff=float(pb[2]/max(pb[3], 1)-pb[0]/max(pb[1], 1)),
                    missing_diff_ci=[float(np.percentile(diff, 2.5)), float(np.percentile(diff, 97.5))],
                    blocks_fo=len(A), blocks_missing=len(Bm))
    return out


def verdicts(heldout, dev):
    v = {}
    for p in POLICIES:
        if p == 'M0':
            continue
        b = heldout['bootstrap'][f'{p}-fw-tau0.16']; d = dev['bootstrap'][f'{p}-fw-tau0.16']
        m, m0 = heldout['maps'][f'{p}-fw'], heldout['maps']['M0-fw']
        x = dict(fo_ok=b['fo_ratio'] <= .80 and b['fo_ratio_ci'][1] < 1.,
                 missing_ok=b['missing_diff'] <= .05 and b['missing_diff_ci'][1] <= .08,
                 resets_ok=m['capacity_resets'] <= m0['capacity_resets'],
                 runtime_ok=m['integrate_ms_median']-m0['integrate_ms_median'] <= 10.,
                 consistency_ok=d['fo_ratio'] < 1. and d['missing_diff'] <= .05)
        x['PASS'] = all(x.values())
        v[p] = x
    passing = [p for p in v if v[p]['PASS']]
    rec = min(passing, key=lambda p: (heldout['bootstrap'][f'{p}-fw-tau0.16']['fo_ratio'],
                                      heldout['maps'][f'{p}-fw']['integrate_ms_median'])) if passing else None
    return v, rec


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--protocol', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--runs', nargs='+', default=['office1-5', 'office1-7'])
    ap.add_argument('--smoke-frames', type=int, default=None)
    a = ap.parse_args()
    global MAX_FRAMES
    MAX_FRAMES = a.smoke_frames
    a.output.resolve().relative_to(ROOT/'private')
    a.output.mkdir(parents=True, exist_ok=False)
    begin = time.monotonic()
    result = dict(status='D8_EXECUTED' if MAX_FRAMES is None else 'D8_SMOKE_ONLY', protocol_sha256=digest(a.protocol.read_bytes()),
                  scope='WSL x86 CPU; OpenLORIS office fisheye + new physical T265 firmware pose; D435+OptiTrack reference map (reference has its own error)',
                  backend='opencv-sgbm-cpu/native-depth-cpu + octomap-cpu (native LocalMap) + numpy pre-insertion policies', runs={})
    for name in a.runs:
        run = Run(name)
        r = evaluate(run, a.output)
        r['input_hashes'] = run.input_hashes
        result['runs'][name] = r
        (a.output/f'{name}.json').write_text(json.dumps(r, indent=1, default=float)+'\n')
    if {'office1-5', 'office1-7'} <= set(result['runs']):
        v, rec = verdicts(result['runs']['office1-7'], result['runs']['office1-5'])
        result['verdicts_heldout_office1-7'] = v; result['recommended_policy'] = rec
    result['elapsed_s'] = time.monotonic()-begin
    result['sources'] = source_hashes('experiments/octomap_quality_d8.py', 'experiments/map_quality_common.py',
                                      'src/t265_reborn/map_quality.py', 'src/t265_reborn/mapping.py', 'native/bindings.cpp')
    (a.output/'result.json').write_text(json.dumps(result, indent=2, default=float)+'\n')
    print(json.dumps({k: result.get(k) for k in ('verdicts_heldout_office1-7', 'recommended_policy', 'elapsed_s')}))


if __name__ == '__main__':
    main()
