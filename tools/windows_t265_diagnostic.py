#!/usr/bin/env python3
"""Temporary Windows reference probe. The product runtime remains in WSL."""
import argparse
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import sys
import threading
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--run', action='store_true', help='Initialize and stream the actual T265')
    parser.add_argument('--reset-only', action='store_true', help='Restart volatile device runtime through the official SDK, then exit')
    parser.add_argument('--seconds', type=int, default=10, choices=range(1, 16))
    parser.add_argument('--record', action='store_true', help='Save at most five seconds to private SDK bag')
    parser.add_argument('--buffered-record', action='store_true', help='Copy at most five seconds/256MiB into RAM, then save private raw input')
    parser.add_argument('--sdk-log-level', choices=['debug', 'warning'], default='debug')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('This is a Windows diagnostic, not the WSL runtime')
    if (args.record or args.buffered_record) and not args.run:
        parser.error('Recording requires --run')
    if args.reset_only and (not args.run or args.record or args.buffered_record):
        parser.error('Reset requires --run and cannot be combined with recording')
    if args.record and args.buffered_record:
        parser.error('Choose one recording method')
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    output.relative_to((root / 'private').resolve())
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    sys.path.insert(0, str(args.sdk_root.resolve()))
    import pyrealsense2 as rs
    sdk_version = version('pyrealsense2')
    if sdk_version != '2.50.0.3812':
        raise RuntimeError('Unexpected diagnostic SDK version')
    result = {'scope': 'WINDOWS_REFERENCE_ONLY', 'sdk': sdk_version,
              'python': sys.version.split()[0], 'status': 'IMPORT_PASS_NO_DEVICE_ACCESS',
              'streams': {}, 'cleanup_errors': []}
    if not args.run:
        # Constructors only: no context, query, firmware initialization, or sensor access.
        pose = rs.pose()
        assert hasattr(pose, 'tracker_confidence')
        result['device_access'] = False
        (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result))
        return 0

    def watchdog_expired():
        (output / 'watchdog-timeout.json').write_text(json.dumps({'status': 'TIMEOUT', 'seconds': 55}))
        os._exit(124)

    watchdog = threading.Timer(55, watchdog_expired)
    watchdog.daemon = True
    watchdog.start()
    context = device = active = recorder = None
    opened, running = [], []
    lock = threading.Lock()
    errors = []
    buffered_images, buffered_events = [], []
    buffered_bytes = 0
    bag = output / 'capture.bag'
    try:
        result['sdk_log_level'] = args.sdk_log_level
        severity = rs.log_severity.warn if args.sdk_log_level == 'warning' else rs.log_severity.debug
        rs.log_to_file(severity, str(output / 'sdk.log'))
        context = rs.context()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            targets = [d for d in context.query_devices()
                       if d.supports(rs.camera_info.product_id)
                       and d.get_info(rs.camera_info.product_id).upper() == '0B37']
            if len(targets) > 1:
                raise RuntimeError('Multiple T265 devices: refusing ambiguous collection')
            if targets:
                device = targets[0]
                break
            time.sleep(.2)
        if device is None:
            raise RuntimeError('No T265 accessible to Windows SDK')
        if args.reset_only:
            device.hardware_reset()  # Vendor runtime reset, not factory calibration or flash.
            result['status'] = 'RESET_SENT_NOT_VALIDATED'
            result['scope'] = 'T265_SDK_VOLATILE_RUNTIME_RESTART'
            targets.clear()
            device = context = None
            watchdog.cancel()
            (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
            print(json.dumps({'status': result['status']}))
            return 0
        active = device
        if args.record:
            recorder = rs.recorder(str(bag), device, False)
            active = recorder
        profiles = []
        profile_objects = {}
        result['frame_queues'] = []
        for sensor in active.query_sensors():
            chosen, seen = [], set()
            for p in sensor.get_stream_profiles():
                key = (p.stream_type(), p.stream_index())
                if key in seen or key[0] not in (rs.stream.pose, rs.stream.fisheye, rs.stream.gyro, rs.stream.accel):
                    continue
                seen.add(key)
                profile_objects[key] = p
                chosen.append(p)
                profiles.append({'stream': str(key[0]), 'index': key[1], 'fps': p.fps(), 'format': str(p.format())})
            if chosen:
                if args.record and sensor.supports(rs.option.frames_queue_size) and not sensor.is_option_read_only(rs.option.frames_queue_size):
                    before = sensor.get_option(rs.option.frames_queue_size)
                    limits = sensor.get_option_range(rs.option.frames_queue_size)
                    requested = min(64, limits.max)
                    if requested > before:
                        sensor.set_option(rs.option.frames_queue_size, requested)
                    result['frame_queues'].append({'before': before, 'during_recording': sensor.get_option(rs.option.frames_queue_size)})
                sensor.open(chosen)
                opened.append(sensor)
        result['profiles'] = profiles
        if args.buffered_record:
            def intrinsics(p):
                k=p.as_video_stream_profile().get_intrinsics()
                return dict(width=k.width, height=k.height, fx=k.fx, fy=k.fy,
                            ppx=k.ppx, ppy=k.ppy, model=str(k.model), coeffs=list(k.coeffs))
            def extrinsics(p, q):
                e=p.get_extrinsics_to(q)
                return dict(rotation_column_major=list(e.rotation), translation=list(e.translation))
            left=profile_objects[(rs.stream.fisheye, 1)]
            right=profile_objects[(rs.stream.fisheye, 2)]
            pose_profile=profile_objects[(rs.stream.pose, 0)]
            result['raw_calibration']={'left':intrinsics(left), 'right':intrinsics(right),
                'right_from_left':extrinsics(left,right), 'pose_from_left':extrinsics(left,pose_profile)}
        result['scope_limits'] = 'Stream presence, ordering, finite fields and cleanup; gaps are measured separately, not an accuracy or lossless-recording claim'

        def receive(frame):
            nonlocal buffered_bytes
            try:
                profile = frame.get_profile()
                key = str(profile.stream_type()) + ':' + str(profile.stream_index())
                timestamp = frame.get_timestamp()
                sequence = frame.get_frame_number()
                finite = math.isfinite(timestamp)
                event={'stream':key, 'timestamp_ms':timestamp, 'sequence':sequence,
                       'clock':str(frame.get_frame_timestamp_domain())}
                pixels=None
                if frame.is_pose_frame():
                    p = frame.as_pose_frame().get_pose_data()
                    for v in (p.translation, p.velocity, p.acceleration, p.angular_velocity, p.angular_acceleration):
                        finite = finite and all(math.isfinite(x) for x in (v.x, v.y, v.z))
                    finite = finite and all(math.isfinite(x) for x in (p.rotation.x, p.rotation.y, p.rotation.z, p.rotation.w))
                    if args.buffered_record:
                        event['pose']={name:[getattr(p,name).x,getattr(p,name).y,getattr(p,name).z]
                            for name in ('translation','velocity','acceleration','angular_velocity','angular_acceleration')}
                        event['pose'].update(rotation=[p.rotation.x,p.rotation.y,p.rotation.z,p.rotation.w],
                                             tracker_confidence=p.tracker_confidence,mapper_confidence=p.mapper_confidence)
                elif frame.is_motion_frame():
                    v = frame.as_motion_frame().get_motion_data()
                    finite = finite and all(math.isfinite(x) for x in (v.x, v.y, v.z))
                    if args.buffered_record:event['xyz']=[v.x,v.y,v.z]
                elif args.buffered_record and frame.is_video_frame():
                    video=frame.as_video_frame()
                    event.update(width=video.get_width(),height=video.get_height(),stride=video.get_stride_in_bytes())
                    pixels=bytes(frame.get_data())
                with lock:
                    if args.buffered_record:
                        if pixels is not None:
                            if buffered_bytes+len(pixels)>256*1024*1024:
                                raise RuntimeError('Buffered recording exceeds 256MiB image budget')
                            buffered_bytes+=len(pixels)
                            event['file']=f'image-{len(buffered_images):06d}.y8'
                            buffered_images.append((event['file'],pixels))
                        if len(buffered_events)>=10000:
                            raise RuntimeError('Buffered recording exceeds 10000-event budget')
                        buffered_events.append(event)
                    s = result['streams'].setdefault(key, {'count': 0, 'first_ms': timestamp, 'last_ms': timestamp,
                                                          'last_sequence': 0, 'reordered': 0, 'nonfinite': 0,
                                                          'sequence_gaps': 0})
                    if s['count'] and (timestamp < s['last_ms'] or sequence <= s['last_sequence']):
                        s['reordered'] += 1
                    if s['count'] and sequence > s['last_sequence'] + 1:
                        s['sequence_gaps'] += sequence - s['last_sequence'] - 1
                    s['count'] += 1
                    s['last_ms'], s['last_sequence'] = timestamp, sequence
                    s['nonfinite'] += not finite
            except Exception as error:
                with lock:
                    if len(errors) < 8:
                        errors.append(str(error))

        for sensor in opened:
            sensor.start(receive)
            running.append(sensor)
        duration = min(args.seconds, 5) if args.record or args.buffered_record else args.seconds
        start = time.monotonic()
        while time.monotonic() - start < duration:
            if args.record and bag.exists() and bag.stat().st_size >= 256 * 1024 * 1024:
                raise RuntimeError('Recording reached 256MiB stop threshold')
            time.sleep(.05)
        result['observation_seconds'] = time.monotonic() - start
        result['status'] = 'OBSERVED'
    except Exception as error:
        result.update(status='FAIL_WINDOWS_REFERENCE', error=str(error))
    finally:
        for sensor in running:
            try:
                sensor.stop()
            except Exception as error:
                result['cleanup_errors'].append('stop: ' + str(error))
        for sensor in opened:
            try:
                sensor.close()
            except Exception as error:
                result['cleanup_errors'].append('close: ' + str(error))
        running.clear()
        opened.clear()
        sensor = active = recorder = device = context = None
    result['callback_errors'] = errors
    if args.buffered_record:
        # Disk writes begin only after all sensor callbacks are stopped.
        for name, pixels in buffered_images:
            (output/name).write_bytes(pixels)
        files={name:hashlib.sha256(pixels).hexdigest() for name,pixels in buffered_images}
        raw={'schema':1,'calibration':result.get('raw_calibration'),
             'events':buffered_events,'image_sha256':files,
             'provenance':'actual-t265-windows-buffered-five-second-diagnostic'}
        (output/'raw-capture.json').write_text(json.dumps(raw,allow_nan=False)+'\n')
        result.update(buffered_bytes=buffered_bytes,buffered_events=len(buffered_events),buffered_images=len(buffered_images))
    expected = {'stream.fisheye:1', 'stream.fisheye:2', 'stream.pose:0', 'stream.gyro:0', 'stream.accel:0'}
    if result['status'] == 'OBSERVED':
        passed = (set(result['streams']) == expected and not errors and not result['cleanup_errors']
                  and all(s['count'] > 0 and s['nonfinite'] == 0 and s['reordered'] == 0 for s in result['streams'].values()))
        result['status'] = 'PASS_WINDOWS_REFERENCE' if passed else 'FAIL_WINDOWS_REFERENCE'
    for s in result['streams'].values():
        span = s['last_ms'] - s['first_ms']
        s['observed_sensor_hz'] = (s['count'] - 1) * 1000 / span if span > 0 else None
    result['gap_free_observation'] = bool(result['streams']) and all(s['sequence_gaps'] == 0 for s in result['streams'].values())
    if args.record and bag.exists():
        result['bag_bytes'] = bag.stat().st_size
        with bag.open('rb') as stream:
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        result['bag_sha256'] = digest.hexdigest()
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    watchdog.cancel()
    # Keep identifiers and native SDK error details in the private report only.
    print(json.dumps({'status': result['status'], 'scope': result['scope'],
                      'counts': {k: v['count'] for k, v in result['streams'].items()}}))
    return 0 if result['status'] == 'PASS_WINDOWS_REFERENCE' else 2


if __name__ == '__main__':
    sys.exit(main())
