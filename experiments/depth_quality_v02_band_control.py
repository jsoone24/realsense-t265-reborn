#!/usr/bin/env python3
"""EXPLORATORY (not pre-registered, not used for claims): band-local random control for C4/C5.

Question: is the C4/C5 bleed reduction explained merely by removing pixels next to
stereo depth jumps, regardless of side? Control: remove the same per-frame number
of valid pixels uniformly at random from the 2-px band on BOTH sides of every
stereo jump (high side offsets 0,1 and low side offsets 0,1), 5 fixed seeds.
Uses the frozen evaluator of depth_quality_v02.py unchanged.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('dq', ROOT/'experiments'/'depth_quality_v02.py')
Q = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(Q)


def both_side_band(d, valid, steps=2):
    band = np.zeros(d.shape, bool)
    H, W = d.shape
    for y, x, sy, sx in Q.jump_pairs(d, valid):
        for j in range(steps):
            for yy, xx in ((y+sy*j, x+sx*j), (y-sy*(j+1), x-sx*(j+1))):
                ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
                band[yy[ok], xx[ok]] = True
    return band & valid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reference', action='append', required=True)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    out = a.output.resolve()
    if not out.is_relative_to(ROOT/'private'):
        raise ValueError('private only')
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(1)
    report = dict(status='EXPLORATORY_NOT_FOR_CLAIMS', runs={})
    for spec in a.reference:
        name, path = spec.split('=', 1)
        run = Q.load_run(path)
        acc = {k: np.zeros(2) for k in ('base', 'C4', 'C5')}
        ctl = {k: np.zeros((5, 2)) for k in ('C4', 'C5')}
        for i, (stereo, sample, depth, ref, motion) in enumerate(Q.frames(run, 424, 400)):
            geo = Q.Geometry(stereo)
            ctx = Q.frame_context(stereo, geo, depth, ref)
            d, v = depth.disparity, depth.valid
            masks = dict(base=v, C4=Q.walk_invalidate(v, d, 2), C5=Q.walk_invalidate(v, d, 4, ctx['grey']))
            band = both_side_band(d, v)
            idx = np.flatnonzero(band)
            for k, m in masks.items():
                e = Q.evaluate(d, m, ctx, 0.)
                acc[k] += [e['bled_k'].sum(), e['VB_k'].sum()]
                if k == 'base':
                    continue
                n = int(v.sum()-m.sum())
                for s in range(5):
                    rng = np.random.default_rng(Q.SEED+1000*s+i)
                    drop = rng.choice(idx, size=min(n, len(idx)), replace=False)
                    mm = v.copy().ravel()
                    mm[drop] = False
                    e2 = Q.evaluate(d, mm.reshape(v.shape), ctx, 0.)
                    ctl[k][s] += [e2['bled_k'].sum(), e2['VB_k'].sum()]
        report['runs'][name] = dict(
            bleed_rate={k: float(x[0]/x[1]) for k, x in acc.items()},
            band_random_control_bleed_rate={k: [float(r[0]/r[1]) for r in x] for k, x in ctl.items()})
        print(name, json.dumps(report['runs'][name]))
    out.write_text(json.dumps(report, indent=1)+'\n')


if __name__ == '__main__':
    main()
