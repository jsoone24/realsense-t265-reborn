"""Boundary-aware post-filter for StereoDepth (v0.2 research item D2).

``BoundaryAwareStereoDepth`` keeps the unchanged ``StereoDepth`` matcher and only
invalidates pixels that are likely foreground fattening ("depth bleeding") next
to stereo depth discontinuities. It never fills, smooths or moves depth values.

Modes (pre-registered candidates, protocol sha256 0e700d60...c4ff):

- ``disc_band`` (C4): at every 4-neighbour stereo jump
  ``|d_p - d_q| >= max(2 px, 0.2*max(d_p, d_q))`` invalidate the first two pixels
  on the high-disparity (near) side.
- ``edge_snap`` (C5): walk up to four pixels into the high-disparity side; if a
  grey-image edge (Canny 25/75, L2) is met at offset j >= 1, invalidate the pixels
  between the jump and that edge.

Evidence (reports/depth-quality-v02.md, WSL x86 CPU, 424x400, OpenLORIS
office1-5/office1-7, one T265 unit, D435 as a reference with its own error): both
modes passed the pre-registered bleed criteria on both runs with < 0.6 % coverage
loss, but the effect is small (bleed rate about -0.02 for C4, -0.01 for C5). It is
not validated on Nano, live devices or other scenes.

``confidence`` (optional, off by default) is a heuristic per-pixel ranking score
in [0, 1] (texture x LR consistency x distance to a stereo jump). It ranked bad
pixels slightly better than texture alone in that evaluation; it is NOT a
calibrated probability or covariance.
"""
from dataclasses import dataclass
import time
import numpy as np
from .depth import DepthResult, StereoDepth

MODES = ('disc_band', 'edge_snap')
CANNY_THRESHOLDS = (25, 75)


@dataclass
class QualityDepthResult(DepthResult):
    removed: np.ndarray | None = None  # pixels valid in StereoDepth but invalidated by the boundary filter
    confidence: np.ndarray | None = None  # heuristic ranking score in [0, 1]; 0 where invalid


def stereo_jumps(disparity, valid):
    """4-neighbour stereo jumps; yields (y, x, step_y, step_x): high pixel and the step into the high side."""
    d = np.asarray(disparity, np.float32)
    v = np.asarray(valid, bool)
    out = []
    for axis in (1, 0):
        if axis == 1:
            a, b, va, vb = d[:, :-1], d[:, 1:], v[:, :-1], v[:, 1:]
        else:
            a, b, va, vb = d[:-1], d[1:], v[:-1], v[1:]
        jump = va & vb & (np.abs(a-b) >= np.maximum(2.0, 0.2*np.maximum(a, b)))
        ya, xa = np.nonzero(jump & (a > b))
        yb, xb = np.nonzero(jump & (b > a))
        if axis == 1:
            out += [(ya, xa, 0, -1), (yb, xb+1, 0, 1)]
        else:
            out += [(ya, xa, -1, 0), (yb+1, xb, 1, 0)]
    return out


def boundary_filter(disparity, valid, mode='disc_band', grey_edges=None):
    """Return a new valid mask; only removes pixels. ``grey_edges`` is required for edge_snap."""
    if mode not in MODES:
        raise ValueError('Unknown boundary mode')
    if mode == 'edge_snap' and grey_edges is None:
        raise ValueError('edge_snap needs a grey edge mask')
    v = np.asarray(valid, bool)
    out = v.copy()
    h, w = v.shape
    steps = 2 if mode == 'disc_band' else 4
    for y, x, sy, sx in stereo_jumps(disparity, v):
        if not len(y):
            continue
        if mode == 'disc_band':
            stop = np.full(len(y), steps)
        else:
            stop = np.full(len(y), -1)
            for j in range(steps):
                yy, xx = y+sy*j, x+sx*j
                ok = (yy >= 0) & (yy < h) & (xx >= 0) & (xx < w)
                hit = np.zeros(len(y), bool)
                hit[ok] = grey_edges[yy[ok], xx[ok]]
                stop[(stop < 0) & hit] = j
        for j in range(steps):
            sel = stop > j
            yy, xx = y[sel]+sy*j, x[sel]+sx*j
            ok = (yy >= 0) & (yy < h) & (xx >= 0) & (xx < w)
            out[yy[ok], xx[ok]] = False
    return out


def texture_strength(image, window=5):
    import cv2
    g = image.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)/8
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)/8
    return cv2.blur(np.sqrt(gx*gx+gy*gy), (window, window))


class BoundaryAwareStereoDepth:
    """Drop-in ``compute(frame) -> DepthResult`` backend: StereoDepth + boundary filter."""

    def __init__(self, calibration, mode='disc_band', with_confidence=False, **stereo_kwargs):
        if mode not in MODES:
            raise ValueError('Unknown boundary mode')
        self.base = StereoDepth(calibration, **stereo_kwargs)
        self.mode, self.with_confidence = mode, bool(with_confidence)
        self.backend = self.base.backend+'+boundary-'+mode
        for name in ('c', 'K', 'R1', 'baseline', 'offset', 'maps', 'roi', 'max_depth', 'disparities', 'lr_check'):
            setattr(self, name, getattr(self.base, name))

    def compute(self, frame):
        import cv2
        r = self.base.compute(frame)
        begin = time.perf_counter()
        grey = None
        if self.mode == 'edge_snap':
            grey = cv2.Canny(r.left, *CANNY_THRESHOLDS, apertureSize=3, L2gradient=True) > 0
        valid = boundary_filter(r.disparity, r.valid, self.mode, grey)
        depth = r.depth.copy()
        depth[~valid] = np.nan
        confidence = None
        if self.with_confidence:
            confidence = self._confidence(r, valid)
        timing = dict(r.timing_ms, boundary=(time.perf_counter()-begin)*1000)
        return QualityDepthResult(r.left, r.right, r.disparity, depth, valid, r.K, r.R_rect_left, r.baseline_m,
                                  self.backend, timing, removed=r.valid & ~valid, confidence=confidence)

    def _confidence(self, r, valid):
        import cv2
        d = r.disparity
        dr = self.base.right_matcher.compute(r.right, r.left).astype(np.float32)/16
        y, x = np.indices(d.shape)
        xc = np.clip(np.rint(x-d).astype(np.int32), 0, d.shape[1]-1)
        drx = dr[y, xc]
        resid = np.where(drx > -self.base.disparities, np.abs(d+drx), 9.)
        high = np.zeros(d.shape, bool)
        for yy, xx, _, _ in stereo_jumps(d, r.valid):
            high[yy, xx] = True
        dist = cv2.distanceTransform((~high).astype(np.uint8), cv2.DIST_L2, 5)
        c = (np.clip(texture_strength(r.left)/16, 0, 1)*np.clip(1-resid/1.5, 0, 1)*np.clip(dist/3, 0, 1)).astype(np.float32)
        c[~valid] = 0
        return c
