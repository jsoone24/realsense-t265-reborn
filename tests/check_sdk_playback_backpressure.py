#!/usr/bin/env python3
"""Camera-free SDK playback drop/backpressure regression with a slow callback."""
import gc
import json
from pathlib import Path
import tempfile
import threading
import time
import pyrealsense2 as rs


def check(directory):
    bag = directory / 'synthetic-gyro.bag'
    device = rs.software_device()
    sensor = device.add_sensor('synthetic gyro')
    stream = rs.motion_stream()
    stream.type, stream.index, stream.uid, stream.fps = rs.stream.gyro, 0, 1, 200
    stream.fmt = rs.format.motion_xyz32f
    intrinsic = rs.motion_device_intrinsic()
    intrinsic.data = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]]
    intrinsic.noise_variances, intrinsic.bias_variances = [0, 0, 0], [0, 0, 0]
    stream.intrinsics = intrinsic
    profile = sensor.add_motion_stream(stream)
    recorder = rs.recorder(str(bag), device, False)
    recorded = recorder.query_sensors()[0]
    recorded.open([profile]); recorded.start(lambda frame: None)
    start = time.monotonic()
    for number in range(1, 81):
        time.sleep(max(0, start + (number - 1) * .005 - time.monotonic()))
        frame = rs.software_motion_frame()
        vector = rs.vector(); vector.x, vector.y, vector.z = number, 0, 0
        frame.data, frame.profile = vector, profile.as_motion_stream_profile()
        frame.timestamp, frame.domain, frame.frame_number = (number - 1) * 5., rs.timestamp_domain.hardware_clock, number
        sensor.on_motion_frame(frame)
    recorded.stop(); recorded.close()
    del recorded, recorder, sensor, device, frame, profile
    gc.collect()
    results = []
    for realtime in (True, False):
        context = rs.context(); playback = context.load_device(str(bag)); playback.set_real_time(realtime)
        source = playback.query_sensors()[0]
        observed, bad, origin = [], [], []
        def receive(frame):
            stamp, number = frame.get_timestamp(), frame.get_frame_number()
            if not origin: origin.append(time.monotonic() - stamp * .001)
            if not realtime: time.sleep(max(0, origin[0] + stamp * .001 - time.monotonic()))
            # A bounded callback stall forces queue pressure without USB/hardware.
            if number % 8 == 1: time.sleep(.04)
            if abs(stamp - (number - 1) * 5) > 1e-6: bad.append('timestamp')
            observed.append(number)
        source.open(source.get_stream_profiles()); source.start(receive)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            time.sleep(.01)
            if observed and playback.current_status() == rs.playback_status.stopped: break
        source.stop(); source.close()
        results.append({'realtime': realtime, 'count': len(observed), 'expected': 80, 'timestamp_errors': bad,
                        'contiguous': observed == list(range(1, 81))})
        del receive, source, playback, context
        gc.collect()
    assert results[0]['count'] < 80, results
    assert results[1]['contiguous'] and not results[1]['timestamp_errors'], results
    return results


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temporary:
        print(json.dumps({'status': 'PASS', 'scope': 'Synthetic host callback pressure; not firmware fusion',
                          'cases': check(Path(temporary))}), flush=True)
