"""Public sensor-neutral data contract, SI units, owned immutable arrays."""
from dataclasses import dataclass, field
import hashlib
import json
import math
import numpy as np


def owned(value, shape=None, dtype=np.float64):
    array = np.array(value, dtype=dtype, copy=True)
    if shape is not None and array.shape != shape:
        raise ValueError(f"Expected shape {shape}, got {array.shape}")
    if not np.isfinite(array).all():
        raise ValueError("Non-finite metadata")
    array.setflags(write=False)
    return array


def rigid(value):
    t = owned(value, (4, 4))
    if not (np.allclose(t[3], [0, 0, 0, 1], atol=1e-7) and
            np.allclose(t[:3, :3].T @ t[:3, :3], np.eye(3), atol=2e-4) and
            np.isclose(np.linalg.det(t[:3, :3]), 1, atol=2e-4)):
        raise ValueError("Expected a right-handed rigid T_destination_source")
    return t


@dataclass(frozen=True)
class Calibration:
    width: int
    height: int
    K_left: np.ndarray
    K_right: np.ndarray
    D_left: np.ndarray
    D_right: np.ndarray
    T_right_left: np.ndarray
    T_pose_left: np.ndarray
    distortion: str = "none"
    schema: int = 1

    def __post_init__(self):
        if self.schema != 1 or self.distortion not in ("none", "kannala_brandt4"):
            raise ValueError("Unsupported calibration schema/model")
        if not (16 <= self.width <= 4096 and 16 <= self.height <= 4096):
            raise ValueError("Invalid image dimensions")
        for name in ("K_left", "K_right"):
            k = owned(getattr(self, name), (3, 3))
            if k[0, 0] <= 0 or k[1, 1] <= 0 or not np.allclose(k[2], [0, 0, 1]):
                raise ValueError("Invalid intrinsics")
            object.__setattr__(self, name, k)
        for name in ("D_left", "D_right"):
            object.__setattr__(self, name, owned(getattr(self, name), (4,)))
        for name in ("T_right_left", "T_pose_left"):
            object.__setattr__(self, name, rigid(getattr(self, name)))
        if np.linalg.norm(self.T_right_left[:3, 3]) < 1e-6:
            raise ValueError("Zero stereo baseline")

    def as_dict(self):
        return {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in self.__dict__.items()}

    @property
    def digest(self):
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Pose:
    timestamp_s: float
    clock: str
    T_world_pose: np.ndarray
    confidence: int = 0  # vendor category, NEVER a calibrated covariance
    epoch: int = 0  # reset/relocalization discontinuity: interpolation must not cross
    sequence: int = 0
    receive_ns: int = 0  # host monotonic time; never used as sensor time
    fields: dict = field(default_factory=dict)  # velocity/acceleration/angular fields, SI

    def __post_init__(self):
        if not math.isfinite(self.timestamp_s) or self.confidence not in range(4) or not self.clock:
            raise ValueError("Invalid pose timestamp/confidence/clock")
        object.__setattr__(self, "T_world_pose", rigid(self.T_world_pose))
        if any(not np.isfinite(v).all() for v in self.fields.values()):
            raise ValueError("Non-finite pose fields")
        object.__setattr__(self, "fields", {k: tuple(v) if isinstance(v, (list, tuple)) else v for k,v in self.fields.items()})

    def as_dict(self):
        return {**self.__dict__, "T_world_pose": self.T_world_pose.tolist()}


@dataclass(frozen=True)
class StereoFrame:
    left: np.ndarray
    right: np.ndarray
    timestamp_s: float
    clock: str
    sequence: int
    calibration_hash: str
    pose: Pose | None = None
    receive_ns: int = 0
    imu: tuple = ()  # each item: stream, timestamp_s, clock, xyz SI, sequence
    provenance: str = "unknown"

    def __post_init__(self):
        if not math.isfinite(self.timestamp_s) or not self.clock or self.sequence < 0:
            raise ValueError("Invalid frame timestamp/clock/sequence")
        if len(self.calibration_hash) != 64:
            raise ValueError("Calibration SHA-256 required")
        for name in ("left", "right"):
            value = getattr(self, name)
            if np.asarray(value).dtype != np.uint8 or np.asarray(value).ndim != 2:
                raise ValueError("Stereo contract requires uint8 grayscale")
            object.__setattr__(self, name, owned(value, dtype=np.uint8))
        if self.left.shape != self.right.shape:
            raise ValueError("Mismatched stereo shapes")
        if self.pose and self.pose.clock != self.clock:
            raise ValueError("Pose and image clock domains differ")
