#!/usr/bin/env python3
"""Actual T265 raw-only versus timestamp-paced public encoder firmware loopback.

Explicit --apply-runtime-calibration changes volatile sensor calibration. The
original calibration is saved before writes, restored and read back on cleanup.
--reset-runtime-on-close explicitly clears the temporary wheel configuration.
Neither write_calibration nor factory/EEPROM/firmware-update APIs are called.
"""
import argparse
from dataclasses import replace
from collections import Counter
import faulthandler
import gc
import hashlib
import json
from pathlib import Path
import signal
import stat
import threading
import time

import numpy as np
from t265_reborn.geometry import quaternion_matrix
from t265_reborn.wheel import WheelCalibration, encoder_samples
from t265_reborn.sdk import configure_tracking_options, restore_tracking_options, release_native_handle
from openloris_sdk_bag import transform, extrinsics, video_intrinsics, motion_intrinsics, digest_file
from wheel_fusion_metrics import interpolate, metrics


RAW_KEYS = {'fisheye:1': '/t265/fisheye1/image_raw', 'fisheye:2': '/t265/fisheye2/image_raw',
            'gyro:0': '/t265/gyro/sample', 'accel:0': '/t265/accel/sample'}


def measured_stage(output, name, function, *args, expected_seconds=0):
    """Leave private progress and a Python stack if a native stage stalls."""
    def mark(event):
        with (output / 'stages.jsonl').open('a') as stream:
            stream.write(json.dumps({'stage': name, 'event': event, 'monotonic_s': time.monotonic()}) + '\n')
    mark('begin')
    with (output / 'stalled-stack.log').open('a') as diagnostics:
        faulthandler.dump_traceback_later(max(12, expected_seconds + 5), repeat=False, file=diagnostics)
        try:
            result = function(*args)
        except BaseException:
            mark('exception')
            raise
        else:
            mark('end')
            return result
        finally:
            faulthandler.cancel_dump_traceback_later()


def release_native_handles(output, holders, prefix):
    """Destroy owned wrappers inside the timed stage, before gc diagnostics.

    Keep extra references while callers clear locals. Returning a popped owner
    would postpone its destruction until after the watchdog is cancelled.
    """
    def destroy(key):
        owner = holders.pop(key)
        # Native final deletion can join a Python callback. The patched helper
        # yields the GIL before invalidating only this owned wrapper.
        release_native_handle(owner)
        del owner
    for key in ('profiles', 'sensor', 'tm', 'device', 'context'):
        measured_stage(output, prefix + '_release_' + key, destroy, key)


def bag_identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('Verified input must be a regular non-symlink bag')
    return dict(device=info.st_dev, inode=info.st_ino, bytes=info.st_size,
                mtime_ns=info.st_mtime_ns, ctime_ns=info.st_ctime_ns)


def verify_bag(path, expected_sha256, certificate=None, save=None):
    """Reuse a hash proof only while the same private bag inode is unchanged.

    Physical trials still require every firmware raw echo's count/hash/time gate.
    This avoids rereading a multi-GB input during every camera ownership window.
    """
    before = bag_identity(path)
    if certificate:
        certificate.resolve().relative_to(path.parent.resolve())
        proof = json.loads(certificate.read_text())
        if (proof.get('schema') != 'sha256-checked-bag-v1' or
                proof.get('sha256') != expected_sha256 or proof.get('identity') != before):
            raise ValueError('Verified bag proof changed; rehash before camera use')
    elif digest_file(path) != expected_sha256 or bag_identity(path) != before:
        raise ValueError('Raw bag hash/identity mismatch')
    if save:
        save.resolve().relative_to(path.parent.resolve())
        save.write_text(json.dumps({'schema': 'sha256-checked-bag-v1',
                                   'sha256': expected_sha256, 'identity': before}, indent=2) + '\n')
    return before


def pose_time_anomalies(poses, origin_ms, raw_end_s):
    """Apply the existing evaluation time-validity rule before capture success.

    Keep every original pose; never reorder/deduplicate or add epsilon to clock
    values. Only poses eligible under the frozen confidence/warmup rule enter
    this gate, matching evaluate_cases().
    """
    if origin_ms is None:
        return [{'reason': 'missing_raw_clock_anchor'}]
    previous = None
    anomalies = []
    for index, pose in enumerate(poses):
        stamp = pose['timestamp_ms']
        relative = (stamp - origin_ms) * .001
        if pose['confidence'] < 2 or not .75 <= relative <= raw_end_s:
            continue
        if previous is not None and stamp <= previous:
            if len(anomalies) < 16:
                anomalies.append({'reason': 'nonincreasing_pose_timestamp', 'pose_index': index,
                                  'delta_ms': stamp - previous, 'relative_s': relative})
        previous = stamp
    return anomalies


def raw_echo_anomaly(key, number, stamp, previous_number, previous_stamp,
                     source_relative_ms, previous_source_relative_ms, domain):
    """Separate an observed counter gap from a host-coordinated time reversal.

    Caller keeps the last *observed* sample even after failure, so one missing
    sample does not manufacture a counter error for every subsequent callback.
    Neither kind of anomaly is accepted by the experiment's capture gate.
    """
    reasons = []
    if number != previous_number + 1:
        reasons.append('counter_discontinuity')
    if not np.isfinite(stamp):
        reasons.append('nonfinite_timestamp')
    elif previous_stamp is not None and stamp <= previous_stamp:
        reasons.append('timestamp_not_increasing')
    if source_relative_ms is None:
        reasons.append('counter_absent_from_verified_input')
    if not reasons:
        return None
    return {'stream': key, 'reasons': reasons, 'expected_counter': previous_number + 1,
            'observed_counter': number, 'previous_observed_counter': previous_number,
            'timestamp_domain': domain,
            'previous_timestamp_ms': previous_stamp,
            'observed_timestamp_ms': float(stamp) if np.isfinite(stamp) else None,
            'timestamp_delta_ms': float(stamp - previous_stamp)
                if previous_stamp is not None and np.isfinite(stamp) else None,
            'source_relative_ms': source_relative_ms,
            'previous_source_relative_ms': previous_source_relative_ms,
            'source_delta_ms': source_relative_ms - previous_source_relative_ms
                if source_relative_ms is not None and previous_source_relative_ms is not None else None}


def matrix(value):
    result = np.eye(4)
    result[:3, :3] = np.asarray(value.rotation).reshape(3, 3).T
    result[:3, 3] = value.translation
    return result


def profiles_by_key(sensor):
    return {str(profile.stream_type()).removeprefix('stream.') + ':' + str(profile.stream_index()): profile
            for profile in sensor.get_stream_profiles()}


def select_t265(rs, expected_identity=None, wait_s=12):
    context = rs.context()
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        devices = [device for device in context.query_devices() if device.supports(rs.camera_info.product_id)
                   and device.get_info(rs.camera_info.product_id).lower() == '0b37']
        if len(devices) > 1:
            raise RuntimeError('Exactly one authorized T265 required')
        if devices:
            identity = hashlib.sha256(devices[0].get_info(rs.camera_info.serial_number).encode()).hexdigest()
            if expected_identity is not None and identity != expected_identity:
                raise RuntimeError('T265 identity changed after runtime reset')
            return context, devices[0], identity
        time.sleep(.1)
    raise RuntimeError('T265 did not reappear within the bounded runtime reset window')


def read_calibration(profiles):
    cameras, imus, transforms = {}, {}, {}
    for eye in (1, 2):
        intr = profiles[f'fisheye:{eye}'].as_video_stream_profile().get_intrinsics()
        cameras[str(eye)] = {'width': intr.width, 'height': intr.height, 'model': str(intr.model),
                            'fx': intr.fx, 'fy': intr.fy, 'ppx': intr.ppx, 'ppy': intr.ppy,
                            'coeffs': list(intr.coeffs)}
    for name in ('gyro', 'accel'):
        intr = profiles[name + ':0'].as_motion_stream_profile().get_motion_intrinsics()
        imus[name] = {'data': np.asarray(intr.data).reshape(3, 4).tolist(),
                     'noise_variances': list(intr.noise_variances), 'bias_variances': list(intr.bias_variances)}
    for key in RAW_KEYS:
        transforms[key] = matrix(profiles[key].get_extrinsics_to(profiles['pose:0'])).tolist()
    return {'cameras': cameras, 'imus': imus, 'T_pose_sensor': transforms}


def restore_calibration(rs, tm, original):
    errors = []
    for eye in (1, 2):
        try:
            saved = original['cameras'][str(eye)]
            intr = rs.intrinsics()
            for key in ('width', 'height', 'fx', 'fy', 'ppx', 'ppy', 'coeffs'):
                setattr(intr, key, saved[key])
            intr.model = getattr(rs.distortion, saved['model'].removeprefix('distortion.'))
            tm.set_intrinsics(eye, intr)
        except Exception as error:
            errors.append(f'camera{eye}: {error}')
    for name in ('gyro', 'accel'):
        try:
            tm.set_motion_device_intrinsics(getattr(rs.stream, name),
                motion_intrinsics(rs, {**original['imus'][name], 'data': np.asarray(original['imus'][name]['data']).reshape(-1).tolist()}))
        except Exception as error:
            errors.append(name + ': ' + str(error))
    for key, value in original['T_pose_sensor'].items():
        try:
            stream, index = key.split(':')
            tm.set_extrinsics(getattr(rs.stream, stream), int(index), rs.stream.pose, 0,
                              extrinsics(rs, np.asarray(value)))
        except Exception as error:
            errors.append(key + ': ' + str(error))
    return errors


def equivalent(a, b):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equivalent(a[key], b[key]) for key in a)
    if isinstance(a, str):
        return a == b
    return bool(np.allclose(a, b, rtol=1e-6, atol=1e-7))


def configure_runtime(rs, tm, profiles, source, T_pose_left):
    for eye in (1, 2):
        tm.set_intrinsics(eye, video_intrinsics(rs, source[f'/t265/fisheye{eye}/camera_info']))
    for name in ('gyro', 'accel'):
        tm.set_motion_device_intrinsics(getattr(rs.stream, name), motion_intrinsics(rs, source[f'/t265/{name}/imu_info']))
    tf = {(row['header']['frame'], row['child']): transform(row) for row in source['/tf_static']}
    desired = {'fisheye:1': T_pose_left,
               'fisheye:2': T_pose_left @ tf['t265_fisheye1', 't265_fisheye2'],
               'gyro:0': T_pose_left @ tf['t265_fisheye1', 't265_imu'],
               'accel:0': T_pose_left @ tf['t265_fisheye1', 't265_imu']}
    for key, value in desired.items():
        name, index = key.split(':')
        tm.set_extrinsics(getattr(rs.stream, name), int(index), rs.stream.pose, 0, extrinsics(rs, value))
    actual = read_calibration(profiles)
    for eye in (1, 2):
        intr = video_intrinsics(rs, source[f'/t265/fisheye{eye}/camera_info'])
        expected = {'width': intr.width, 'height': intr.height, 'model': str(intr.model),
                    'fx': intr.fx, 'fy': intr.fy, 'ppx': intr.ppx, 'ppy': intr.ppy, 'coeffs': list(intr.coeffs)}
        if not equivalent(actual['cameras'][str(eye)], expected):
            raise RuntimeError('Firmware camera calibration readback differs')
    for name in ('gyro', 'accel'):
        source_imu = source[f'/t265/{name}/imu_info']
        expected = {'data': np.asarray(source_imu['data']).reshape(3, 4).tolist(),
                    'noise_variances': source_imu['noise_variances'], 'bias_variances': source_imu['bias_variances']}
        if not equivalent(actual['imus'][name], expected):
            raise RuntimeError('Firmware IMU calibration readback differs')
    if not equivalent(actual['T_pose_sensor'], {key: value.tolist() for key, value in desired.items()}):
        raise RuntimeError('Firmware extrinsics readback differs')
    return actual


def run_case(rs, tm, sensor, profiles, bag, events, wheel, expected, label, with_wheel, output, capture_seconds=8):
    lookup = {(str_name, event['frame_number']): event for event in events
              for str_name, topic in RAW_KEYS.items() if event['topic'] == topic}
    origin = min(event['timestamp_ns'] for event in events)
    state = {'counts': Counter(), 'errors': [], 'poses': [], 'anchors_ms': [],
             'raw_last_time': {}, 'raw_last_number': {}, 'raw_last_source_ms': {},
             'raw_anomalies': [], 'late_raw_ms': [], 'wheel_send': [],
             'domains': set(), 'notifications': []}
    digesters = {key: hashlib.sha256() for key in RAW_KEYS}
    anchor_event, stop_event = threading.Event(), threading.Event()
    anchor = {}
    lock = threading.Lock()

    def callback(frame):
        # SDK dispatch can release the GIL during hashing and native calls.
        # Keep the measurement state consistent across concurrent callbacks.
        with lock:
            observe(frame)

    def observe(frame):
        try:
            now = time.monotonic()
            profile = frame.get_profile()
            key = str(profile.stream_type()).removeprefix('stream.') + ':' + str(profile.stream_index())
            stamp = frame.get_timestamp()
            domain = str(frame.get_frame_timestamp_domain())
            state['domains'].add(domain)
            if key == 'pose:0':
                pose = frame.as_pose_frame().get_pose_data()
                position = [pose.translation.x, pose.translation.y, pose.translation.z]
                q = [pose.rotation.x, pose.rotation.y, pose.rotation.z, pose.rotation.w]
                if not np.isfinite([stamp, *position, *q]).all():
                    raise RuntimeError('Non-finite firmware pose')
                state['poses'].append({'timestamp_ms': stamp, 'position': position, 'quaternion_xyzw': q,
                                       'confidence': pose.tracker_confidence, 'receive_monotonic_s': now,
                                       'frame_number': frame.get_frame_number(), 'timestamp_domain': domain})
                state['counts'][key] += 1
                return
            number = frame.get_frame_number()
            event = lookup.get((key, number))
            source_ms = (event['timestamp_ns'] - origin) * 1e-6 if event else None
            anomaly = raw_echo_anomaly(key, number, stamp, state['raw_last_number'].get(key, 0),
                state['raw_last_time'].get(key), source_ms, state['raw_last_source_ms'].get(key), domain)
            state['raw_last_number'][key] = number
            state['raw_last_time'][key] = stamp if np.isfinite(stamp) else None
            state['raw_last_source_ms'][key] = source_ms
            if anomaly:
                if len(state['raw_anomalies']) < 16:
                    state['raw_anomalies'].append(anomaly)
                    state['errors'].append('Raw firmware echo anomaly: ' + json.dumps(anomaly))
                return
            relative = (event['timestamp_ns'] - origin) * 1e-9
            if not anchor_event.is_set():
                anchor['host_origin_s'] = now - relative
                anchor_event.set()
            state['anchors_ms'].append(stamp - relative * 1000)
            state['late_raw_ms'].append((now - anchor['host_origin_s'] - relative) * 1000)
            if key.startswith('fisheye'):
                payload = np.asanyarray(frame.get_data())
                digesters[key].update(payload)
            else:
                motion = frame.as_motion_frame().get_motion_data()
                digesters[key].update(np.asarray([motion.x, motion.y, motion.z], dtype='<f4').tobytes())
            state['counts'][key] += 1
        except Exception as error:
            state['errors'].append(str(error))

    wheel_odometer = sensor.as_wheel_odometer()

    def feed():
        if not anchor_event.wait(5):
            state['errors'].append('No raw firmware echo anchor for wheel input')
            return
        for sample in wheel:
            due = anchor['host_origin_s'] + sample.timestamp_s
            if stop_event.wait(max(0., due - time.monotonic())):
                return
            begin = time.monotonic()
            vector = rs.vector()
            vector.x, vector.y, vector.z = sample.velocity
            try:
                accepted = wheel_odometer.send_wheel_odometry(sample.sensor_id, sample.sequence, vector)
                finish = time.monotonic()
                state['wheel_send'].append({'sequence': sample.sequence, 'timestamp_s': sample.timestamp_s,
                                            'transport_ok': accepted, 'lateness_ms': (begin - due) * 1000,
                                            'usb_completion_lateness_ms': (finish - due) * 1000,
                                            'call_ms': (finish - begin) * 1000})
                if not accepted:
                    raise RuntimeError('Wheel USB transport failed')
            except Exception as error:
                state['errors'].append(str(error))
                return

    def notification(value):
        if len(state['notifications']) < 64:
            state['notifications'].append({'category': str(value.get_category()),
                                            'severity': str(value.get_severity()),
                                            'description': value.get_description()})
        if value.get_category() == rs.notification_category.hardware_error:
            state['errors'].append(value.get_description())

    sensor.set_notifications_callback(notification)
    tm.enable_loopback(str(bag))
    opened = started = False
    thread = None
    try:
        sensor.open(list(profiles.values()))
        opened = True
        sensor.start(callback)
        started = True
        if with_wheel:
            thread = threading.Thread(target=feed, name='timestamped-wheel-input')
            thread.start()
        deadline = time.monotonic() + capture_seconds
        while time.monotonic() < deadline:
            time.sleep(.02)
            if state['errors']:
                break
    finally:
        stop_event.set()
        if thread:
            thread.join(3)
            if thread.is_alive():
                raise RuntimeError('Wheel input thread did not stop')
        if started:sensor.stop()
        if opened:sensor.close()
        tm.disable_loopback()
        measured_stage(output, label + '_clear_notifications', sensor.clear_notifications_callback)
    anchors = np.asarray(state.pop('anchors_ms'))
    state['sensor_origin_ms'] = float(np.median(anchors)) if len(anchors) else None
    state['raw_clock_origin_spread_ms'] = float(np.ptp(anchors)) if len(anchors) else None
    raw_end_s = max((event['timestamp_ns'] - origin) * 1e-9 for event in events)
    state['pose_timestamp_anomalies'] = pose_time_anomalies(state['poses'], state['sensor_origin_ms'], raw_end_s)
    if state['pose_timestamp_anomalies']:
        state['errors'].append('Firmware pose time gate failed: ' + json.dumps(state['pose_timestamp_anomalies']))
    state['raw_echo_sha256'] = {key: value.hexdigest() for key, value in digesters.items()}
    raw_match = all(state['counts'][key] == expected['raw_counts'][topic]
                    and state['raw_echo_sha256'][key] == expected['raw_sha256'][topic]
                    for key, topic in RAW_KEYS.items())
    lateness = [row['lateness_ms'] for row in state['wheel_send']]
    completion = [row['usb_completion_lateness_ms'] for row in state['wheel_send']]
    calls = [row['call_ms'] for row in state['wheel_send']]
    state.update(label=label, with_wheel=with_wheel, raw_echo_matches=raw_match,
                 wheel_samples_expected=len(wheel) if with_wheel else 0,
                 wheel_lateness_p95_ms=float(np.percentile(lateness, 95)) if lateness else None,
                 wheel_lateness_max_ms=max(lateness) if lateness else None,
                 wheel_usb_completion_lateness_p95_ms=float(np.percentile(completion, 95)) if completion else None,
                 wheel_usb_completion_lateness_max_ms=max(completion) if completion else None,
                 wheel_usb_call_p95_ms=float(np.percentile(calls, 95)) if calls else None,
                 wheel_usb_call_max_ms=max(calls) if calls else None)
    state['domains'] = sorted(state['domains'])
    state['status'] = ('PASS_CAPTURE' if raw_match and not state['errors'] and state['counts']['pose:0'] > 0
                       and len(state['domains']) == 1 and state['raw_clock_origin_spread_ms'] < 2
                       and (not with_wheel or len(state['wheel_send']) == len(wheel)
                            and all(row['transport_ok'] for row in state['wheel_send'])
                            and state['wheel_usb_completion_lateness_max_ms'] <= 20) else 'FAIL')
    (output / (label + '.json')).write_text(json.dumps(state, indent=2, allow_nan=False) + '\n')
    return state


def evaluate_cases(output, result, truth, origin_ns, T_base_pose, raw_end_s):
    gt_times, gt = [], []
    for row in truth:
        if row['header']['frame'] != 'gt_map' or row['child'] != 'base_link':
            raise ValueError('Expected independent mocap gt_map -> base_link')
        gt_times.append((row['header']['stamp_ns'] - origin_ns) * 1e-9)
        gt.append(transform(row) @ T_base_pose)
    trajectories = {}
    for case in result['cases']:
        raw = json.loads((output / (case['label'] + '.json')).read_text())
        times, values = [], []
        for row in raw['poses']:
            relative = (row['timestamp_ms'] - raw['sensor_origin_ms']) * .001
            if row['confidence'] < 2 or not .75 <= relative <= raw_end_s:
                continue
            t = np.eye(4)
            t[:3, :3] = quaternion_matrix(row['quaternion_xyzw'])
            t[:3, 3] = row['position']
            times.append(relative)
            values.append(t)
        if len(times) < 100:
            raise ValueError('Insufficient new firmware poses with confidence>=2 in the raw/GT interval')
        trajectories[case['label']] = (np.asarray(times), np.asarray(values))
    start = max(times[0] for times, _ in trajectories.values())
    finish = min(times[-1] for times, _ in trajectories.values())
    grid = np.arange(start, finish, .02)
    aligned, all_valid = {}, np.ones(len(grid), dtype=bool)
    for label, (times, values) in trajectories.items():
        aligned[label], valid = interpolate(times, values, grid)
        all_valid &= valid
    _, valid_gt = interpolate(gt_times, gt, grid)
    all_valid &= valid_gt
    common_candidates = len(grid)
    grid = grid[all_valid]
    if len(grid) < 100 or grid[-1] - grid[0] < 2:
        raise ValueError('Insufficient common independently associated interval')
    aligned = {label: values[all_valid] for label, values in aligned.items()}
    scores = {label: metrics(grid, values, gt_times, gt) for label, values in aligned.items()}
    differences = {}
    for cycle in range(1, 1 + len(result['cases']) // 2):
        differences[f'raw_vs_wheel_{cycle}'] = metrics(grid, aligned[f'wheel-{cycle}'],
                                                     grid, aligned[f'raw-{cycle}'])
    raw_repeat = wheel_repeat = None
    if len(result['cases']) == 4:
        raw_repeat = metrics(grid, aligned['raw-2'], grid, aligned['raw-1'])
        wheel_repeat = metrics(grid, aligned['wheel-2'], grid, aligned['wheel-1'])
    repeat_noise = max(value['first_pose_alignment_ate_rmse_m'] for value in (raw_repeat, wheel_repeat) if value) if raw_repeat else None
    cross = [value['first_pose_alignment_ate_rmse_m'] for value in differences.values()]
    threshold = max(.001, 3 * repeat_noise) if repeat_noise is not None else None
    effect = ('PASS_REPEAT_PILOT' if threshold is not None and min(cross) > threshold else 'NOT_ESTABLISHED')
    def median(arm, field):
        return float(np.median([value[field] for label, value in scores.items() if label.startswith(arm + '-')]))
    return {'groundtruth': 'Official Office OptiTrack mocap; gt_map -> base_link transformed to the chosen pose gauge',
            'common_grid_hz': 50, 'common_poses': len(grid),
            'common_candidate_poses': common_candidates, 'excluded_common_associations': common_candidates - len(grid), 'common_interval_s': [float(grid[0]), float(grid[-1])],
            'confidence_filter': 'Vendor category>=2; not calibrated uncertainty', 'warmup_excluded_s': .75,
            'gt_metrics': scores, 'raw_wheel_differences': differences,
            'raw_repeat_difference': raw_repeat, 'wheel_repeat_difference': wheel_repeat,
            'firmware_wheel_effect': effect, 'effect_threshold_m': threshold,
            'effect_rule': 'Before trial: each paired first-pose-aligned difference>max(1mm,3x maximum repeat difference); pilot heuristic, not a significance test',
            'wheel_minus_raw_median_ate_rmse_m': median('wheel', 'ate_rmse_m') - median('raw', 'ate_rmse_m'),
            'wheel_minus_raw_median_rpe_translation_rmse_m': median('wheel', 'rpe_translation_rmse_m') - median('raw', 'rpe_translation_rmse_m'),
            'limitations': [f'One{raw_end_s:.3f}s sequence and two repeats per arm do not establish general accuracy improvement',
                           'Wheel timestamp is paced against raw echo; SDK firmware timestamps wheel packets on receipt',
                           'Dataset extrinsic calibration uncertainty and temperature samples are not fully characterized']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--read-only', action='store_true')
    p.add_argument('--verified-bag', type=Path)
    p.add_argument('--save-verified-bag', type=Path)
    p.add_argument('--arm-label', choices=('raw-1', 'wheel-1', 'raw-2', 'wheel-2'),
                   help='Capture one isolated condition; evaluate the four saved arms offline')
    p.add_argument('--verify-restored', type=Path, help='Read-only comparison against an earlier private calibration snapshot')
    p.add_argument('--apply-runtime-calibration', action='store_true')
    p.add_argument('--reset-runtime-on-close', action='store_true')
    p.add_argument('--cycles', type=int, choices=(1, 2), default=2)
    p.add_argument('--reset-between-arms', action='store_true',
                   help='Restore calibration/options, normal runtime reset, same identity/readback and reapply source for each arm')
    p.add_argument('--diagnostic-zero-wheel', action='store_true',
                   help='Positive control only: synthetic zero velocities at actual encoder timestamps; never real encoder validation')
    p.add_argument('--wheel-variance', type=float, default=.004445126050420168)
    args = p.parse_args()
    if args.save_verified_bag and not args.read_only:
        p.error('Input hash proof is created only during read-only preparation')
    if args.arm_label and (args.read_only or args.reset_between_arms):
        p.error('Single arm requires experiment mode with one final cleanup/reset')
    if args.read_only and args.diagnostic_zero_wheel:
        p.error('Synthetic diagnostic control requires experiment mode')
    args.output.resolve().relative_to(Path('private').resolve())
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    if not args.read_only and not (args.apply_runtime_calibration and args.reset_runtime_on_close):
        p.error('Physical experiment requires explicit volatile-calibration and cleanup flags')
    expected = json.loads((args.input / 'raw-input.json').read_text())
    bag = args.input / 'raw-input.bag'
    if expected['status'] != 'PASS_HOST_RAW_CONVERSION' or expected.get('recorded_pose_profiles') != 0:
        raise ValueError('Verified pose-free raw SDK bag required')
    input_identity = verify_bag(bag, expected['bag_sha256'], args.verified_bag, args.save_verified_bag)
    source = json.loads((args.input / 'calibration.json').read_text())
    events = json.loads((args.input / 'events.json').read_text())
    raw_duration = (max(e['timestamp_ns'] for e in events) - expected['raw_origin_ns']) * 1e-9
    if not 0 < raw_duration <= 60:
        raise ValueError('Public firmware trials are limited to60s raw input')
    capture_seconds = max(8., raw_duration + 2)
    wheel = encoder_samples(json.loads((args.input / 'wheel.json').read_text()), expected['raw_origin_ns'])
    if args.diagnostic_zero_wheel:
        wheel = [replace(sample, velocity=(0., 0., 0.)) for sample in wheel]
    truth = json.loads((args.input / 'groundtruth.json').read_text())
    import pyrealsense2 as rs
    if not args.read_only:
        # Native diagnostics stay in the newly created private experiment dir.
        rs.log_to_file(rs.log_severity.info, str(args.output / 'firmware-sdk.log'))
    context, device, camera_identity = select_t265(rs)
    tm, sensor = device.as_tm2(), device.first_pose_sensor()
    profiles = profiles_by_key(sensor)
    original = read_calibration(profiles)
    (args.output / 'original-calibration.json').write_text(json.dumps(original, indent=2) + '\n')
    T_pose_left = np.asarray(original['T_pose_sensor']['fisheye:1'])
    transforms = {(row['header']['frame'], row['child']): transform(row) for row in source['/tf_static']}
    T_pose_base = T_pose_left @ np.linalg.inv(transforms['base_link', 't265_fisheye1'])
    config = WheelCalibration(T_pose_base, args.wheel_variance).as_bytes()
    (args.output / 'wheel-config.json').write_bytes(config)
    result = {'status': 'RUNNING', 'bag_sha256': expected['bag_sha256'],
              'camera_identity_sha256': camera_identity, 'recorded_pose_forwarded': False,
              'wheel_source': ('SYNTHETIC ZERO diagnostic positive control at original encoder timestamps; not actual encoder validation'
                               if args.diagnostic_zero_wheel else 'OpenLORIS /odom.twist.linear; actual encoder-derived base_link velocity'),
              'comparison_kind': 'synthetic_zero_positive_control' if args.diagnostic_zero_wheel else 'actual_encoder',
              'wheel_variance': args.wheel_variance,
              'wheel_variance_provenance': ('Declared SDK documentation/example value; dataset covariance is all-zero/unknown'
                                            if args.wheel_variance in (.004445126050420168, .00004445126050420168)
                                            else 'Explicit pilot weight; dataset covariance is all-zero/unknown'),
              'source_pose_frame': 'Virtual pose gauge uses the physical original T_pose_left; all other source sensors/GT transformed consistently',
              'calibration_changes': 'Volatile DEV_SET only; no DEV_WRITE_CONFIGURATION/EEPROM',
              'wheel_config_sha256': hashlib.sha256(config).hexdigest(),
              'T_base_pose': np.linalg.inv(T_pose_base).tolist(),
              'cases': [], 'cleanup_errors': [], 'calibration_restored': False}
    result.update(reset_between_arms=args.reset_between_arms, arm_label=args.arm_label,
                  capture_seconds=capture_seconds, normal_runtime_reset_count=0,
                  arm_isolation_checks=[])
    if args.read_only:
        result.update(status='PASS_READ_ONLY', calibration_changes=False)
        if args.verify_restored:
            saved = json.loads(args.verify_restored.read_text())
            result['independent_restoration_readback'] = equivalent(saved, original)
            if not result['independent_restoration_readback']:result['status'] = 'FAIL_RESTORE_READBACK'
        (args.output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        print('WHEEL_LOOPBACK_RESULT=' + json.dumps(result), flush=True)
        return 0 if result['status'] == 'PASS_READ_ONLY' else 2
    names = ('enable_map_preservation', 'enable_mapping', 'enable_relocalization',
             'enable_pose_jumping', 'enable_dynamic_calibration')
    options = [getattr(rs.option, name) for name in names]
    saved_options = {option: sensor.get_option(option) for option in options}
    option_rollback = []
    touched = False

    def stop_signal(signum, frame):raise TimeoutError('Bounded firmware experiment interrupted')
    signal.signal(signal.SIGTERM, stop_signal)
    try:
        touched = True  # Register rollback before the first write, including partial failures.
        actual = measured_stage(args.output, 'apply_source_calibration', configure_runtime,
                                rs, tm, profiles, source, T_pose_left)
        (args.output / 'applied-calibration.json').write_text(json.dumps(actual, indent=2) + '\n')
        result['source_calibration_readback'] = 'PASS'
        measured_stage(args.output, 'disable_tracking_flags', configure_tracking_options,
                       rs, sensor, dict.fromkeys(names, False), option_rollback)
        # The SDK hides dependent getters once mapping is disabled. Report that
        # explicitly instead of querying an unavailable option or fabricating0.
        result['tracking_options_during_capture'] = {
            'requested': dict.fromkeys(names, False),
            'readable': {name: sensor.get_option(getattr(rs.option, name))
                         for name in names if sensor.supports(getattr(rs.option, name))},
            'unavailable_after_parent_change': [name for name in names
                                               if not sensor.supports(getattr(rs.option, name))]}
        # Keep calibration identical for both arms; raw-only receives no wheel
        # measurements. The firmware provides no config acknowledgment.
        result['wheel_config_transport_ok'] = measured_stage(args.output, 'load_wheel_config',
            sensor.as_wheel_odometer().load_wheel_odometery_config, list(config))
        if not result['wheel_config_transport_ok']:raise RuntimeError('Wheel config transport failed')
        arms = ([(args.arm_label, args.arm_label.startswith('wheel-'))] if args.arm_label else
                [(f'{name}-{cycle+1}', active) for cycle in range(args.cycles)
                 for name, active in (('raw', False), ('wheel', True))])
        for case_label, enabled in arms:
            if args.reset_between_arms and result['cases']:
                isolation_errors = measured_stage(args.output, 'isolation_restore_calibration',
                                                   restore_calibration, rs, tm, original)
                isolation_errors.extend(measured_stage(args.output, 'isolation_restore_flags',
                                                        restore_tracking_options, option_rollback))
                restored = equivalent(original, read_calibration(profiles))
                flags_restored = all(sensor.get_option(option) == value for option, value in saved_options.items())
                check = {'after': result['cases'][-1]['label'], 'calibration_restored': restored,
                         'tracking_options_restored': flags_restored, 'errors': isolation_errors}
                result['arm_isolation_checks'].append(check)
                if isolation_errors or not restored or not flags_restored:
                    raise RuntimeError('Calibration/option restoration failed before isolated arm reset')
                measured_stage(args.output, 'isolation_runtime_reset', device.hardware_reset)
                result['normal_runtime_reset_count'] += 1
                touched = False
                held = dict(profiles=profiles, sensor=sensor, tm=tm, device=device, context=context)
                profiles = sensor = tm = device = context = None
                release_native_handles(args.output, held, 'isolation')
                measured_stage(args.output, 'isolation_collect_cycles', gc.collect)
                context, device, identity = measured_stage(args.output, 'isolation_reconnect',
                                                           select_t265, rs, camera_identity)
                tm, sensor = device.as_tm2(), device.first_pose_sensor()
                profiles = profiles_by_key(sensor)
                touched = True
                check['fresh_original_calibration_readback'] = equivalent(original, read_calibration(profiles))
                if not check['fresh_original_calibration_readback']:
                    raise RuntimeError('Original calibration differs after runtime reset')
                measured_stage(args.output, 'isolation_reapply_calibration', configure_runtime,
                               rs, tm, profiles, source, T_pose_left)
                check['source_calibration_reapplied_readback'] = 'PASS'
                measured_stage(args.output, 'isolation_disable_tracking_flags', configure_tracking_options,
                               rs, sensor, dict.fromkeys(names, False), option_rollback)
                check['wheel_config_transport_ok'] = measured_stage(args.output, 'isolation_load_wheel_config',
                    sensor.as_wheel_odometer().load_wheel_odometery_config, list(config))
                if not check['wheel_config_transport_ok']:
                    raise RuntimeError('Isolated arm wheel configuration transport failed')
            case = measured_stage(args.output, 'capture_' + case_label, run_case,
                                  rs, tm, sensor, profiles, bag, events, wheel, expected,
                                  case_label, enabled, args.output, capture_seconds,
                                  expected_seconds=capture_seconds)
            result['cases'].append({key: value for key, value in case.items() if key not in ('poses', 'late_raw_ms', 'wheel_send')})
            (args.output / 'progress.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
            print('WHEEL_CASE=' + json.dumps(result['cases'][-1]), flush=True)
            if case['status'] != 'PASS_CAPTURE':raise RuntimeError('Physical capture/clock/transport gate failed')
            if bag_identity(bag) != input_identity:
                raise RuntimeError('Raw bag identity changed during physical capture')
        if args.arm_label:
            result['status'] = 'CAPTURED_ARM'
        else:
            result['evaluation'] = measured_stage(args.output, 'independent_gt_evaluation', evaluate_cases,
                                                  args.output, result, truth, expected['raw_origin_ns'],
                                                  np.linalg.inv(T_pose_base), max((event['timestamp_ns'] - expected['raw_origin_ns']) * 1e-9 for event in events))
            result['evaluation']['comparison_kind'] = result['comparison_kind']
            result['status'] = 'CAPTURED_COMPARISON'
    except Exception as error:
        result.update(status='FAIL', error=str(error))
    finally:
        if touched:
            result['cleanup_errors'].extend(measured_stage(args.output, 'final_restore_calibration',
                                                           restore_calibration, rs, tm, original))
            try:
                result['calibration_restored'] = equivalent(original, read_calibration(profiles))
            except Exception as error:result['cleanup_errors'].append(str(error))
        result['cleanup_errors'].extend(measured_stage(args.output, 'final_restore_tracking_flags',
                                                       restore_tracking_options, option_rollback))
        result['tracking_options_restored'] = (sensor is not None and
            all(sensor.get_option(option) == value for option, value in saved_options.items()))
        if args.reset_runtime_on_close and result['calibration_restored'] and not result['cleanup_errors']:
            try:
                measured_stage(args.output, 'final_runtime_reset', device.hardware_reset)
                result['normal_volatile_reset_requested'] = True
                result['normal_runtime_reset_count'] += 1
                held = dict(profiles=profiles, sensor=sensor, tm=tm, device=device, context=context)
                profiles = sensor = tm = device = context = None
                release_native_handles(args.output, held, 'final')
                measured_stage(args.output, 'final_collect_cycles', gc.collect)
            except Exception as error:result['cleanup_errors'].append(str(error))
        if result['cleanup_errors'] or not result['calibration_restored']:
            result['status'] = 'FAIL_RESTORE'
        (args.output / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
        print('WHEEL_LOOPBACK_RESULT=' + json.dumps(result), flush=True)
    return 0 if result['status'] in ('CAPTURED_COMPARISON', 'CAPTURED_ARM') else 2


if __name__ == '__main__':raise SystemExit(main())
