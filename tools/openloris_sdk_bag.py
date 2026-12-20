#!/usr/bin/env python3
"""Convert an extracted public raw window to a four-stream SDK bag and verify it.

No pose, wheel velocity or ground truth is stored as a sensor input. Wheel/GT
remain separate timestamped artifacts for the physical firmware experiment.
"""
import argparse
from collections import Counter
import gc
import hashlib
import json
from pathlib import Path
import shutil
import threading
import time

import numpy as np
from t265_reborn.geometry import quaternion_matrix


def transform(row):
    result = np.eye(4)
    result[:3, :3] = quaternion_matrix(row['quaternion_xyzw'])
    result[:3, 3] = row['translation']
    return result


def extrinsics(rs, matrix):
    result = rs.extrinsics()
    result.rotation = matrix[:3, :3].T.reshape(-1).tolist()
    result.translation = matrix[:3, 3].tolist()
    return result


def video_intrinsics(rs, camera):
    result = rs.intrinsics()
    result.width, result.height = camera['width'], camera['height']
    if camera['model'] != 'Kannala Brandt4':
        raise ValueError('Expected native T265 Kannala Brandt4 calibration')
    result.model = rs.distortion.kannala_brandt4
    result.fx, result.fy, result.ppx, result.ppy = [camera['K'][i] for i in (0, 4, 2, 5)]
    result.coeffs = list(camera['D'][:4]) + [0.]
    return result


def motion_intrinsics(rs, imu):
    result = rs.motion_device_intrinsic()
    result.data = np.asarray(imu['data'], dtype=np.float32).reshape(3, 4).tolist()
    result.noise_variances = imu['noise_variances']
    result.bias_variances = imu['bias_variances']
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    args.input.resolve().relative_to(root / 'private')
    args.output.resolve().relative_to(root / 'private')
    if args.output.exists() or shutil.disk_usage(root).free < 512 * 1024**2:
        raise ValueError('New private bag and512MiB free disk required')
    evidence = json.loads((args.input / 'result.json').read_text())
    for name, expected in evidence['artifacts'].items():
        if hashlib.sha256((args.input / (name + '.json')).read_bytes()).hexdigest() != expected:
            raise ValueError('Extracted metadata integrity mismatch: ' + name)
    events = json.loads((args.input / 'events.json').read_text())
    calibration = json.loads((args.input / 'calibration.json').read_text())
    origin = min(event['timestamp_ns'] for event in events)
    expected = Counter(event['topic'] for event in events)
    hashes = {}
    for topic in expected:
        hasher = hashlib.sha256()
        for event in events:
            if event['topic'] != topic:
                continue
            if 'path' in event:
                path = (args.input / event['path']).resolve()
                path.relative_to(args.input.resolve() / 'images')
                pixels = path.read_bytes()
                if len(pixels) != 848 * 800 or hashlib.sha256(pixels).hexdigest() != event['sha256']:
                    raise ValueError('Raw image integrity mismatch')
                hasher.update(pixels)
            else:
                hasher.update(np.asarray(event['xyz'], dtype='<f4').tobytes())
        hashes[topic] = hasher.hexdigest()
    # The SDK import can initialize libusb, but no physical device is selected.
    import pyrealsense2 as rs
    device = rs.software_device()
    device.register_info(rs.camera_info.name, 'OpenLORIS Office raw input; no recorded pose')
    sensor = device.add_sensor('Public T265 raw input')
    profiles = {}
    for eye in (1, 2):
        topic = f'/t265/fisheye{eye}/image_raw'
        stream = rs.video_stream()
        stream.type, stream.index, stream.uid = rs.stream.fisheye, eye, eye
        stream.width, stream.height, stream.fps, stream.bpp = 848, 800, 30, 1
        stream.fmt = rs.format.y8
        stream.intrinsics = video_intrinsics(rs, calibration[f'/t265/fisheye{eye}/camera_info'])
        profiles[topic] = sensor.add_video_stream(stream)
    for name, fps, uid in (('gyro', 200, 3), ('accel', 62, 4)):
        stream = rs.motion_stream()
        stream.type, stream.index, stream.uid = getattr(rs.stream, name), 0, uid
        stream.fps, stream.fmt = fps, rs.format.motion_xyz32f
        stream.intrinsics = motion_intrinsics(rs, calibration[f'/t265/{name}/imu_info'])
        profiles[f'/t265/{name}/sample'] = sensor.add_motion_stream(stream)
    transforms = {(row['header']['frame'], row['child']): transform(row)
                  for row in calibration['/tf_static']}
    left = profiles['/t265/fisheye1/image_raw']
    right = profiles['/t265/fisheye2/image_raw']
    left.register_extrinsics_to(right, extrinsics(rs, np.linalg.inv(transforms['t265_fisheye1', 't265_fisheye2'])))
    for name in ('gyro', 'accel'):
        left.register_extrinsics_to(profiles[f'/t265/{name}/sample'],
            extrinsics(rs, np.linalg.inv(transforms['t265_fisheye1', 't265_imu'])))
    recorder = rs.recorder(str(args.output), device, False)
    recording_sensor = recorder.query_sensors()[0]
    recording_sensor.open(list(profiles.values()))
    recording_sensor.start(lambda frame: None)
    begin = time.monotonic()
    try:
        for event in events:
            relative = (event['timestamp_ns'] - origin) * 1e-9
            time.sleep(max(0., begin + relative - time.monotonic()))
            profile = profiles[event['topic']]
            if 'path' in event:
                frame = rs.software_video_frame()
                frame.profile = profile.as_video_stream_profile()
                frame.pixels = np.frombuffer((args.input / event['path']).read_bytes(), np.uint8).reshape(800, 848)
                frame.stride, frame.bpp = 848, 1
                sensor.set_metadata(rs.frame_metadata_value.actual_exposure, event['exposure'])
                sensor.set_metadata(rs.frame_metadata_value.gain_level, 1)
            else:
                frame = rs.software_motion_frame()
                frame.profile = profile.as_motion_stream_profile()
                vector = rs.vector()
                vector.x, vector.y, vector.z = event['xyz']
                frame.data = vector
            frame.timestamp = relative * 1000
            frame.domain = rs.timestamp_domain.hardware_clock
            frame.frame_number = event['frame_number']
            if 'path' in event:
                sensor.on_video_frame(frame)
            else:
                sensor.on_motion_frame(frame)
        recording_sensor.stop()
        recording_sensor.close()
    finally:
        del recording_sensor, recorder, sensor, device, frame
        gc.collect()
    # Reopening verifies what was really written, including absence of recorded pose.
    context = rs.context()
    playback = context.load_device(str(args.output))
    playback.set_real_time(False)
    sensor = playback.query_sensors()[0]
    available = sensor.get_stream_profiles()
    if len(available) != 4 or any(profile.stream_type() == rs.stream.pose for profile in available):
        raise RuntimeError('Bag must contain exactly four raw profiles and no pose')
    counts, bad = Counter(), []
    digesters = {topic: hashlib.sha256() for topic in expected}
    timestamps = {}
    mapping = {(getattr(rs.stream, name), index): topic for name, index, topic in (
        ('fisheye', 1, '/t265/fisheye1/image_raw'), ('fisheye', 2, '/t265/fisheye2/image_raw'),
        ('gyro', 0, '/t265/gyro/sample'), ('accel', 0, '/t265/accel/sample'))}
    lookup = {(event['topic'], event['frame_number']): event for event in events}
    lock = threading.Lock()

    def callback(frame):
        try:
            profile = frame.get_profile()
            topic = mapping[profile.stream_type(), profile.stream_index()]
            sequence = frame.get_frame_number()
            event = lookup[topic, sequence]
            timestamp = frame.get_timestamp()
            expected_time = (event['timestamp_ns'] - origin) * 1e-6
            if frame.get_frame_timestamp_domain() != rs.timestamp_domain.hardware_clock or abs(timestamp - expected_time) > 1e-6:
                raise ValueError('Bag raw timestamp changed')
            if '/fisheye' in topic:
                payload = np.asanyarray(frame.get_data()).tobytes()
                if frame.get_frame_metadata(rs.frame_metadata_value.actual_exposure) != event['exposure']:
                    raise ValueError('Exposure metadata changed')
            else:
                vector = frame.as_motion_frame().get_motion_data()
                payload = np.asarray([vector.x, vector.y, vector.z], dtype='<f4').tobytes()
            with lock:
                if counts[topic] + 1 != sequence:
                    bad.append('Frame order/gap: ' + topic)
                counts[topic] += 1
                digesters[topic].update(payload)
                timestamps[topic] = timestamp
        except Exception as error:
            bad.append(str(error))

    sensor.open(available)
    sensor.start(callback)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and (not counts or playback.current_status() != rs.playback_status.stopped):
        time.sleep(.01)
    sensor.stop()
    sensor.close()
    observed = {topic: digest.hexdigest() for topic, digest in digesters.items()}
    result = {'status': 'PASS_HOST_RAW_CONVERSION' if counts == expected and hashes == observed and not bad else 'FAIL',
              'scope': 'Host conversion/replay only; not firmware wheel fusion', 'profile_count': len(available),
              'recorded_pose_profiles': 0, 'raw_counts': dict(counts), 'expected_counts': dict(expected),
              'raw_sha256': observed, 'last_relative_timestamp_ms': timestamps, 'errors': bad,
              'bag_bytes': args.output.stat().st_size, 'bag_sha256': digest_file(args.output),
              'raw_origin_ns': origin, 'exposure_unit': 'microseconds; source image header.seq',
              'frame_numbers': 'Own contiguous per-stream counters; header.seq is not a counter'}
    args.output.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)
    return 0 if result['status'].startswith('PASS_') else 2


def digest_file(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        while block := stream.read(1024 * 1024):
            result.update(block)
    return result.hexdigest()


if __name__ == '__main__':
    raise SystemExit(main())
