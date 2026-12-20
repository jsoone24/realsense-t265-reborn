"""Bounded world-frame point accumulation for display (one point per voxel; a newer frame replaces it).

This is a visualization aid, not the occupancy map: OctoMap stays the map of record.
Points keep an intensity (rectified left image grey level) so a viewer can show the
scene texture. A new firmware epoch clears the accumulation (worlds are not joined).
"""
import numpy as np

_BITS = 21
_OFFSET = 1 << (_BITS-1)


class PointMap:
    def __init__(self, voxel_m=.04, capacity=500000, max_range_m=4.):
        # capacity is trimmed (oldest first) once exceeded by 10% (amortized eviction).
        if not .005 <= voxel_m <= 1 or not 1000 <= capacity <= 5000000 or not 0 < max_range_m <= 50:
            raise ValueError('Invalid point map voxel/capacity/range')
        # 21-bit signed cell indices per axis: +-1M cells (+-42 km at 4 cm).
        self.voxel, self.capacity, self.max_range = voxel_m, capacity, max_range_m
        self.epoch = None
        self.inserted = self.evicted = self.resets = 0
        self._clear()

    def _clear(self):
        self.points = np.zeros((0, 3), np.float32)
        self.intensity = np.zeros(0, np.float32)
        self._keys = np.zeros(0, np.int64)
        self._age = np.zeros(0, np.int64)
        self._tick = 0

    def _key(self, points):
        cell = np.floor(points/self.voxel).astype(np.int64)+_OFFSET
        cell = np.clip(cell, 0, (1 << _BITS)-1)
        return (cell[:, 0] << (2*_BITS)) | (cell[:, 1] << _BITS) | cell[:, 2]

    def insert(self, points_optical, T_world_optical, epoch, intensity=None):
        """Insert optical-frame points (N,3) with optional intensity (N,). Returns kept count."""
        if epoch != self.epoch:
            if self.epoch is not None:
                self.resets += 1
            self._clear()
            self.epoch = epoch
        p = np.asarray(points_optical, np.float64).reshape(-1, 3)
        i = (np.full(len(p), np.nan, np.float32) if intensity is None
             else np.asarray(intensity, np.float32).reshape(-1))
        if len(i) != len(p):
            raise ValueError('Intensity length must match points')
        keep = np.isfinite(p).all(axis=1) & (p[:, 2] > 0) & (np.linalg.norm(p, axis=1) <= self.max_range)
        p, i = p[keep], i[keep]
        if not len(p):
            return 0
        T = np.asarray(T_world_optical, np.float64)
        w = (p@T[:3, :3].T+T[:3, 3]).astype(np.float32)
        self._tick += 1
        # Incremental update of key-sorted storage: O(n) memmove, no full re-sort per frame.
        keys, first = np.unique(self._key(w), return_index=True)  # first point of this frame per voxel
        w, i = w[first], i[first]
        pos = np.searchsorted(self._keys, keys)
        hit = pos < len(self._keys)
        hit[hit] = self._keys[pos[hit]] == keys[hit]
        self.points[pos[hit]], self.intensity[pos[hit]], self._age[pos[hit]] = w[hit], i[hit], self._tick
        new, at = ~hit, pos[~hit]
        self._keys = np.insert(self._keys, at, keys[new])
        self.points = np.insert(self.points, at, w[new], axis=0)
        self.intensity = np.insert(self.intensity, at, i[new])
        self._age = np.insert(self._age, at, self._tick)
        if len(self._keys) > self.capacity*1.1:  # amortized: trim back to capacity, oldest first
            keep = np.sort(np.argsort(-self._age, kind='stable')[:self.capacity])
            self.evicted += len(self._keys)-len(keep)
            self.points, self.intensity = self.points[keep], self.intensity[keep]
            self._age, self._keys = self._age[keep], self._keys[keep]
        self.inserted += len(p)
        return len(p)

    def stats(self):
        return {'points': len(self.points), 'voxel_m': self.voxel, 'capacity': self.capacity,
                'inserted': self.inserted, 'evicted': self.evicted, 'epoch_resets': self.resets}
