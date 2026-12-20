"""Shared read-only loaders for the v0.2 D4/D8 map-quality experiments.

Inputs are cached OpenLORIS fisheye images, the new physical T265 firmware pose
stream (raw-only case, source bag has no pose), D435 references and OptiTrack.
OptiTrack is used only for evaluation transforms and trajectory-only alignment.
"""
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
sys.path.insert(0, str(ROOT/'experiments'))
from t265_reborn.depth import StereoDepth  # noqa: E402
from t265_reborn.model import Pose, StereoFrame  # noqa: E402
from t265_reborn.sources import resized_calibration, resize_frame  # noqa: E402
from wheel_fusion_metrics import interpolate  # noqa: E402
from openloris_depth_reference import matrix, source_stereo_calibration  # noqa: E402

RUNS = {
    'office1-5': dict(source=ROOT/'private/public-datasets/openloris/office1-5-first45s',
                      firmware=ROOT/'private/nano-wheel/office1-5-45s-raw-1-lossless/artifacts-2/private/trial-14',
                      reference=ROOT/'private/depth-reference/office1-5-reference-2-header-alias'),
    'office1-7': dict(source=ROOT/'private/public-datasets/openloris/office1-7-first35s',
                      firmware=ROOT/'private/nano-wheel/office1-7-35s-raw-1/artifacts/private/trial-24',
                      reference=ROOT/'private/depth-reference/office1-7-reference-2-header-alias'),
}
WIDTH, HEIGHT = 424, 400
MAX_RANGE = 4.
CLOCK = 'public-loopback-relative'


def digest(data): return hashlib.sha256(data).hexdigest()


class Run:
    def __init__(self, name):
        paths = RUNS[name]
        self.name = name
        self.source, self.reference = paths['source'], paths['reference']
        cal = json.loads((self.source/'calibration.json').read_text())
        self.native_cal, self.base_left, self.base_depth = source_stereo_calibration(cal)
        self.cal = resized_calibration(self.native_cal, WIDTH, HEIGHT)
        self.stereo = StereoDepth(self.cal, disparities=32, block_size=5, max_depth=MAX_RANGE, lr_check=True)
        raw = json.loads((self.source/'raw-input.json').read_text())
        self.origin_ns = raw['raw_origin_ns']
        events = json.loads((self.source/'events.json').read_text())
        self.left = {e['frame_number']: e for e in events if e['topic'] == '/t265/fisheye1/image_raw'}
        self.right = {e['frame_number']: e for e in events if e['topic'] == '/t265/fisheye2/image_raw'}
        assert self.left.keys() == self.right.keys()
        self.frame_numbers = sorted(self.left)
        # firmware pose stream (200 Hz) and its own fisheye:1 extrinsic
        fw = self.firmware_dir = paths['firmware']
        captured = json.loads((fw/'raw-1.json').read_text())
        if captured['status'] != 'PASS_CAPTURE' or not captured['raw_echo_matches']:
            raise ValueError('Verified firmware capture required')
        rows = captured['poses']
        self.fw_times = np.array([(r['timestamp_ms']-captured['sensor_origin_ms'])*1e-3 for r in rows])
        self.fw_mats = np.array([self._mat(r['quaternion_xyzw'], r['position']) for r in rows])
        self.fw_conf = np.array([r['confidence'] for r in rows])
        applied = json.loads((fw/'applied-calibration.json').read_text())
        self.fw_T_pose_left = np.asarray(applied['T_pose_sensor']['fisheye:1'], dtype=float)
        self.cal_fw = _replace_pose_left(self.cal, self.fw_T_pose_left)
        self.cal_gt = self.cal  # T_pose_left = base_link -> t265_fisheye1
        gt = json.loads((self.source/'groundtruth.json').read_text())
        self.gt_times = np.array([(r['header']['stamp_ns']-self.origin_ns)*1e-9 for r in gt])
        self.gt_mats = np.array([matrix(r) for r in gt])
        self.input_hashes = {
            'calibration.json': digest((self.source/'calibration.json').read_bytes()),
            'events.json': digest((self.source/'events.json').read_bytes()),
            'groundtruth.json': digest((self.source/'groundtruth.json').read_bytes()),
            'firmware raw-1.json': digest((fw/'raw-1.json').read_bytes()),
            'applied-calibration.json': digest((fw/'applied-calibration.json').read_bytes()),
            'reference result.json': digest((self.reference/'result.json').read_bytes())}

    @staticmethod
    def _mat(q, t):
        from t265_reborn.geometry import quaternion_matrix
        m = np.eye(4); m[:3, :3] = quaternion_matrix(q); m[:3, 3] = t
        return m

    def stamp(self, fn): return (self.left[fn]['timestamp_ns']-self.origin_ns)*1e-9

    def image(self, event):
        p = (self.source/event['path']).resolve()
        data = p.read_bytes()
        if len(data) != 678400 or digest(data) != event['sha256']:
            raise ValueError('Source image size/hash changed')
        return np.frombuffer(data, np.uint8).reshape(800, 848)

    def firmware_pose(self, t):
        mats, ok = interpolate(self.fw_times, self.fw_mats, [t], max_gap=.025)
        if not ok[0]:
            return None
        i = int(np.clip(np.searchsorted(self.fw_times, t), 1, len(self.fw_times)-1))
        conf = int(min(self.fw_conf[i-1], self.fw_conf[i]))
        return Pose(float(t), CLOCK, mats[0], confidence=conf, epoch=0)

    def gt_base(self, times):
        return interpolate(self.gt_times, self.gt_mats, list(times), max_gap=.025)

    def gt_pose(self, t):
        """DIAGNOSTIC-ORACLE-POSE: OptiTrack T_gtmap_base as a Pose for cal_gt (never a candidate)."""
        mats, ok = self.gt_base([t])
        return Pose(float(t), CLOCK, mats[0], confidence=3, epoch=0) if ok[0] else None

    def frame(self, fn, pose=None):
        f = StereoFrame(self.image(self.left[fn]), self.image(self.right[fn]), self.stamp(fn), CLOCK, fn,
                        self.native_cal.digest, pose=pose, provenance='OpenLORIS Y8; firmware pose alignment only')
        return resize_frame(f, self.cal)

    def depth(self, fn, pose=None):
        frame = self.frame(fn, pose)
        return frame, self.stereo.compute(frame)

    def reference_samples(self):
        data = json.loads((self.reference/'result.json').read_text())
        out = []
        info = data['calibration']['/d400/depth/camera_info']
        kd = np.array(info['K']).reshape(3, 3)
        for s in data['samples']:
            meta = s['depth']
            raw = (self.reference/meta['path']).read_bytes()
            if digest(raw) != meta['sha256']:
                raise ValueError('Reference pixels changed')
            z = np.ndarray((meta['height'], meta['width']), dtype=np.dtype('<u2'), buffer=raw,
                           strides=(meta['step'], 2)).astype(np.float64)*data['depth_scale_m']
            z[z <= 0] = np.nan
            out.append(SimpleNamespace(sample=s['sample'], frame_number=s['left']['frame_number'],
                                       left_t=(s['left']['timestamp_ns']-self.origin_ns)*1e-9,
                                       depth_t=(meta['header']['stamp_ns']-self.origin_ns)*1e-9,
                                       z=z, K=kd))
        return out


def _replace_pose_left(cal, T):
    from dataclasses import replace
    return replace(cal, T_pose_left=np.asarray(T, dtype=float))


def robust_sigma(x):
    x = np.asarray(x)
    return float(1.4826*np.median(np.abs(x-np.median(x)))) if len(x) else float('nan')


def source_hashes(*names):
    return {n: digest((ROOT/n).read_bytes()) for n in names}
