#!/usr/bin/env python3
"""Public raw images plus *new physical firmware* pose through neutral Recorder.

No USB/SDK is initialized. Independent GT and odometry poses are not read or
used to build the input. Their role belongs solely to separate evaluation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from t265_reborn.geometry import quaternion_matrix
from t265_reborn.model import Calibration, Pose, StereoFrame
from t265_reborn.recording import Recorder, digest_file


def firmware_calibration(snapshot):
    eyes = [snapshot['cameras'][str(eye)] for eye in (1, 2)]
    if (any(eye['model'] != 'distortion.kannala_brandt4' for eye in eyes)
            or any((eye['width'], eye['height']) != (848, 800) for eye in eyes)):
        raise ValueError('Native public T265 calibration required')
    intrinsics = [np.array([[eye['fx'], 0., eye['ppx']], [0., eye['fy'], eye['ppy']], [0., 0., 1.]]) for eye in eyes]
    left, right = [np.asarray(snapshot['T_pose_sensor'][f'fisheye:{eye}']) for eye in (1, 2)]
    return Calibration(848, 800, *intrinsics, *(np.asarray(eye['coeffs'][:4]) for eye in eyes),
                       np.linalg.inv(right) @ left, left, distortion='kannala_brandt4')


def nearest_firmware_pose(rows, times, stamp, max_age_s=.015):
    index = np.searchsorted(times, stamp)
    candidates = [i for i in (index - 1, index) if 0 <= i < len(times)]
    if not candidates:return None
    index = min(candidates, key=lambda i: abs(times[i] - stamp))
    row = rows[index]
    if abs(times[index] - stamp) > max_age_s or row['confidence'] < 2:return None
    t = np.eye(4)
    t[:3, :3] = quaternion_matrix(row['quaternion_xyzw'])
    t[:3, 3] = row['position']
    return Pose(float(times[index]), 'public-loopback-relative', t,
                confidence=row['confidence'], sequence=int(index))



def verified_capture(input_path, result_path, case):
    """Load a completed physical capture; never repair invalid pose clocks."""
    report = json.loads(result_path.read_text())
    expected = json.loads((input_path / 'raw-input.json').read_text())
    if (report['status'] not in ('CAPTURED_COMPARISON', 'CAPTURED_ARM')
            or report['recorded_pose_forwarded']
            or report['bag_sha256'] != expected['bag_sha256']):
        raise ValueError('Complete actual pose-free firmware capture required')
    if report['status'] == 'CAPTURED_ARM':
        recovery = json.loads((result_path.parent / 'recovery.json').read_text())
        if (report.get('arm_label') != case
                or report.get('source_calibration_readback') != 'PASS'
                or report.get('calibration_restored') is not True
                or report.get('tracking_options_restored') is not True
                or report.get('cleanup_errors') != []
                or recovery.get('status') != 'PASS'):
            raise ValueError('Completed single-arm restoration and live recovery required')
    case_path = result_path.parent / (case + '.json')
    captured = json.loads(case_path.read_text())
    keys = {'fisheye:1': '/t265/fisheye1/image_raw', 'fisheye:2': '/t265/fisheye2/image_raw',
            'gyro:0': '/t265/gyro/sample', 'accel:0': '/t265/accel/sample'}
    if (captured['status'] != 'PASS_CAPTURE' or not captured['raw_echo_matches']
            or captured.get('label') != case
            or captured.get('with_wheel') != case.startswith('wheel')
            or captured.get('errors') or captured.get('raw_anomalies')
            or any(captured['counts'][key] != expected['raw_counts'][topic]
                   or captured['raw_echo_sha256'][key] != expected['raw_sha256'][topic]
                   for key, topic in keys.items())):
        raise ValueError('Verified physical raw echo and new pose required')
    rows = captured['poses']
    times = np.asarray([(row['timestamp_ms'] - captured['sensor_origin_ms']) * .001 for row in rows])
    if (len(rows) != captured['counts']['pose:0'] or len(rows) < 2
            or not np.isfinite(times).all() or not np.all(np.diff(times) > 0)):
        raise ValueError('Firmware pose clock must be strictly increasing')
    return report, expected, captured, case_path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--firmware-result', type=Path, required=True)
    p.add_argument('--case', choices=('raw-1', 'raw-2', 'wheel-1', 'wheel-2'), default='raw-1')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--frame-step', type=int, choices=(1, 2, 3, 4, 6), default=4)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    for path in (args.input, args.firmware_result, args.output):path.resolve().relative_to(root / 'private')
    main_report, expected, captured, case_path = verified_capture(args.input, args.firmware_result, args.case)
    source_report = json.loads((args.input / 'result.json').read_text())
    for name in ('events', 'calibration'):
        if digest_file(args.input / (name + '.json')) != source_report['artifacts'][name]:
            raise ValueError('Public source metadata integrity mismatch')
    keys = {'fisheye:1': '/t265/fisheye1/image_raw', 'fisheye:2': '/t265/fisheye2/image_raw',
            'gyro:0': '/t265/gyro/sample', 'accel:0': '/t265/accel/sample'}
    cal = firmware_calibration(json.loads((args.firmware_result.parent / 'applied-calibration.json').read_text()))
    rows = captured['poses']
    times = np.asarray([(row['timestamp_ms'] - captured['sensor_origin_ms']) * .001 for row in rows])
    if not np.all(np.diff(times) > 0):raise ValueError('Firmware pose clock must be strictly increasing')
    events = json.loads((args.input / 'events.json').read_text())
    origin_ns = expected['raw_origin_ns']
    images = {key: {e['frame_number']: e for e in events if e['topic'] == topic}
              for key, topic in keys.items() if key.startswith('fisheye')}
    if images['fisheye:1'].keys() != images['fisheye:2'].keys():raise ValueError('Paired source counters differ')
    emitted, rejected, associations = 0, 0, []
    previous_s = -.001
    begin = time.monotonic()
    with Recorder(args.output, cal) as recording:
        for sequence in sorted(images['fisheye:1']):
            left, right = [images[key][sequence] for key in ('fisheye:1', 'fisheye:2')]
            stamp = (left['timestamp_ns'] - origin_ns) * 1e-9
            if stamp < .75 or (sequence - 1) % args.frame_step:continue
            if left['timestamp_ns'] != right['timestamp_ns']:raise ValueError('Exact same-time stereo required')
            pose = nearest_firmware_pose(rows, times, stamp)
            if pose is None:rejected += 1;continue
            pixels = []
            for image in (left, right):
                path = (args.input / image['path']).resolve()
                path.relative_to(args.input.resolve() / 'images')
                payload = path.read_bytes()
                if len(payload) != 848 * 800 or hashlib.sha256(payload).hexdigest() != image['sha256']:
                    raise ValueError('Public image payload integrity mismatch')
                pixels.append(np.frombuffer(payload, np.uint8).reshape(800, 848))
            imu = tuple({'stream': event['topic'].split('/')[2],
                         'timestamp_s': (event['timestamp_ns'] - origin_ns) * 1e-9,
                         'clock': 'public-loopback-relative', 'xyz': event['xyz'],
                         'sequence': event['frame_number']}
                        for event in events if 'xyz' in event
                        and previous_s < (event['timestamp_ns'] - origin_ns) * 1e-9 <= stamp)
            recording.append(StereoFrame(*pixels, stamp, 'public-loopback-relative', sequence,
                cal.digest, pose=pose, imu=imu,
                provenance='OpenLORIS raw Y8 and newly generated physical T265 firmware pose; no GT input'))
            associations.append(abs(pose.timestamp_s - stamp))
            previous_s = stamp;emitted += 1
    if emitted < 30:raise ValueError('Insufficient confident recorded stereo pairs for the bounded pilot')
    result = {'status': 'PASS_NEUTRAL_RECORDING', 'pairs': emitted, 'pose_association_rejected': rejected,
              'pose_age_max_s': max(associations), 'frame_step': args.frame_step,
              'physical_capture_status': main_report['status'], 'firmware_case': args.case,
              'firmware_result_sha256': digest_file(args.firmware_result),
              'pose_origin': 'New physical firmware only; source bag has no recorded pose',
              'groundtruth_read_by_converter': False, 'wheel_pose_read_by_converter': False,
              'calibration_hash': cal.digest, 'record_manifest_sha256': digest_file(args.output / 'manifest.json'),
              'raw_input_bag_sha256': expected['bag_sha256'], 'firmware_case_sha256': digest_file(case_path),
              'runtime_s': time.monotonic() - begin}
    (args.output / 'conversion-result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':main()
