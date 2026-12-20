"""Timestamped encoder velocity and the original T265 wheel calibration format.

No recorded pose is accepted as a velocity source. The firmware API has no
timestamp argument; callers must pace these samples against the raw input clock.
"""
from dataclasses import dataclass
import json
import math
import numpy as np
from .model import rigid


def rotation_vector(rotation):
    angle = math.acos(float(np.clip((np.trace(rotation) - 1) / 2, -1, 1)))
    if angle < 1e-8:
        return np.zeros(3)
    if math.pi - angle < 1e-6:
        _, vectors = np.linalg.eigh((rotation + rotation.T + 2 * np.eye(3)) / 4)
        axis = vectors[:, -1]
    else:
        axis = np.array([rotation[2, 1] - rotation[1, 2], rotation[0, 2] - rotation[2, 0],
                         rotation[1, 0] - rotation[0, 1]]) / (2 * math.sin(angle))
    return axis * angle


@dataclass(frozen=True)
class WheelSample:
    timestamp_s: float
    velocity: tuple
    sequence: int
    sensor_id: int = 0
    frame: str = 'base_link'

    def __post_init__(self):
        velocity = np.asarray(self.velocity, dtype=float)
        if (not math.isfinite(self.timestamp_s) or self.timestamp_s < 0 or velocity.shape != (3,)
                or not np.isfinite(velocity).all() or not self.frame
                or isinstance(self.sequence, bool) or not isinstance(self.sequence, int)
                or not 0 <= self.sequence <= 2**32 - 1
                or isinstance(self.sensor_id, bool) or not isinstance(self.sensor_id, int)
                or self.sensor_id not in (0, 1)):
            raise ValueError('Invalid timestamped encoder velocity')
        object.__setattr__(self, 'velocity', tuple(float(value) for value in velocity))


@dataclass(frozen=True)
class WheelCalibration:
    T_pose_wheel: np.ndarray
    noise_variance: float

    def __post_init__(self):
        object.__setattr__(self, 'T_pose_wheel', rigid(self.T_pose_wheel))
        if not math.isfinite(self.noise_variance) or self.noise_variance <= 0:
            raise ValueError('A declared positive wheel measurement variance is required')

    def as_bytes(self):
        # W is axis multiplied by angle in radians, not Euler angles or xyzw.
        data = {'velocimeters': [{'scale_and_alignment': np.eye(3).reshape(-1).tolist(),
                                 'noise_variance': self.noise_variance,
                                 'extrinsics': {'T': self.T_pose_wheel[:3, 3].tolist(),
                                                'W': rotation_vector(self.T_pose_wheel[:3, :3]).tolist(),
                                                'T_variance': [1e-6] * 3,
                                                'W_variance': [1e-4] * 3}}]}
        return json.dumps(data, separators=(',', ':'), allow_nan=False).encode('ascii')


def encoder_samples(rows, origin_ns):
    """Use only nav_msgs/Odometry.twist.linear in its stated child frame."""
    samples = []
    previous = -1
    for sequence, row in enumerate(rows):
        stamp = row['header']['stamp_ns']
        if not isinstance(stamp, int) or stamp <= previous or row['child'] != 'base_link':
            raise ValueError('Expected strictly ordered base_link wheel timestamps')
        previous = stamp
        if stamp < origin_ns:
            continue
        samples.append(WheelSample((stamp - origin_ns) * 1e-9, tuple(row['linear_velocity']),
                                   sequence, frame=row['child']))
    return samples
