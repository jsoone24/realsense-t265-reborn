#!/usr/bin/env python3
"""Bounded live 3D mapper: SDK device, paced recording or synthetic input -> depth -> map -> sinks.

Live T265 needs the isolated SDK (scripts/python_live.sh). ROS publishing is optional
(--ros) and requires the project-local ROS runtime. Results go to a new private
directory; no recording is written unless --record is given.
"""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
import time


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', choices=('sdk', 'recording', 'synthetic'), required=True)
    p.add_argument('--recording', type=Path, help='Neutral recording (with --source recording)')
    p.add_argument('--speed', type=float, default=1., help='Paced replay speed')
    p.add_argument('--seconds', type=float, default=30.)
    p.add_argument('--profile', default='live-edge')
    p.add_argument('--decimation', type=int, default=1)
    p.add_argument('--queue', type=int, default=2)
    p.add_argument('--resize', type=int, nargs=2, metavar=('W', 'H'))
    p.add_argument('--pose-rate', type=float, default=200.)
    p.add_argument('--map-period', type=float, default=1.)
    p.add_argument('--cloud-stride', type=int, default=4)
    p.add_argument('--clock', choices=('auto', 'identity', 'offset'), default='auto')
    p.add_argument('--ros', action='store_true', help='Publish ROS2 TF/pose/path/depth/cloud/map')
    p.add_argument('--stream-out', help="Write the compact result stream to a file or '-' (stdout); see t265_reborn.stream")
    p.add_argument('--stream-depth-hz', type=float, default=5.)
    p.add_argument('--hw-reset-after', type=float, help='User-approved: SDK hardware_reset after this many seconds (device-loss test)')
    p.add_argument('--export-artifacts', action='store_true',
                   help='Write stable research artifacts (calibration.json, poses.csv, imu.csv, last depth, PLY cloud/map)')
    p.add_argument('--sdk-global-time', choices=('default', 'on', 'off'), default='default',
                   help="SDK only: 'off' uses the device hardware clock (ClockMapper maps it to host time)")
    p.add_argument('--restart-on-stall', type=int, default=0, choices=range(0, 21),
                   help='SDK only: reopen a new session after a stream stall (not after device removal), up to N times')
    p.add_argument('--threads', type=int, default=1, help='OpenCV worker threads')
    p.add_argument('--gpu-cubin', type=Path, help='Optional CUDA disparity->Z cubin (worker-thread owned)')
    p.add_argument('--cuda-stereo-cubin', type=Path,
                   help='Optional CUDA stereo cubin: rectify + census/SGM + depth on the GPU (worker-thread owned)')
    p.add_argument('--stream-no-image', action='store_true',
                   help='Do not send the rectified left image (display texture) in the result stream')
    p.add_argument('--output', type=Path, required=True, help='New private result directory')
    a = p.parse_args()
    if not 1 <= a.seconds <= 7200:
        p.error('seconds must be 1..7200')
    if a.source == 'recording' and not a.recording:
        p.error('--recording required')
    out = a.output
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    import cv2
    cv2.setNumThreads(a.threads)
    from t265_reborn.live import LiveMapper, PacedSource, MemorySink, ClockMapper
    depth_factory = None
    if a.gpu_cubin and a.cuda_stereo_cubin:
        p.error('choose --gpu-cubin or --cuda-stereo-cubin')
    if a.cuda_stereo_cubin:
        from t265_reborn.cuda_stereo import CudaStereo
        from t265_reborn.live import LIVE_PROFILES
        disparities = LIVE_PROFILES[a.profile]['disparities']
        max_depth = LIVE_PROFILES[a.profile]['max_range']
        depth_factory = lambda c: CudaStereo(c, a.cuda_stereo_cubin, disparities=disparities, max_depth=max_depth)
    if a.gpu_cubin:
        from t265_reborn.depth import StereoDepth
        from t265_reborn.cuda_depth import CudaDepth
        from t265_reborn.live import LIVE_PROFILES
        disparities = LIVE_PROFILES[a.profile]['disparities']
        max_depth = LIVE_PROFILES[a.profile]['max_range']
        depth_factory = lambda c: StereoDepth(c, disparities=disparities, max_depth=max_depth, depth_converter=CudaDepth(a.gpu_cubin))
    log = sys.stderr if a.stream_out == '-' else sys.stdout
    sink = MemorySink(capacity=100)
    if a.stream_out:
        from t265_reborn.stream import StreamSink
        stream = sys.stdout.buffer if a.stream_out == '-' else open(a.stream_out, 'xb')
        sink = StreamSink(stream, depth_hz=a.stream_depth_hz, cloud_stride=a.cloud_stride,
                          image=not a.stream_no_image)
    elif a.ros:
        from t265_reborn.ros_live import RosLiveSink
        sink = RosLiveSink(cloud_stride=a.cloud_stride)
    statuses = []
    inner_status = sink.on_status
    telemetry = {'source': None}

    def on_status(status):
        source = telemetry['source']
        if source is not None and hasattr(source, 'temperatures') and len(statuses) % 5 == 0:
            try:
                status['temperatures_c'] = source.temperatures()
            except Exception as error:
                status['temperatures_error'] = str(error)
        statuses.append(status)
        inner_status(status)
        if len(statuses) % 5 == 0:
            c = status['counters']
            print(json.dumps({'t': round(status['elapsed_s'], 1), 'processed': c['processed'],
                              'poses': c['poses_published'], 'dropped': c['queue_dropped'],
                              'map_cells': status['map_cells'], 'rss_kib': status['peak_rss_kib']}), flush=True, file=log)
    sink.on_status = on_status

    logs = {}

    def run(source, seconds=None, tag=''):
        observers = {}
        logs.clear()
        if a.export_artifacts:
            from t265_reborn import export
            art = out/('artifacts'+tag)
            art.mkdir(mode=0o700)
            extra_cal = {'source': a.source, 'note': 'calibration of the input stream before any resize'}
            if getattr(source, 'motion_calibration', None):
                extra_cal['imu'] = source.motion_calibration  # SDK-reported gyro/accel intrinsics and extrinsics
            export.write_calibration(art/'calibration.json', source.calibration, extra_cal)
            logs['poses'] = export.PoseLog(art/'poses.csv')
            logs['imu'] = export.ImuLog(art/'imu.csv')
            observers = {'pose_observer': logs['poses'].write, 'frame_observer': logs['imu'].write_frame}
        mapper = LiveMapper(source, sink, profile=a.profile, depth_factory=depth_factory, **observers,
                            decimation=a.decimation, queue_size=a.queue,
                            resize=tuple(a.resize) if a.resize else None, pose_rate_hz=a.pose_rate,
                            map_period_s=a.map_period, clock=ClockMapper(a.clock))
        summary = mapper.run(seconds or a.seconds)
        if a.export_artifacts:
            from t265_reborn import export
            art = out/('artifacts'+tag)
            for log in logs.values():
                log.close()
            summary['artifacts'] = {name: {'rows': log.rows, 'dropped': log.dropped} for name, log in logs.items()}
            if mapper.last_result is not None:
                frame, depth = mapper.last_result
                export.save_depth(art/'last-depth.npz', depth, frame)
                summary['artifacts']['last_cloud_points'] = export.write_ply(
                    art/'last-cloud-rectified-optical.ply', depth.cloud(), 'frame t265_left_rectified_optical')
            if getattr(mapper, 'last_map', None) is not None:
                summary['artifacts']['map_points'] = export.write_ply(
                    art/'map-voxel-centres.ply', mapper.last_map, f"frame t265_world resolution {mapper.config['resolution']}")
        return mapper, summary

    begin = time.monotonic()
    extra = {}
    if a.source == 'sdk':
        from t265_reborn.sdk import SDKSource
        sessions = []
        deadline = time.monotonic()+a.seconds
        while True:
            index = len(sessions)
            source = SDKSource(wait_s=20., global_time={'default': None, 'on': True, 'off': False}[a.sdk_global_time])  # one instance per session
            source.__enter__()  # failed entry cleans up inside SDKSource
            info = {}
            try:
                telemetry['source'] = source
                if a.hw_reset_after and index == 0:
                    import threading
                    def reset(source=source):
                        extra['hw_reset_called_ns'] = time.monotonic_ns()
                        try:
                            source.device.hardware_reset()
                        except Exception as error:
                            extra['hw_reset_error'] = str(error)
                    timer = threading.Timer(a.hw_reset_after, reset)
                    timer.daemon = True
                    timer.start()
                remaining = max(1., deadline-time.monotonic())
                mapper, summary = run(source, remaining, '' if index == 0 else f'-session-{index+1}')
                telemetry['source'] = None
                info = {'received_counts': dict(source.received_counts), 'sdk_dropped': source.dropped,
                        'callback_max_ms': source.callback_max_ms, 'errors': list(source.errors),
                        'discontinuities': list(source.discontinuities),
                        'pose_channel_dropped': source.poses.dropped,
                        'pose_reordered_dropped': source.pose_reordered_dropped,
                        'pose_reorder_max_s': source.pose_reorder_max_s,
                        'device_removed_ns': source.device_removed_ns}
                if extra.get('hw_reset_called_ns') and source.device_removed_ns:
                    info['removal_detected_after_reset_ms'] = (source.device_removed_ns-extra['hw_reset_called_ns'])/1e6
            finally:
                # A removed device can make native stop/close fail; keep the summary and report it.
                try:
                    source.close()
                except RuntimeError as error:
                    info['cleanup_error'] = str(error)
            if a.export_artifacts:
                # Firmware/SDK discontinuities (reset, relocalization notification, clock-domain
                # change, device removal) for consumers that classify pose jumps (schema 1).
                from t265_reborn import export
                export.write_events(out/(('artifacts' if index == 0 else f'artifacts-session-{index+1}'))/'events.jsonl',
                                    source.discontinuities, source.device_removed_ns,
                                    {'pose_reordered_dropped': source.pose_reordered_dropped,
                                     'pose_reorder_max_s': source.pose_reorder_max_s})
            stalled = any('TimeoutError' in e for e in summary['errors']) and source.device_removed_ns is None
            sessions.append({'elapsed_s': summary['elapsed_s'], 'errors': summary['errors'], 'stalled': stalled,
                             'counters': summary['counters'], 'map_cells': summary['map_cells'], 'sdk': info})
            if not (stalled and len(sessions) <= a.restart_on_stall and deadline-time.monotonic() > 15):
                break
            print(json.dumps({'restart_after_stall': len(sessions)}), file=log, flush=True)
            time.sleep(2.)
        extra['sdk'] = sessions[-1]['sdk']
        if len(sessions) > 1 or a.restart_on_stall:
            extra['sessions'] = sessions
            extra['stall_restarts'] = len(sessions)-1
    elif a.source == 'recording':
        from t265_reborn.recording import RecordingSource
        source = PacedSource(RecordingSource(a.recording), speed=a.speed)
        mapper, summary = run(source)
    else:
        from t265_reborn.sources import SyntheticSource
        source = PacedSource(SyntheticSource(frames=min(10000, int(a.seconds*30))), speed=a.speed)
        mapper, summary = run(source)
    summary.update(extra)
    summary['wall_s'] = time.monotonic()-begin
    summary['input'] = a.source if a.source != 'recording' else f'recording:{a.recording.name}:paced:{a.speed}'
    summary['ros'] = bool(a.ros)
    if a.stream_out:
        summary['stream'] = {'bytes': sink.bytes, 'records': sink.records}
    if a.ros and not a.stream_out:
        summary['ros_published'] = dict(sink.published)
        summary['ros_static_tf'] = sink.static
    rows = list(mapper._rows)
    if rows:
        with (out/'frames.csv').open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    (out/'status.jsonl').write_text(''.join(json.dumps(s, default=str)+'\n' for s in statuses))
    (out/'summary.json').write_text(json.dumps(summary, indent=2, default=str)+'\n')
    os.chmod(out/'summary.json', 0o600)
    print(json.dumps({k: summary[k] for k in ('counters', 'errors', 'map_cells', 'processed_hz',
                                              'poses_published_hz', 'peak_rss_kib', 'threads_alive_after_stop')}), file=log)
    return 1 if summary['errors'] or summary['threads_alive_after_stop'] else 0


if __name__ == '__main__':
    sys.exit(main())
