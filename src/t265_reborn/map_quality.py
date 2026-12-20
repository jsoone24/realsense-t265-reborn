"""Pre-insertion depth policies for the existing OctoMap mapper (v0.2 D4/D8 research).

Nothing here estimates pose. Firmware pose is used only as the transform that
aligns earlier depth maps (or world voxels) with the current frame. Policies
only remove points before `LocalMap.integrate`; temporal fusion cannot remove
a bias common to all frames (for example a stereo calibration offset).
"""
from collections import deque
from dataclasses import replace
import time

import numpy as np

from .geometry import transform, world_rectified

WINDOW = 5


def depth_tolerance(z, focal_px, baseline_m, sigma_d_px=.30, floor_m=.05):
    """tau(Z) = max(floor, 2*Z^2*sigma_d/(f*B)), the a-priori agreement tolerance."""
    z = np.asarray(z, dtype=np.float32)
    return np.maximum(np.float32(floor_m), np.float32(2*sigma_d_px/(focal_px*baseline_m))*z*z)


_RAYS = {}


def _rays(K, shape):
    key = (shape, tuple(np.round(np.asarray(K, dtype=float).ravel(), 9)))
    if key not in _RAYS:
        v, u = np.indices(shape, dtype=np.float32)
        _RAYS.clear()
        _RAYS[key] = ((u-np.float32(K[0, 2]))/np.float32(K[0, 0]), (v-np.float32(K[1, 2]))/np.float32(K[1, 1]))
    return _RAYS[key]


def reproject(depth, K, T_cur_hist):
    """Warp a history Z-depth map into the current rectified camera (nearest-pixel z-buffer)."""
    height, width = depth.shape
    valid = np.isfinite(depth)
    rx, ry = _rays(K, depth.shape)
    z = depth[valid].astype(np.float32)
    x, y = rx[valid]*z, ry[valid]*z
    T = np.asarray(T_cur_hist, dtype=np.float32)
    zc = T[2, 0]*x+T[2, 1]*y+T[2, 2]*z+T[2, 3]
    xc = T[0, 0]*x+T[0, 1]*y+T[0, 2]*z+T[0, 3]
    yc = T[1, 0]*x+T[1, 1]*y+T[1, 2]*z+T[1, 3]
    keep = zc > 1e-3
    zc, xc, yc = zc[keep], xc[keep], yc[keep]
    u = np.floor(xc*(np.float32(K[0, 0])/zc)+np.float32(K[0, 2]+.5)).astype(np.int64)
    w = np.floor(yc*(np.float32(K[1, 1])/zc)+np.float32(K[1, 2]+.5)).astype(np.int64)
    inside = (u >= 0) & (u < width) & (w >= 0) & (w < height)
    out = np.full(height*width, np.inf, dtype=np.float32)
    np.minimum.at(out, w[inside]*width+u[inside], zc[inside])
    out[np.isinf(out)] = np.nan
    return out.reshape(depth.shape)


class HistoryEntry:
    __slots__ = ('depth', 'T_world_rect', 'confidence', 'epoch', 'timestamp_s')

    def __init__(self, depth, T_world_rect, confidence, epoch, timestamp_s):
        self.depth, self.T_world_rect = depth, np.asarray(T_world_rect, dtype=float)
        self.confidence, self.epoch, self.timestamp_s = confidence, epoch, timestamp_s


def temporal_confirm(current, history, K, baseline_m, k=2, mode='current', min_confidence=2,
                     min_overlap=.10, min_agree=.50, sigma_d_px=.30, floor_m=.05):
    """k-of-N temporal confirmation of the current depth map (D4 protocol).

    `current` and every history item are HistoryEntry. Returns (depth, info).
    Rejected pixels are NaN. If fewer than k history frames survive the
    frame-level rejection rules, the single-frame depth is returned with
    info['fused'] False (counted fallback, never silently fused).
    """
    begin = time.perf_counter()
    z = current.depth
    valid = np.isfinite(z)
    info = {'fused': False, 'history_offered': len(history), 'history_used': 0,
            'rejected': {'confidence': 0, 'epoch': 0, 'overlap': 0, 'disagreement': 0}}
    if current.confidence is not None and current.confidence < min_confidence:
        info.update(reason='fallback-low-confidence', runtime_ms=(time.perf_counter()-begin)*1000)
        return z.copy(), info
    tau = depth_tolerance(np.where(valid, z, 0), K[0, 0], baseline_m, sigma_d_px, floor_m)
    agree = np.zeros(z.shape, np.uint8)
    nearer = np.zeros(z.shape, np.uint8)
    farther = np.zeros(z.shape, np.uint8)
    agreeing = []
    inv_cur = np.linalg.inv(current.T_world_rect)
    n_valid = max(int(valid.sum()), 1)
    for item in history:
        if item.confidence is not None and item.confidence < min_confidence:
            info['rejected']['confidence'] += 1; continue
        if item.epoch != current.epoch:
            info['rejected']['epoch'] += 1; continue
        warped = reproject(item.depth, K, inv_cur @ item.T_world_rect)
        both = valid & np.isfinite(warped)
        n_both = int(both.sum())
        if n_both < min_overlap*n_valid:
            info['rejected']['overlap'] += 1; continue
        diff = np.where(both, warped-z, 0)
        a = both & (np.abs(diff) <= tau)
        if a.sum() < min_agree*n_both:
            info['rejected']['disagreement'] += 1; continue
        agree += a
        nearer += both & (diff < -tau)
        farther += both & (diff > tau)
        agreeing.append(np.where(a, warped, np.nan))
        info['history_used'] += 1
    if info['history_used'] < k:
        info.update(reason='fallback-insufficient-history', runtime_ms=(time.perf_counter()-begin)*1000)
        return z.copy(), info
    confirmed = valid & (agree >= k)
    conflict = nearer.astype(np.int16)+farther
    inconsistent = valid & ~confirmed & (conflict >= k)
    if mode == 'median':
        fused = np.full(z.shape, np.nan, np.float32)
        if confirmed.any():
            fused[confirmed] = np.nanmedian(np.stack([z[confirmed]]+[a[confirmed] for a in agreeing]), axis=0)
    elif mode == 'current':
        fused = np.where(confirmed, z, np.nan).astype(np.float32)
    else:
        raise ValueError('mode must be current or median')
    n = max(int(valid.sum()), 1)
    info.update(fused=True, reason='fused', confirmed_fraction=float(confirmed.sum()/n),
                inconsistent_fraction=float(inconsistent.sum()/n),
                inconsistent_history_nearer_fraction=float((inconsistent & (nearer >= farther)).sum()/n),
                inconsistent_history_farther_fraction=float((inconsistent & (farther > nearer)).sum()/n),
                unconfirmed_fraction=float((valid & ~confirmed & ~inconsistent).sum()/n),
                runtime_ms=(time.perf_counter()-begin)*1000)
    return fused, info


def texture_map(image):
    """Mean Sobel magnitude over a 5x5 window (same definition as the R1 strata)."""
    import cv2
    g = image.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)/8
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)/8
    return cv2.blur(np.sqrt(gx*gx+gy*gy), (WINDOW, WINDOW))


def discontinuity_map(depth):
    """5x5 window with an invalid pixel or depth range > 10% Z (computed on stereo depth)."""
    import cv2
    finite = np.isfinite(depth)
    kernel = np.ones((WINDOW, WINDOW), np.uint8)
    hi = cv2.dilate(np.where(finite, depth, -np.inf).astype(np.float32), kernel)
    lo = cv2.erode(np.where(finite, depth, np.inf).astype(np.float32), kernel)
    holes = cv2.erode(finite.astype(np.uint8), kernel) == 0
    with np.errstate(all='ignore'):
        return holes | ((hi-lo) > .1*np.where(finite, depth, np.inf))


def confidence_mask(depth_result, min_texture=4.):
    """M1: keep pixels away from depth discontinuities and with texture >= min_texture."""
    return (np.isfinite(depth_result.depth) & ~discontinuity_map(depth_result.depth)
            & (texture_map(depth_result.left) >= min_texture))


def voxel_keys(points, resolution):
    idx = np.floor(np.asarray(points, dtype=np.float64)/resolution).astype(np.int64)+(1 << 20)
    return (idx[:, 0] << 42) | (idx[:, 1] << 21) | idx[:, 2]


class VoxelConfirm:
    """M2: a world voxel is confirmed after hits from >= k distinct frames in a sliding window."""

    def __init__(self, resolution=.08, k=2, window=8):
        if k < 1 or window < k:
            raise ValueError('Need 1 <= k <= window')
        self.resolution, self.k = resolution, k
        self.history = deque(maxlen=window-1)

    def reset(self):
        self.history.clear()

    def __call__(self, world_points):
        keys = voxel_keys(world_points, self.resolution)
        unique, inverse = np.unique(keys, return_inverse=True)
        count = np.ones(len(unique), np.int16)
        for previous in self.history:
            if not len(previous):
                continue
            pos = np.minimum(np.searchsorted(previous, unique), len(previous)-1)
            count += previous[pos] == unique
        self.history.append(unique)
        return (count >= self.k)[inverse]


class PolicyMapper:
    """Drop-in for LiveMapper.mapper_factory: filters depth, then uses OctomapMapper.

    policy: subset of {'confidence', 'voxel-confirm', 'temporal-confirm'} plus
    max_range. The OctoMap update itself is the unchanged OctomapMapper path.
    """

    def __init__(self, policy=(), resolution=.08, max_nodes=2000000, max_points=2048, max_range=4.,
                 voxel_k=2, voxel_window=8, temporal_k=2, temporal_n=4):
        from .mapping import OctomapMapper
        unknown = set(policy)-{'confidence', 'voxel-confirm', 'temporal-confirm'}
        if unknown:
            raise ValueError(f'Unknown policy {sorted(unknown)}')
        self.policy = tuple(sorted(policy))
        self.inner = OctomapMapper(resolution=resolution, max_nodes=max_nodes, max_range=max_range,
                                   max_points=max_points)
        self.max_range = max_range
        self.voxel = VoxelConfirm(resolution, voxel_k, voxel_window) if 'voxel-confirm' in policy else None
        self.temporal_k, self.history = temporal_k, deque(maxlen=temporal_n)
        self.backend = 'octomap-cpu+policy:' + (','.join(self.policy) or 'none') + f':range={max_range:g}'
        self.filter_ms = []

    @property
    def epoch(self): return self.inner.epoch

    def occupied(self, limit=20000): return self.inner.occupied(limit)

    def integrate(self, frame, depth, calibration, accepted=True, max_pose_age_s=.015):
        if not accepted or frame.pose is None or abs(frame.pose.timestamp_s-frame.timestamp_s) > max_pose_age_s:
            return self.inner.integrate(frame, depth, calibration, accepted, max_pose_age_s)
        begin = time.perf_counter()
        if self.inner.epoch is not None and self.inner.epoch != frame.pose.epoch:
            self.history.clear()
            if self.voxel: self.voxel.reset()
        z = depth.depth
        keep = np.isfinite(z) & (z <= self.max_range)
        twc = world_rectified(frame.pose, calibration, depth.R_rect_left)
        info = {}
        if 'temporal-confirm' in self.policy:
            current = HistoryEntry(np.where(keep, z, np.nan).astype(np.float32), twc,
                                   frame.pose.confidence, frame.pose.epoch, frame.timestamp_s)
            fused, info = temporal_confirm(current, list(self.history)[::-1], depth.K, depth.baseline_m,
                                           k=self.temporal_k, mode='current')
            self.history.append(current)
            keep &= np.isfinite(fused)  # fallback returns single-frame depth (D4 protocol)
        if 'confidence' in self.policy:
            keep &= confidence_mask(depth)
        if self.voxel is not None:
            v, u = np.nonzero(keep)
            zz = z[v, u]
            pts = np.column_stack(((u-depth.K[0, 2])*zz/depth.K[0, 0], (v-depth.K[1, 2])*zz/depth.K[1, 1], zz))
            ok = self.voxel(transform(pts, twc))
            keep[v[~ok], u[~ok]] = False
        filtered = replace(depth, depth=np.where(keep, z, np.nan).astype(np.float32), valid=keep)
        filter_ms = (time.perf_counter()-begin)*1000
        self.filter_ms.append(filter_ms)
        result = self.inner.integrate(frame, filtered, calibration, accepted, max_pose_age_s)
        return {**result, 'filter_ms': filter_ms, 'kept_points': int(keep.sum()),
                'temporal': info.get('reason'), 'backend': self.backend}
