#!/usr/bin/env python3
"""Bounded live relocalization observation through the public SDKSource API.

This probe never imports maps or writes calibration. Raw pose traces and SDK logs
are private; returned summary metadata is not ground truth or an accuracy claim.
"""
import argparse
from collections import Counter, deque
import json
import math
from pathlib import Path
import threading
import time

import numpy as np
from t265_reborn.sdk import SDKSource


class ObservedSource(SDKSource):
    def __init__(self, preserve_map=False):
        super().__init__(wait_s=10, queue_size=8,
                         tracking_options={'enable_map_preservation': True} if preserve_map else None)
        self.observation_lock = threading.Lock()
        self.notifications = deque(maxlen=64)
        self.confidence_counts = Counter()
        self.stream_stats = {}

    def _notification(self, notice):
        if self.stop_event.is_set():
            return
        with self.observation_lock:
            self.notifications.append({
                'category': str(notice.get_category()),
                'receive_ns': time.monotonic_ns(),
                'timestamp_ms': notice.get_timestamp(),
                'description': notice.get_description(),
            })
        # Keep the public source's real-event epoch and buffer invalidation path.
        super()._notification(notice)

    def _callback(self, frame):
        try:
            if self.stop_event.is_set():
                return
            if not frame.is_frameset():
                profile = frame.get_profile()
                key = f'{profile.stream_type()}:{profile.stream_index()}'
                sequence = frame.get_frame_number()
                timestamp = frame.get_timestamp()
                with self.observation_lock:
                    row = self.stream_stats.setdefault(key, {
                        'count': 0, 'sequence_gaps': 0, 'reordered': 0,
                        'nonfinite': 0, 'last_sequence': None,
                        'first_timestamp_ms': timestamp, 'last_timestamp_ms': None,
                    })
                    if row['last_sequence'] is not None:
                        if sequence <= row['last_sequence']:
                            row['reordered'] += 1
                        else:
                            row['sequence_gaps'] += max(0, sequence-row['last_sequence']-1)
                    row['count'] += 1
                    row['last_sequence'] = sequence
                    row['last_timestamp_ms'] = timestamp
                    row['nonfinite'] += int(not math.isfinite(timestamp))
                    if frame.is_pose_frame():
                        data = frame.as_pose_frame().get_pose_data()
                        self.confidence_counts[int(data.tracker_confidence)] += 1
                        values = [getattr(getattr(data, name), axis)
                                  for name in ('translation', 'velocity', 'acceleration',
                                               'angular_velocity', 'angular_acceleration')
                                  for axis in ('x', 'y', 'z')]
                        values += [getattr(data.rotation, axis) for axis in ('x', 'y', 'z', 'w')]
                        row['nonfinite'] += int(not all(math.isfinite(v) for v in values))
                    elif frame.is_motion_frame():
                        data = frame.as_motion_frame().get_motion_data()
                        row['nonfinite'] += int(not all(math.isfinite(v) for v in (data.x, data.y, data.z)))
            super()._callback(frame)
        except Exception as error:
            self.errors.append(str(error))
            self.stop_event.set()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=int, choices=range(10, 61), default=60)
    parser.add_argument('--preserve-map', action='store_true',
                        help='Volatile original SDK option; preserve across stop/start, restore host option on close')
    args = parser.parse_args()
    output = args.output.resolve()
    output.relative_to(Path('private').resolve())
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = {'schema_version': 1, 'status': 'RUNNING', 'input': 'live-physical-t265',
              'scope': 'Actual notifications and source epochs; no accuracy claim',
              'map_import': False, 'calibration_write': False}
    poses = []
    source = ObservedSource(args.preserve_map)
    clean_shutdown = False
    try:
        import pyrealsense2 as rs
        rs.log_to_file(rs.log_severity.info, str(output / 'sdk.log'))
        with source:
            sensor = source.device.first_pose_sensor()
            result['options'] = {
                str(option): sensor.get_option(option)
                for option in (rs.option.enable_mapping, rs.option.enable_relocalization,
                               rs.option.enable_pose_jumping, rs.option.enable_map_preservation)
                if sensor.supports(option)
            }
            result['calibration_sha256'] = source.calibration.digest
            original_options = {str(option): value for _, option, value in source._changed_options}
            begin = time.monotonic()
            print('T265_MOTION_READY', flush=True)
            for frame in source:
                if frame.pose and len(poses) < 2048:
                    poses.append({'elapsed_s': time.monotonic()-begin,
                                  'timestamp_s': frame.pose.timestamp_s,
                                  'epoch': frame.pose.epoch, 'confidence': frame.pose.confidence,
                                  'position': frame.pose.T_world_pose[:3, 3].tolist()})
                if time.monotonic()-begin >= args.seconds:
                    break
            result['observation_seconds'] = time.monotonic()-begin
        clean_shutdown = True
        result['tracking_options_after_close'] = {name: sensor.get_option(getattr(rs.option, name.split('.')[-1]))
                                                  for name in original_options}
        result['tracking_options_restored'] = result['tracking_options_after_close'] == original_options
        notices = list(source.notifications)
        relocal = [n for n in notices if n['category'] == str(rs.notification_category.pose_relocalization)]
        epochs = list(source.discontinuities)
        result.update(streams=source.stream_stats,
                      confidence_counts=dict(source.confidence_counts),
                      notification_count=len(notices),
                      relocalization_notification_count=len(relocal),
                      discontinuities=epochs, final_epoch=source.epoch,
                      consumed_pose_epochs=dict(Counter(p['epoch'] for p in poses)),
                      stereo_pairs=sum(row['count'] for key, row in source.stream_stats.items()
                                       if key == f'{rs.stream.fisheye}:1'),
                      dropped=source.dropped, callback_max_ms=source.callback_max_ms,
                      source_errors=list(source.errors))
        if poses:
            positions = np.array([p['position'] for p in poses])
            result['observed_pose_extent_m'] = np.ptp(positions, axis=0).tolist()
        expected = {f'{rs.stream.fisheye}:1', f'{rs.stream.fisheye}:2',
                    f'{rs.stream.gyro}:0', f'{rs.stream.accel}:0', f'{rs.stream.pose}:0'}
        stream_ok = expected <= set(source.stream_stats) and all(
            source.stream_stats[k]['count'] > 0 and source.stream_stats[k]['nonfinite'] == 0
            and source.stream_stats[k]['reordered'] == 0 for k in expected)
        relocal_epochs = [e for e in epochs if e['reason'] == 'SDK pose relocalization notification']
        result['checks'] = {
            'five_streams': 'PASS' if stream_ok else 'FAIL',
            'tracking_options_restored': ('PASS' if original_options and result['tracking_options_restored']
                                          else 'NOT_APPLICABLE' if not original_options else 'FAIL'),
            'real_relocalization': 'PASS' if relocal else 'NOT_OBSERVED',
            'real_event_epoch_transition': ('PASS' if relocal and len(relocal_epochs) == len(relocal)
                                            else 'NOT_TESTED' if not relocal else 'FAIL'),
        }
        result['status'] = ('MEASURED' if stream_ok and not source.errors
                            and result['tracking_options_restored'] else 'FAIL')
        # Notifications may contain device/session identifiers and stay on the board.
        (output / 'notifications.json').write_text(json.dumps(notices, indent=2) + '\n')
        (output / 'pose-trace.json').write_text(json.dumps(poses, allow_nan=False) + '\n')
    except Exception as error:
        result.update(status='FAIL', error=str(error))
    finally:
        result['clean_shutdown'] = clean_shutdown
        (output / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
        print('NANO_RELOCALIZATION_RESULT=' + json.dumps(result, allow_nan=False), flush=True)
    return 0 if result['status'] == 'MEASURED' and clean_shutdown else 2


if __name__ == '__main__':
    raise SystemExit(main())
