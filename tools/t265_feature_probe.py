#!/usr/bin/env python3
"""Bounded real T265 Python/API probe. Payloads, map and node coordinates stay private."""
import argparse
import collections
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import time
import uuid

from t265_reborn.sdk import SDKSource
from t265_reborn.recording import Recorder


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--seconds', type=int, choices=range(5, 46), default=10)
    p.add_argument('--map-roundtrip', action='store_true',
                   help='Requires separate approval: import may replace an existing imported map; create/remove one temporary node')
    p.add_argument('--import-map', type=Path, help='Explicit existing private map for the approved roundtrip')
    p.add_argument('--import-map-sha256', help='Expected SHA256 of that existing map')
    p.add_argument('--relocalization-seconds', type=int, choices=range(4, 31), default=4)
    a = p.parse_args()
    import_blob = None
    if a.map_roundtrip:
        if not a.import_map or not a.import_map_sha256:
            p.error('Map mutation requires an explicit private file and expected SHA256')
        path = a.import_map.resolve(strict=True)
        path.relative_to(Path('private').resolve())
        if not 0 < path.stat().st_size <= 64 * 1024 * 1024:
            p.error('Map size outside probe budget')
        import_blob = path.read_bytes()
        if hashlib.sha256(import_blob).hexdigest() != a.import_map_sha256:
            p.error('Map SHA256 mismatch')
    elif a.import_map or a.import_map_sha256:
        p.error('An import file requires the separately approved --map-roundtrip')
    output = a.output.resolve()
    output.relative_to(Path('private').resolve())
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = {'scope': 'WSL real API behavior; no position accuracy claim', 'checks': {}}
    frames = []
    pose_sensor = None
    static_created = False
    node = 'reborn-probe-' + uuid.uuid4().hex
    try:
        import pyrealsense2 as rs
        rs.log_to_file(rs.log_severity.warn, str(output / 'sdk.log'))
        with SDKSource(wait_s=10, queue_size=8) as source:
            sensor = source.device.first_pose_sensor()
            pose_sensor = sensor.as_pose_sensor()
            result['checks']['pose_extension'] = bool(pose_sensor)
            result['checks']['wheel_extension'] = bool(sensor.as_wheel_odometer())
            result['wheel_fusion'] = 'BLOCKED: no measured external wheel input/calibration'
            result['options'] = {}
            for option in sensor.get_supported_options():
                limits = sensor.get_option_range(option)
                result['options'][str(option)] = {'value': sensor.get_option(option), 'min': limits.min,
                    'max': limits.max, 'step': limits.step, 'read_only_streaming': sensor.is_option_read_only(option)}
            result['calibration_sha256'] = source.calibration.digest
            motion = {}
            for profile in sensor.get_stream_profiles():
                if profile.is_motion_stream_profile():
                    k = profile.as_motion_stream_profile().get_motion_intrinsics()
                    motion[str(profile.stream_type())] = {'data': [[float(v) for v in row] for row in k.data],
                        'noise_variances': [float(v) for v in k.noise_variances],
                        'bias_variances': [float(v) for v in k.bias_variances]}
            result['motion_calibration'] = motion
            confidence = collections.Counter()
            start = time.monotonic()
            static_attempted = False
            for frame in source:
                if len(frames) < 150:
                    frames.append(frame)  # Owned image arrays; at most203,520,000 image bytes.
                if frame.pose:
                    confidence[frame.pose.confidence] += 1
                    if a.map_roundtrip and frame.pose.confidence == 3 and not static_attempted:
                        static_attempted = True
                        position, orientation = rs.vector(), rs.quaternion()
                        position.x, position.y, position.z = .1, -.2, .3
                        orientation.w = 1.
                        static_created = pose_sensor.set_static_node(node, position, orientation)
                        check = {'set': static_created}
                        if static_created:
                            got, actual, rotation = pose_sensor.get_static_node(node)
                            check['get'] = got
                            check['position_max_abs_error'] = max(abs(x-y) for x,y in zip(
                                (actual.x, actual.y, actual.z), (.1, -.2, .3))) if got else None
                            check['finite_orientation'] = all(math.isfinite(v) for v in (rotation.x, rotation.y, rotation.z, rotation.w)) if got else False
                            check['remove'] = pose_sensor.remove_static_node(node)
                            static_created = not check['remove']
                        result['checks']['static_node'] = check
                if time.monotonic() - start >= a.seconds:
                    break
            if not static_attempted:
                result['checks']['static_node'] = ('BLOCKED: tracker confidence did not reach3' if a.map_roundtrip
                                                   else 'NOT_TESTED: separate mutation approval required')
            result.update(observation_seconds=time.monotonic()-start, received_counts=dict(source.received_counts),
                          dropped=source.dropped, callback_max_ms=source.callback_max_ms,
                          confidence_counts=dict(confidence), discontinuities=list(source.discontinuities))
        # Sensor callbacks are stopped before compression/disk writes or map transfer.
        with Path('private/t265-collector.lock').open('a') as lease:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if static_created:
                result['static_node_cleanup_retry'] = pose_sensor.remove_static_node(node)
                static_created = not result['static_node_cleanup_retry']
            blob = bytes(pose_sensor.export_localization_map())
            if not blob:
                result['checks']['map_export'] = 'FAIL_EMPTY'
            elif len(blob) > 64 * 1024 * 1024:
                raise RuntimeError('Map exceeds64MiB local probe budget')
            else:
                (output / 'localization-map.bin').write_bytes(blob)
                os.chmod(output / 'localization-map.bin', 0o600)
                result['checks']['map_export'] = {'bytes': len(blob), 'sha256': hashlib.sha256(blob).hexdigest()}
                notices, poses = [], []
                if a.map_roundtrip:
                    sensor.set_notifications_callback(lambda n: notices.append(str(n.get_category())))
                    result['imported_map_sha256'] = hashlib.sha256(import_blob).hexdigest()
                    result['checks']['map_import_verified_file'] = pose_sensor.import_localization_map(list(import_blob))
                else:
                    result['checks']['map_import_verified_file'] = 'NOT_TESTED: separate mutation approval required'
                # Observe a fresh pose-only session after importing the verified file.
                profiles = [x for x in sensor.get_stream_profiles() if x.stream_type() == rs.stream.pose]
                if a.map_roundtrip:
                    sensor.open(profiles)
                    try:
                        sensor.start(lambda f: poses.append(f.as_pose_frame().get_pose_data().tracker_confidence))
                        try:
                            time.sleep(a.relocalization_seconds)
                        finally:
                            sensor.stop()
                    finally:
                        sensor.close()
                    result['checks']['post_import_pose_count'] = len(poses)
                    result['post_import_observation_seconds'] = a.relocalization_seconds
                    result['post_import_confidence_counts'] = dict(collections.Counter(poses))
                    result['checks']['relocalization_notification_observed'] = str(rs.notification_category.pose_relocalization) in notices
                    result['notifications'] = notices
        with Recorder(output / 'neutral-recording', source.calibration) as recorder:
            for frame in frames:
                recorder.append(frame)
        result['neutral_recorded_pairs'] = len(frames)
        result['neutral_buffered_image_bytes'] = sum(f.left.nbytes + f.right.nbytes for f in frames)
        result['status'] = 'MEASURED'  # Individual checks, not blanket functional parity.
    except Exception as error:
        result.update(status='FAIL', error=str(error))
    finally:
        if static_created and pose_sensor:
            try:
                result['static_node_final_cleanup'] = pose_sensor.remove_static_node(node)
                if not result['static_node_final_cleanup']:
                    result['status'] = 'FAIL'
                    result['static_node_cleanup_error'] = 'Temporary node removal returned false'
            except Exception as error:
                result['status'] = 'FAIL'
                result['static_node_cleanup_error'] = str(error)
        (output / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
        print(json.dumps({'status': result.get('status'), 'checks': result['checks'],
                          'neutral_recorded_pairs': result.get('neutral_recorded_pairs')}))
    return 0 if result.get('status') == 'MEASURED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
