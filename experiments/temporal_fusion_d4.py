#!/usr/bin/env python3
"""v0.2 D4: k-of-N temporal confirmation/fusion of stereo depth vs the D435 reference.

Protocol: private/map-quality/protocol.json (pre-registered; hash in the result).
Firmware pose is used only to align earlier depth maps with the current frame.
OptiTrack is used only to motion-compensate the D435 reference (as in R1).
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from map_quality_common import ROOT, Run, robust_sigma, digest, source_hashes  # noqa: E402
from t265_reborn.geometry import cloud, rasterize_depth, transform, world_rectified  # noqa: E402
from t265_reborn.map_quality import HistoryEntry, depth_tolerance, reproject, temporal_confirm  # noqa: E402
from depth_accuracy_strata import edge_map  # noqa: E402

CANDIDATES = {'T1': dict(n=4, k=2, mode='current'), 'T2': dict(n=4, k=2, mode='median'),
              'T3': dict(n=2, k=1, mode='median')}
BINS = ((1., 2.), (2., 3.))
DESCRIPTIVE_BINS = ((.4, 1.), (1., 2.), (2., 3.), (3., 4.))
HIST_EDGES = np.arange(0, 5.001, .001)


def reference_view(run, sample, R1, K):
    poses, ok = run.gt_base([sample.left_t, sample.depth_t])
    if not ok.all():
        return None
    rect = np.eye(4); rect[:3, :3] = R1
    corrected = rect@np.linalg.inv(run.base_left)@np.linalg.inv(poses[0])@poses[1]@run.base_depth
    ref = rasterize_depth(transform(cloud(sample.z, sample.K), corrected), K, (run.cal.height, run.cal.width), 8.)
    edge = edge_map(ref)
    ref = np.where((ref >= .4) & (ref <= 4.), ref, np.nan)
    return ref, edge


def per_target_noise(err, zref):
    vals = []
    for lo, hi in BINS:
        m = (zref >= lo) & (zref < hi)
        if m.sum() >= 200:
            vals.append(robust_sigma(err[m]))
    return float(np.mean(vals)) if vals else None


def evaluate_run(name, out_dir):
    run = Run(name)
    cv2.setNumThreads(1)
    R1, K, B = run.stereo.R1, run.stereo.K, run.stereo.baseline
    cache = {}

    def get(fn):
        if fn not in cache:
            pose = run.firmware_pose(run.stamp(fn))
            frame, d = run.depth(fn, pose)
            twc = world_rectified(pose, run.cal_fw, R1) if pose is not None else None
            cache[fn] = (d, HistoryEntry(d.depth, twc if twc is not None else np.eye(4),
                                         pose.confidence if pose else 0, pose.epoch if pose else -1,
                                         frame.timestamp_s), pose is not None)
        return cache[fn]

    rows = []
    for sample in run.reference_samples():
        f = sample.frame_number
        needed = [f-2*i for i in range(0, 5)]+[f+2]
        if min(needed) < run.frame_numbers[0] or max(needed) > run.frame_numbers[-1]:
            rows.append(dict(sample=sample.sample, excluded='history/held-out frame outside capture')); continue
        rv = reference_view(run, sample, R1, K)
        if rv is None:
            rows.append(dict(sample=sample.sample, excluded='OptiTrack bracket')); continue
        ref, edge = rv
        d0, cur, ok = get(f)
        if not ok:
            rows.append(dict(sample=sample.sample, excluded='no firmware pose for target')); continue
        z0 = d0.depth
        support = np.isfinite(ref)
        t0valid = np.isfinite(z0) & support
        err0 = z0-ref
        next_d, next_e, next_ok = get(f+2)
        row = dict(sample=sample.sample, frame=f, ref_pixels=int(support.sum()), t0_valid=int(t0valid.sum()),
                   t0_gross=int((np.abs(err0[t0valid]) > .25*ref[t0valid]).sum()),
                   t0_median_abs_all=float(np.median(np.abs(err0[t0valid]))) if t0valid.any() else None,
                   pose_confidence=cur.confidence, candidates={})
        hist_entries = [get(f-2*i)[1] for i in range(1, 5)]
        for cname, cfg in CANDIDATES.items():
            fused, info = temporal_confirm(cur, hist_entries[:cfg['n']], K, B, k=cfg['k'], mode=cfg['mode'])
            sc = np.isfinite(fused) & support
            e0, ec, zr = err0[sc], (fused-ref)[sc], ref[sc]
            ed = edge[sc]
            c = dict(info=info, sc=int(sc.sum()), retention=float(sc.sum()/max(t0valid.sum(), 1)),
                     noise_t0=per_target_noise(e0, zr), noise_c=per_target_noise(ec, zr),
                     gross_t0_sc=int((np.abs(e0) > .25*zr).sum()), gross_c=int((np.abs(ec) > .25*zr).sum()),
                     hist_abs_t0=np.histogram(np.abs(e0), HIST_EDGES)[0].astype(np.int32),
                     hist_abs_c=np.histogram(np.abs(ec), HIST_EDGES)[0].astype(np.int32),
                     signed_t0=float(np.median(e0)) if len(e0) else None,
                     signed_c=float(np.median(ec)) if len(ec) else None)
            strata = {}
            for label, m in (('edge', ed), ('non_edge', ~ed)):
                strata[label] = dict(n=int(m.sum()), t0_valid=int((t0valid & (edge if label == 'edge' else ~edge)).sum()),
                                     signed_t0=float(np.median(e0[m])) if m.any() else None,
                                     signed_c=float(np.median(ec[m])) if m.any() else None,
                                     abs_t0=float(np.median(np.abs(e0[m]))) if m.any() else None,
                                     abs_c=float(np.median(np.abs(ec[m]))) if m.any() else None,
                                     gross_t0=int((np.abs(e0[m]) > .25*zr[m]).sum()),
                                     gross_c=int((np.abs(ec[m]) > .25*zr[m]).sum()))
            c['strata'] = strata
            bins = {}
            for lo, hi in DESCRIPTIVE_BINS:
                m = (zr >= lo) & (zr < hi)
                bins[f'{lo:g}-{hi:g}'] = dict(n=int(m.sum()), sigma_t0=robust_sigma(e0[m]), sigma_c=robust_sigma(ec[m]),
                                              signed_t0=float(np.median(e0[m])) if m.any() else None,
                                              signed_c=float(np.median(ec[m])) if m.any() else None)
            c['bins'] = bins
            # SECONDARY held-out frame agreement: warp to f+2 (never used for fusion)
            if next_ok:
                T = np.linalg.inv(next_e.T_world_rect)@cur.T_world_rect
                wc, w0 = reproject(fused, K, T), reproject(z0, K, T)
                zn = next_d.depth
                tau = depth_tolerance(np.nan_to_num(zn), K[0, 0], B)
                both_c = np.isfinite(wc) & np.isfinite(zn)
                both_0 = np.isfinite(w0) & np.isfinite(zn) & np.isfinite(wc)
                c['heldout_agree_c'] = float((np.abs(wc-zn)[both_c] <= tau[both_c]).mean()) if both_c.any() else None
                c['heldout_agree_t0_matched'] = float((np.abs(w0-zn)[both_0] <= tau[both_0]).mean()) if both_0.any() else None
                both_a = np.isfinite(w0) & np.isfinite(zn)
                c['heldout_agree_t0_all'] = float((np.abs(w0-zn)[both_a] <= tau[both_a]).mean()) if both_a.any() else None
            row['candidates'][cname] = c
        rows.append(row)
        for fn in list(cache):
            if fn < f-8:
                del cache[fn]
    np.savez_compressed(out_dir/f'{name}-histograms.npz', **{
        f"{r['sample']}-{c}-{k}": r['candidates'][c][k] for r in rows if 'candidates' in r
        for c in r['candidates'] for k in ('hist_abs_t0', 'hist_abs_c')})
    return run, rows


def hist_median(h):
    c = np.cumsum(h)
    if c[-1] == 0:
        return float('nan')
    return float(HIST_EDGES[np.searchsorted(c, c[-1]/2)]+.0005)


def summarize(rows, rng_seed=20261004, resamples=2000):
    rows = [r for r in rows if 'candidates' in r]
    n = len(rows)
    rng = np.random.default_rng(rng_seed)
    idx = rng.integers(0, n, (resamples, n))
    out = {'targets': n}
    t0_valid = np.array([r['t0_valid'] for r in rows]); t0_gross = np.array([r['t0_gross'] for r in rows])
    ref_px = np.array([r['ref_pixels'] for r in rows])
    out['t0_coverage'] = float(t0_valid.sum()/ref_px.sum())
    for cname in CANDIDATES:
        cs = [r['candidates'][cname] for r in rows]
        sc = np.array([c['sc'] for c in cs])
        g0 = np.array([c['gross_t0_sc'] for c in cs]); gc = np.array([c['gross_c'] for c in cs])
        n0 = np.array([np.nan if c['noise_t0'] is None else c['noise_t0'] for c in cs])
        nc = np.array([np.nan if c['noise_c'] is None else c['noise_c'] for c in cs])
        h0 = np.stack([c['hist_abs_t0'] for c in cs]); hc = np.stack([c['hist_abs_c'] for c in cs])
        noise_ratio = lambda ix: np.nanmean(nc[ix])/np.nanmean(n0[ix])
        gross_ratio = lambda ix: (gc[ix].sum()/sc[ix].sum())/(t0_gross[ix].sum()/t0_valid[ix].sum())
        selection_ratio = lambda ix: (g0[ix].sum()/sc[ix].sum())/(t0_gross[ix].sum()/t0_valid[ix].sum())
        mabs_diff = lambda ix: hist_median(hc[ix].sum(0))-hist_median(h0[ix].sum(0))
        all_ix = np.arange(n)
        boot = lambda fn: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if (v := np.array([fn(i) for i in idx])).size else None
        fused = [c['info'].get('fused') for c in cs]
        info_keys = ('confirmed_fraction', 'inconsistent_fraction', 'inconsistent_history_nearer_fraction',
                     'inconsistent_history_farther_fraction', 'unconfirmed_fraction')
        rejected = {k: int(sum(c['info']['rejected'][k] for c in cs)) for k in cs[0]['info']['rejected']}
        runtimes = np.array([c['info']['runtime_ms'] for c in cs])
        edge = {lab: {k: (float(np.nanmedian([c['strata'][lab][k] for c in cs if c['strata'][lab][k] is not None]))
                          if k.startswith(('signed', 'abs')) else int(sum(c['strata'][lab][k] for c in cs)))
                      for k in cs[0]['strata'][lab]} for lab in ('edge', 'non_edge')}
        bins = {b: {'n': int(sum(c['bins'][b]['n'] for c in cs)),
                    'sigma_t0_median_over_targets': float(np.nanmedian([c['bins'][b]['sigma_t0'] for c in cs])),
                    'sigma_c_median_over_targets': float(np.nanmedian([c['bins'][b]['sigma_c'] for c in cs])),
                    'signed_t0_median_over_targets': float(np.nanmedian([np.nan if c['bins'][b]['signed_t0'] is None else c['bins'][b]['signed_t0'] for c in cs])),
                    'signed_c_median_over_targets': float(np.nanmedian([np.nan if c['bins'][b]['signed_c'] is None else c['bins'][b]['signed_c'] for c in cs]))}
                for b in cs[0]['bins']}
        ho = {k: float(np.nanmean([np.nan if c.get(k) is None else c[k] for c in cs]))
              for k in ('heldout_agree_c', 'heldout_agree_t0_matched', 'heldout_agree_t0_all')}
        out[cname] = dict(
            config=CANDIDATES[cname], fused_targets=int(sum(bool(x) for x in fused)),
            fallback_reasons=sorted({c['info']['reason'] for c in cs if not c['info'].get('fused')}),
            retention=float(sc.sum()/t0_valid.sum()), coverage=float(sc.sum()/ref_px.sum()),
            noise_t0_sc=float(np.nanmean(n0)), noise_c_sc=float(np.nanmean(nc)),
            noise_ratio=float(noise_ratio(all_ix)), noise_ratio_ci=boot(noise_ratio),
            gross_rate_t0_all=float(t0_gross.sum()/t0_valid.sum()), gross_rate_t0_sc=float(g0.sum()/sc.sum()),
            gross_rate_c=float(gc.sum()/sc.sum()), gross_ratio=float(gross_ratio(all_ix)), gross_ratio_ci=boot(gross_ratio),
            selection_ratio=float(selection_ratio(all_ix)),
            median_abs_t0_sc=hist_median(h0.sum(0)), median_abs_c=hist_median(hc.sum(0)),
            median_abs_diff=float(mabs_diff(all_ix)), median_abs_diff_ci=boot(mabs_diff),
            median_signed_t0_sc_over_targets=float(np.nanmedian([c['signed_t0'] for c in cs if c['signed_t0'] is not None])),
            median_signed_c_over_targets=float(np.nanmedian([c['signed_c'] for c in cs if c['signed_c'] is not None])),
            pixel_classes={k: float(np.mean([c['info'][k] for c in cs if k in c['info']])) for k in info_keys
                           if any(k in c['info'] for c in cs)},
            history_rejected=rejected, runtime_ms_median=float(np.median(runtimes)),
            runtime_ms_p95=float(np.percentile(runtimes, 95)), edge_strata=edge, distance_bins=bins, heldout_frame=ho)
    return out


def verdicts(summary, dev):
    v = {}
    for c in ('T2', 'T3'):
        s, d = summary[c], dev[c]
        v[c] = dict(noise_ratio_ok=s['noise_ratio'] <= .90 and s['noise_ratio_ci'][1] < 1.,
                    median_abs_ok=s['median_abs_diff_ci'][1] <= .010, retention_ok=s['retention'] >= .50,
                    runtime_ok=s['runtime_ms_median'] <= 25., consistency_ok=d['noise_ratio'] < 1.)
        v[c]['PASS'] = all(v[c].values())
    s, d = summary['T1'], dev['T1']
    v['T1'] = dict(gross_ratio_ok=s['gross_ratio'] <= .80 and s['gross_ratio_ci'][1] < 1.,
                   retention_ok=s['retention'] >= .70, runtime_ok=s['runtime_ms_median'] <= 25.,
                   consistency_ok=d['gross_ratio'] < 1.)
    v['T1']['PASS'] = all(v['T1'].values())
    return v


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--protocol', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    a.output.resolve().relative_to(ROOT/'private')
    a.output.mkdir(parents=True, exist_ok=False)
    begin = time.monotonic()
    result = dict(status='D4_EXECUTED', protocol_sha256=digest(a.protocol.read_bytes()),
                  scope='WSL x86 CPU; OpenLORIS office fisheye + new physical T265 firmware pose; D435 is a reference, not truth',
                  backend='opencv-sgbm-cpu/native-depth-cpu + numpy temporal confirmation (CPU)', runs={})
    for name in ('office1-5', 'office1-7'):
        run, rows = evaluate_run(name, a.output)
        result['runs'][name] = dict(summary=summarize(rows), input_hashes=run.input_hashes,
                                    excluded=[r for r in rows if 'excluded' in r])
        clean = [{k: v for k, v in r.items() if k != 'candidates'} | ({'candidates': {
            c: {k: v for k, v in d.items() if not k.startswith('hist_')} for c, d in r['candidates'].items()}}
            if 'candidates' in r else {}) for r in rows]
        (a.output/f'{name}-rows.json').write_text(json.dumps(clean, indent=1, default=float)+'\n')
    result['verdicts_heldout_office1-7'] = verdicts(result['runs']['office1-7']['summary'], result['runs']['office1-5']['summary'])
    result['elapsed_s'] = time.monotonic()-begin
    result['sources'] = source_hashes('experiments/temporal_fusion_d4.py', 'experiments/map_quality_common.py',
                                      'src/t265_reborn/map_quality.py', 'src/t265_reborn/depth.py', 'src/t265_reborn/geometry.py')
    result['numpy'], result['opencv'] = np.__version__, cv2.__version__
    (a.output/'result.json').write_text(json.dumps(result, indent=2, default=float)+'\n')
    print(json.dumps(result['verdicts_heldout_office1-7']))


if __name__ == '__main__':
    main()
