"""Device-free inputs and a bounded pose channel usable separately from depth."""
from collections import deque
from dataclasses import replace
import threading
import time
import numpy as np
from .model import Calibration, Pose, StereoFrame


class ResizedSource:
    """Explicit area downsampling with matching pixel-center calibration.

    Pose, clock and metric extrinsics are unchanged. The caller owns the wrapped
    source lifetime (enter SDKSource first). This reduces image detail and is
    not an accuracy-preserving optimization.
    """
    def __init__(self, source, width, height):
        self.source = source
        self.source_hash = source.calibration.digest
        self.calibration = resized_calibration(source.calibration, width, height)
        self.last_resize_ms = 0.

    def resize(self, frame):
        if frame.calibration_hash != self.source_hash:
            raise ValueError('Source calibration changed during resize')
        start = time.perf_counter()
        resized = resize_frame(frame, self.calibration)
        self.last_resize_ms = (time.perf_counter()-start)*1000
        return resized

    def __iter__(self):
        for frame in self.source:
            yield self.resize(frame)


def resized_calibration(c, width, height):
    """Pixel-center-correct intrinsics for area downsampling; metric extrinsics unchanged."""
    if not (isinstance(width, int) and isinstance(height, int)
            and 16 <= width <= c.width and 16 <= height <= c.height):
        raise ValueError('Resize dimensions must be integer downsampling sizes >=16')
    sx, sy = width / c.width, height / c.height
    pixels = np.array([[sx, 0, (sx-1)/2], [0, sy, (sy-1)/2], [0, 0, 1.]])
    return replace(c, width=width, height=height, K_left=pixels@c.K_left, K_right=pixels@c.K_right)


def resize_frame(frame, calibration):
    import cv2
    c = calibration
    return replace(frame,
        left=cv2.resize(frame.left, (c.width, c.height), interpolation=cv2.INTER_AREA),
        right=cv2.resize(frame.right, (c.width, c.height), interpolation=cv2.INTER_AREA),
        calibration_hash=c.digest,
        provenance=frame.provenance+f':area-resize={c.width}x{c.height}')


class PoseChannel:
    def __init__(self, capacity=512):
        if capacity < 2:
            raise ValueError("Pose capacity must be >=2")
        self._items = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self.dropped = 0

    def push(self, pose):
        with self._lock:
            if self._items:
                last = self._items[-1]
                if pose.clock != last.clock or pose.epoch != last.epoch:
                    self._items.clear()
                elif pose.timestamp_s < last.timestamp_s:
                    raise ValueError("Out-of-order pose")
            self.dropped += len(self._items) == self._items.maxlen
            self._items.append(pose)

    def latest(self):
        with self._lock:
            return self._items[-1] if self._items else None

    def since(self, timestamp_s, clock, epoch, limit=512):
        """Snapshot of newer poses in one clock/epoch for a non-callback consumer."""
        with self._lock:
            return [p for p in self._items if p.timestamp_s > timestamp_s
                    and p.clock == clock and p.epoch == epoch][:limit]

    def clear(self):
        with self._lock:
            self.dropped += len(self._items)
            self._items.clear()

    def nearest(self, timestamp_s, clock, max_age_s=.015):
        # No arrival-order pairing or extrapolation. Caller can detect missing alignment.
        with self._lock:
            candidates = [p for p in self._items if p.clock == clock]
            if not candidates:
                return None
            value = min(candidates, key=lambda p: abs(p.timestamp_s-timestamp_s))
            return value if abs(value.timestamp_s-timestamp_s) <= max_age_s else None


def synthetic_calibration(width=192, height=128, fx=160., baseline=.1):
    k = np.array([[fx, 0, width/2], [0, fx, height/2], [0, 0, 1.]])
    t = np.eye(4); t[0, 3] = -baseline
    return Calibration(width, height, k, k, np.zeros(4), np.zeros(4), t, np.eye(4))


class SyntheticSource:
    """Known 2m textured plane, translating optical camera. Not a T265 simulator."""
    def __init__(self, frames=20, seed=7, width=192, height=128, fx=160., baseline=.1,
                 pose_errors=None, low_confidence=(), depth_m=2.):
        import cv2
        self.calibration = synthetic_calibration(width, height, fx, baseline)
        self.frames, self.seed = frames, seed
        if not .2<=depth_m<=20 or not 1<=frames<=10000:
            raise ValueError('Invalid synthetic frame/depth budget')
        self.depth_m=depth_m
        self.pose_errors = pose_errors or {}
        self.low_confidence = set(low_confidence)
        rng = np.random.default_rng(seed)
        self.texture = rng.integers(0, 256, (height, width), dtype=np.uint8)
        self.texture = cv2.GaussianBlur(self.texture, (3, 3), .6)

    def __iter__(self):
        import cv2
        c = self.calibration
        for i in range(self.frames):
            x = i * .003
            shift = -c.K_left[0, 0] * x / self.depth_m
            disparity = c.K_left[0, 0] * abs(c.T_right_left[0, 3]) / self.depth_m
            warp = lambda dx: cv2.warpAffine(self.texture, np.float32([[1,0,dx],[0,1,0]]),
                                             (c.width, c.height), flags=cv2.INTER_LINEAR)
            t = np.eye(4); t[0, 3] = x + self.pose_errors.get(i, 0)
            pose = Pose(i/30, "synthetic", t, 1 if i in self.low_confidence else 3,
                        sequence=i, receive_ns=time.monotonic_ns())
            yield StereoFrame(warp(shift), warp(shift-disparity), i/30, "synthetic", i,
                              c.digest, pose, time.monotonic_ns(), provenance=f"synthetic-plane-v1:seed={self.seed}:z={self.depth_m}")
