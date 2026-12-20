"""Stable, versioned research artifacts written by the platform (schema 1).

Other projects consume these files instead of private evidence layouts:
calibration.json, poses.csv (every firmware pose), imu.csv (every raw IMU sample seen),
depth .npz (DepthResult) and PLY point clouds / map voxel centres. Writers are bounded,
append-only and never invent values: missing fields stay empty.
"""
import csv
import json
import os
import threading
import numpy as np
from .ros import quaternion_xyzw

SCHEMA = 1
POSE_FIELDS = ('sensor_s', 'clock', 'epoch', 'sequence', 'confidence', 'receive_ns',
               'x_m', 'y_m', 'z_m', 'qx', 'qy', 'qz', 'qw',
               'vx', 'vy', 'vz', 'ax', 'ay', 'az', 'wx', 'wy', 'wz', 'alpha_x', 'alpha_y', 'alpha_z',
               'mapper_confidence')
IMU_FIELDS = ('stream', 'sensor_s', 'clock', 'sequence', 'x', 'y', 'z')


def write_calibration(path, calibration, extra=None):
    """Factory calibration as loaded from the SDK (T_destination_source, row-major, metres)."""
    data = {'schema': SCHEMA, 'calibration': calibration.as_dict(), 'calibration_sha256': calibration.digest,
            'conventions': {'transform': 'T_destination_source maps column vectors, row-major',
                            'optical_axes': '+X right, +Y down, +Z forward', 'quaternion': 'xyzw',
                            'distortion': 'kannala_brandt4 k1..k4 or none'}, **(extra or {})}
    with open(path, 'x') as f:
        json.dump(data, f, indent=2, allow_nan=False)
    os.chmod(path, 0o600)
    return data


class _CsvLog:
    def __init__(self, path, fields, max_rows):
        if not 1 <= max_rows <= 50_000_000:
            raise ValueError('Invalid row budget')
        self.file = open(path, 'x', newline='')
        os.chmod(path, 0o600)
        self.writer = csv.writer(self.file)
        self.writer.writerow(('# schema', SCHEMA))
        self.writer.writerow(fields)
        self.lock = threading.Lock()
        self.rows = 0
        self.max_rows = max_rows
        self.dropped = 0

    def _row(self, row):
        with self.lock:
            if self.file.closed:
                return
            if self.rows >= self.max_rows:
                self.dropped += 1
                return
            self.writer.writerow(row)
            self.rows += 1

    def close(self):
        with self.lock:
            if not self.file.closed:
                self.file.close()


class PoseLog(_CsvLog):
    """Every firmware pose (not rate-limited). Firmware pose is never depth ground truth."""
    def __init__(self, path, max_rows=10_000_000):
        super().__init__(path, POSE_FIELDS, max_rows)

    def write(self, pose):
        f = pose.fields
        vec = lambda name: list(f.get(name, ('', '', '')))
        self._row([repr(pose.timestamp_s), pose.clock, pose.epoch, pose.sequence, pose.confidence, pose.receive_ns,
                   *pose.T_world_pose[:3, 3].tolist(), *quaternion_xyzw(pose.T_world_pose[:3, :3]).tolist(),
                   *vec('velocity'), *vec('acceleration'), *vec('angular_velocity'), *vec('angular_acceleration'),
                   f.get('mapper_confidence', '')])


class ImuLog(_CsvLog):
    """Raw IMU samples attached to stereo frames (SI units, sensor clock)."""
    def __init__(self, path, max_rows=50_000_000):
        super().__init__(path, IMU_FIELDS, max_rows)

    def write_frame(self, frame):
        for item in frame.imu:
            self._row([item['stream'], repr(item['timestamp_s']), item['clock'], item['sequence'], *item['xyz']])


def write_events(path, discontinuities, device_removed_ns=None, counters=None):
    """Pose epoch boundaries with their reason and host receive time (monotonic ns).

    Each line: {"schema", "kind", "epoch", "reason", "receive_ns"}. Poses with a given
    epoch in poses.csv belong to the world started by the matching event.
    """
    with open(path, 'x') as f:
        os.chmod(path, 0o600)
        for d in discontinuities:
            f.write(json.dumps({'schema': SCHEMA, 'kind': 'epoch_start', 'epoch': d.get('epoch'),
                                'reason': d.get('reason'), 'receive_ns': d.get('receive_ns')}) + '\n')
        if device_removed_ns is not None:
            f.write(json.dumps({'schema': SCHEMA, 'kind': 'device_removed', 'receive_ns': device_removed_ns}) + '\n')
        f.write(json.dumps({'schema': SCHEMA, 'kind': 'summary', **(counters or {})}) + '\n')


def save_depth(path, depth, frame=None):
    """DepthResult arrays: Z metres in the rectified left camera, NaN invalid."""
    meta = {'schema': SCHEMA, 'backend': depth.backend, 'baseline_m': float(depth.baseline_m)}
    if frame is not None:
        meta.update(sensor_s=frame.timestamp_s, clock=frame.clock, sequence=frame.sequence,
                    calibration_sha256=frame.calibration_hash)
    with open(path, 'xb') as f:
        os.chmod(path, 0o600)
        np.savez_compressed(f, depth=depth.depth, valid=depth.valid, K=depth.K, R_rect_left=depth.R_rect_left,
                            meta=json.dumps(meta))


def write_ply(path, points, comment=''):
    """Binary little-endian PLY of finite float32 x/y/z points."""
    p = np.asarray(points, dtype='<f4').reshape(-1, 3)
    p = p[np.isfinite(p).all(axis=1)]
    header = ('ply\nformat binary_little_endian 1.0\n'
              + ''.join(f'comment {line}\n' for line in (f't265_reborn schema {SCHEMA}', *comment.splitlines()) if line)
              + f'element vertex {len(p)}\nproperty float x\nproperty float y\nproperty float z\nend_header\n')
    with open(path, 'xb') as f:
        f.write(header.encode('ascii'))
        f.write(np.ascontiguousarray(p).tobytes())
    os.chmod(path, 0o600)
    return len(p)


def read_ply(path):
    data = open(path, 'rb').read()
    end = data.index(b'end_header\n')+len(b'end_header\n')
    count = int(next(l for l in data[:end].decode('ascii').splitlines() if l.startswith('element vertex')).split()[2])
    return np.frombuffer(data[end:end+12*count], '<f4').reshape(count, 3)
