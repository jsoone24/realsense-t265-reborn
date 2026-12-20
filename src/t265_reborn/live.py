"""Live pose/depth/map orchestration. Pose delivery never waits for depth or mapping.

Three threads share bounded state only: the input thread drains the source into a
latest-first queue (decimation, drop-oldest backpressure), the pose thread forwards
new poses from a PoseChannel, and the worker owns depth, mapping and any GPU
context. Sinks receive explicit host wall-clock stamps derived by ClockMapper.
"""
from collections import deque
from dataclasses import replace
import math
import resource
import threading
import time
import numpy as np
from .sources import PoseChannel, resized_calibration, resize_frame


# Explicit v0.2 live budgets; resource choices, not accuracy claims. A moving camera
# fills OctoMap mostly with free-space ray nodes: the first real hand-held run reset a
# 500k-node/8 m map every ~45 s. Range is limited to 4 m because the v0.2 depth study
# found stereo beyond 3-4 m unreliable (reports/depth-accuracy-v02.md).
LIVE_PROFILES = {
    'live-desktop': {'disparities': 32, 'max_points': 2048, 'resolution': .08, 'max_nodes': 2000000, 'max_range': 4.},
    'live-edge': {'disparities': 32, 'max_points': 512, 'resolution': .12, 'max_nodes': 1000000, 'max_range': 4.},
}


class ClockMapper:
    """Sensor time -> host wall-clock stamp, with measured receive lag.

    `identity` keeps sensor time when the SDK already reports host-synchronized
    global time. `offset` uses the sliding-window minimum of (host receive wall
    time - sensor time), a lower bound of transport delay. `auto` selects identity
    only for a global-time domain whose first lag is within one second.
    """
    def __init__(self, mode='auto', window=400):
        if mode not in ('auto', 'identity', 'offset') or not 10 <= window <= 100000:
            raise ValueError('Invalid clock mapping mode/window')
        self.mode, self.window = mode, window
        self._wall_minus_mono_ns = time.time_ns()-time.monotonic_ns()
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.selected = self.clock = self.offset_s = None
            self._recent = deque(maxlen=self.window)
            self.lags = deque(maxlen=20000)
            self.trend = deque(maxlen=7200)  # (sensor_s, lag_s), at most one per second
            self.offset_changes = 0

    def wall_s(self, receive_ns):
        return (receive_ns+self._wall_minus_mono_ns)/1e9

    def observe(self, sensor_s, clock, receive_ns):
        """Record one receive observation; returns host wall receive minus sensor time (s)."""
        lag = self.wall_s(receive_ns)-sensor_s
        with self._lock:
            if self.clock is not None and clock != self.clock:
                self.selected = self.offset_s = None
                self._recent.clear()
            self.clock = clock
            self.lags.append(lag)
            if not self.trend or sensor_s-self.trend[-1][0] >= 1.:
                self.trend.append((sensor_s, lag))
            if self.selected is None:
                global_time = 'global' in clock.lower()
                if self.mode == 'identity' or (self.mode == 'auto' and global_time and abs(lag) < 1.):
                    self.selected, self.offset_s = 'sensor-identity', 0.
                else:
                    self.selected = 'min-offset'
            if self.selected == 'min-offset':
                self._recent.append(lag)
                offset = min(self._recent)
                if self.offset_s is not None and offset != self.offset_s:
                    self.offset_changes += 1
                self.offset_s = offset
        return lag

    def stamp(self, sensor_s):
        with self._lock:
            if self.offset_s is None:
                raise RuntimeError('Clock mapping has no observation yet')
            return sensor_s+self.offset_s

    def summary(self):
        with self._lock:
            lags = np.array(self.lags) if self.lags else np.array([np.nan])
            trend = np.array(self.trend) if len(self.trend) >= 3 else None
            slope = (float(np.polyfit(trend[:, 0]-trend[0, 0], trend[:, 1], 1)[0])*60e3
                     if trend is not None and np.ptp(trend[:, 0]) > 0 else None)
            return {'mode': self.mode, 'selected': self.selected, 'clock': self.clock,
                    'offset_s': self.offset_s, 'offset_changes': self.offset_changes,
                    'receive_lag_ms': _stats(lags*1000), 'samples': len(self.lags),
                    'lag_trend_ms_per_min': slope, 'trend_points': len(self.trend)}


def _stats(values):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if not len(values):
        return {'n': 0}
    return {'n': int(len(values)), 'min': float(values.min()), 'p50': float(np.median(values)),
            'p95': float(np.percentile(values, 95)), 'max': float(values.max())}


def _current_rss_kib():
    try:
        with open('/proc/self/statm') as f:
            return int(f.read().split()[1])*resource.getpagesize()//1024
    except OSError:
        return None


class PacedSource:
    """Replay a recorded source at sensor-time pace as a live arrival stream.

    receive_ns becomes the replay emission time and provenance records
    ':paced-replay'. Stereo-aligned poses are also pushed into `poses`; neutral
    recordings do not contain the full-rate firmware pose stream.
    """
    def __init__(self, source, speed=1., max_frames=10000):
        if not .05 <= speed <= 20 or not 1 <= max_frames <= 100000:
            raise ValueError('Invalid paced replay speed/frame budget')
        self.source, self.speed, self.max_frames = source, speed, max_frames
        self.calibration = source.calibration
        self.poses = PoseChannel(2048)
        self.stop_event = threading.Event()

    def __iter__(self):
        origin = None
        for index, frame in enumerate(self.source):
            if self.stop_event.is_set() or index >= self.max_frames:
                break
            if origin is None:
                origin = (frame.timestamp_s, time.monotonic())
            delay = origin[1]+(frame.timestamp_s-origin[0])/self.speed-time.monotonic()
            if delay > 0 and self.stop_event.wait(delay):
                break
            now = time.monotonic_ns()
            pose = replace(frame.pose, receive_ns=now) if frame.pose else None
            if pose is not None:
                self.poses.push(pose)
            yield replace(frame, pose=pose, receive_ns=now, provenance=frame.provenance+':paced-replay')


class MemorySink:
    """Bounded in-memory sink for tests and headless runs."""
    def __init__(self, capacity=1000):
        self.poses, self.depths, self.maps = deque(maxlen=capacity), deque(maxlen=capacity), deque(maxlen=64)
        self.status = None
        self.started = None
        self.pose_delay_s = 0.

    def on_start(self, info): self.started = info
    def on_pose(self, pose, stamp_s):
        if self.pose_delay_s:
            time.sleep(self.pose_delay_s)
        self.poses.append((pose.timestamp_s, pose.epoch, stamp_s, time.monotonic_ns()))
    def on_depth(self, frame, depth, stamp_s, mapping):
        self.depths.append((frame.sequence, frame.timestamp_s, stamp_s, float(depth.valid.mean()), mapping))
    def on_map(self, occupied, resolution, epoch, stamp_s):
        self.maps.append((len(occupied), resolution, epoch, stamp_s))
    def on_status(self, status): self.status = status
    def close(self): pass


class LiveMapper:
    """Bounded live orchestration over any StereoFrame source.

    `depth_factory(calibration)` and `mapper_factory()` run on the worker thread,
    so thread-owned backends such as CudaDepth stay on their creating thread.
    Sources may expose `poses` (PoseChannel) for full-rate pose delivery and
    `stop_event` (threading.Event) so iteration ends promptly on stop.
    """
    def __init__(self, source, sink=None, profile='live-edge', depth_factory=None, mapper_factory=None,
                 decimation=1, queue_size=2, resize=None, pose_rate_hz=200., map_period_s=1.,
                 clock=None, max_pose_age_s=.015, pose_observer=None, frame_observer=None):
        if profile not in LIVE_PROFILES or not 1 <= decimation <= 30 or not 1 <= queue_size <= 8:
            raise ValueError('Invalid live profile/decimation/queue')
        if not 1 <= pose_rate_hz <= 1000 or not .05 <= map_period_s <= 60:
            raise ValueError('Invalid pose rate or map period')
        self.source, self.sink = source, sink or MemorySink()
        self.config = dict(LIVE_PROFILES[profile])
        self.profile = profile
        self.source_calibration = source.calibration
        self.calibration = (resized_calibration(source.calibration, *resize) if resize
                            else source.calibration)
        self.resize = resize
        self.depth_factory, self.mapper_factory = depth_factory, mapper_factory
        self.decimation, self.queue_size = decimation, queue_size
        self.pose_interval_s, self.map_period_s = 1/pose_rate_hz, map_period_s
        self.max_pose_age_s = max_pose_age_s
        # Observers see every pose / every input frame (before rate limit and decimation);
        # they run on the pose/input threads and must stay cheap (e.g. export.PoseLog).
        self.pose_observer, self.frame_observer = pose_observer, frame_observer
        self.last_result = None  # (frame, depth) of the newest processed frame, for exports
        self.clock = clock or ClockMapper()
        self.poses = getattr(source, 'poses', None)
        self._own_poses = self.poses is None
        if self._own_poses:
            self.poses = PoseChannel(2048)
        self._queue = deque(maxlen=queue_size)
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._input_done = threading.Event()
        self.errors = []
        self.counters = {'frames_in': 0, 'decimated': 0, 'queue_dropped': 0, 'processed': 0,
                         'integrated': 0, 'map_published': 0, 'poses_published': 0,
                         'poses_rate_limited': 0, 'pose_epoch_changes': 0, 'pose_reversals': 0,
                         'frame_reversals': 0, 'frames_without_pose': 0, 'capacity_resets': 0,
                         'map_epoch_resets': 0, 'queue_max': 0,
                         'pose_gaps_over_10ms': 0, 'frame_gaps_over_50ms': 0}
        self.max_gap_ms = {'pose': 0., 'frame': 0.}  # whole run, unlike the bounded sample deques
        # Device-time coverage per (clock, epoch): pose frame numbers are host counters in
        # the TM2 backend, so loss is only visible as missing sensor-time slots.
        self._pose_span = {}
        self._rows = deque(maxlen=20000)
        self._pose_latency_ms = deque(maxlen=50000)
        self._pose_gaps_ms = deque(maxlen=50000)
        self._frame_gaps_ms = deque(maxlen=20000)
        self.depth_backend = self.mapper_backend = None
        self.map_cells = 0
        self.map_epoch = None
        self._map_growth = deque(maxlen=4096)
        self._threads = []

    # -- threads -------------------------------------------------------------
    def _fail(self, error):
        self.errors.append(f'{type(error).__name__}: {error}')
        self.stop()

    def _input(self):
        last = None
        try:
            for frame in self.source:
                if self._stop.is_set():
                    break
                c = self.counters
                c['frames_in'] += 1
                if last is not None:
                    if frame.clock == last.clock and frame.timestamp_s <= last.timestamp_s:
                        c['frame_reversals'] += 1
                    elif frame.clock == last.clock:
                        gap = (frame.timestamp_s-last.timestamp_s)*1000
                        self._frame_gaps_ms.append(gap)
                        c['frame_gaps_over_50ms'] += gap > 50
                        self.max_gap_ms['frame'] = max(self.max_gap_ms['frame'], gap)
                last = frame
                if self.frame_observer is not None:
                    self.frame_observer(frame)
                if self._own_poses and frame.pose is not None:
                    latest = self.poses.latest()
                    if latest is None or latest.epoch != frame.pose.epoch or latest.clock != frame.pose.clock \
                            or frame.pose.timestamp_s > latest.timestamp_s:
                        self.poses.push(frame.pose)
                if (c['frames_in']-1) % self.decimation:
                    c['decimated'] += 1
                    continue
                with self._cv:
                    if len(self._queue) == self.queue_size:
                        c['queue_dropped'] += 1
                    self._queue.append((frame, time.monotonic_ns()))
                    c['queue_max'] = max(c['queue_max'], len(self._queue))
                    self._cv.notify()
        except BaseException as error:
            if not self._stop.is_set():
                self._fail(error)
        finally:
            self._input_done.set()
            with self._cv:
                self._cv.notify_all()

    def _pose_loop(self):
        key = None  # (clock, epoch)
        last_t = last_sent = -math.inf
        try:
            while not self._stop.is_set():
                latest = self.poses.latest()
                if latest is None:
                    if self._input_done.is_set():
                        break
                    self._stop.wait(.002)
                    continue
                if (latest.clock, latest.epoch) != key:
                    if key is not None:
                        self.counters['pose_epoch_changes'] += 1
                    key, last_t, last_sent = (latest.clock, latest.epoch), -math.inf, -math.inf
                new = self.poses.since(last_t, *key)
                if not new:
                    if self._input_done.is_set():
                        break
                    self._stop.wait(.001)
                    continue
                for pose in new:
                    self.clock.observe(pose.timestamp_s, pose.clock, pose.receive_ns)
                    if self.pose_observer is not None:
                        self.pose_observer(pose)
                span = self._pose_span.setdefault(key, [new[0].timestamp_s, new[0].timestamp_s, 0])
                span[1] = max(span[1], new[-1].timestamp_s)
                span[2] += len(new)
                gaps = np.diff([last_t]+[p.timestamp_s for p in new])*1000 if last_t > -math.inf \
                    else np.diff([p.timestamp_s for p in new])*1000
                self._pose_gaps_ms.extend(gaps)
                if len(gaps):
                    self.counters['pose_gaps_over_10ms'] += int((gaps > 10).sum())
                    self.max_gap_ms['pose'] = max(self.max_gap_ms['pose'], float(gaps.max()))
                last_t = new[-1].timestamp_s
                # Rate-limit on sensor time: wall-clock polling jitter must not
                # discard poses when the requested rate equals the device rate.
                for pose in new:
                    if pose.timestamp_s-last_sent < .9*self.pose_interval_s:
                        self.counters['poses_rate_limited'] += 1
                        continue
                    self.sink.on_pose(pose, self.clock.stamp(pose.timestamp_s))
                    last_sent = pose.timestamp_s
                    self._pose_latency_ms.append((time.monotonic_ns()-pose.receive_ns)/1e6)
                    self.counters['poses_published'] += 1
        except BaseException as error:
            self._fail(error)

    def _make_backends(self):
        cfg = self.config
        if self.depth_factory:
            stereo = self.depth_factory(self.calibration)
        else:
            from .depth import StereoDepth
            stereo = StereoDepth(self.calibration, disparities=cfg['disparities'], max_depth=cfg['max_range'])
        if self.mapper_factory:
            mapper = self.mapper_factory()
        else:
            from .mapping import OctomapMapper
            mapper = OctomapMapper(resolution=cfg['resolution'], max_nodes=cfg['max_nodes'],
                                   max_points=cfg['max_points'], max_range=cfg['max_range'])
        return stereo, mapper

    def _worker(self):
        stereo = mapper = None
        try:
            stereo, mapper = self._make_backends()
            self.depth_backend = getattr(stereo, 'backend', type(stereo).__name__)
            self.mapper_backend = getattr(mapper, 'backend', type(mapper).__name__)
            self.sink.on_start({'calibration': self.calibration, 'depth_backend': self.depth_backend,
                                'mapper_backend': self.mapper_backend, 'profile': self.profile,
                                'config': self.config, 'R_rect_left': getattr(stereo, 'R1', None),
                                'K_rect': getattr(stereo, 'K', None)})
            self._started.set()
            last_map = 0.
            while True:
                with self._cv:
                    while not self._queue and not self._stop.is_set() and not self._input_done.is_set():
                        self._cv.wait(.05)
                    if self._stop.is_set() or (not self._queue and self._input_done.is_set()):
                        break
                    frame, queued_ns = self._queue.popleft()
                self._process(frame, queued_ns, stereo, mapper)
                if time.monotonic()-last_map >= self.map_period_s:
                    self._publish_map(mapper, frame)
                    last_map = time.monotonic()
            if self.counters['processed']:
                self._publish_map(mapper, frame)
        except BaseException as error:
            self._fail(error)
        finally:
            self._started.set()
            close = getattr(stereo, 'close', None)
            if close is not None:
                try:
                    close()
                except BaseException as error:
                    self.errors.append(f'backend close: {error}')

    def _process(self, frame, queued_ns, stereo, mapper):
        begin = time.monotonic_ns()
        resize_ms = 0.
        if self.resize:
            t = time.perf_counter()
            frame = resize_frame(frame, self.calibration)
            resize_ms = (time.perf_counter()-t)*1000
        depth = stereo.compute(frame)
        t = time.perf_counter()
        if frame.pose is None:
            self.counters['frames_without_pose'] += 1
        mapping = mapper.integrate(frame, depth, self.calibration, max_pose_age_s=self.max_pose_age_s)
        map_ms = (time.perf_counter()-t)*1000
        if mapping.get('reason') == 'capacity-reset':
            self.counters['capacity_resets'] += 1
        if mapping.get('epoch_reset'):
            self.counters['map_epoch_resets'] += 1
        self.counters['integrated'] += bool(mapping.get('integrated'))
        self.map_epoch = getattr(mapper, 'epoch', None)
        self.clock.observe(frame.timestamp_s, frame.clock, frame.receive_ns)
        stamp = self.clock.stamp(frame.timestamp_s)
        t = time.perf_counter()
        self.sink.on_depth(frame, depth, stamp, mapping)
        self.last_result = (frame, depth)
        publish_ms = (time.perf_counter()-t)*1000
        end = time.monotonic_ns()
        self.counters['processed'] += 1
        self._rows.append({'sequence': frame.sequence, 'sensor_s': frame.timestamp_s,
                           'queue_wait_ms': (begin-queued_ns)/1e6, 'resize_ms': resize_ms,
                           **{f'{k}_ms': v for k, v in depth.timing_ms.items()}, 'map_ms': map_ms,
                           'publish_ms': publish_ms, 'worker_ms': (end-begin)/1e6,
                           'host_age_ms': (end-frame.receive_ns)/1e6,
                           'valid_fraction': float(depth.valid.mean()),
                           'integrated': bool(mapping.get('integrated')),
                           'map_reason': mapping.get('reason'), 'map_nodes': mapping.get('nodes'),
                           'map_memory_bytes': mapping.get('memory_bytes')})

    def _publish_map(self, mapper, frame):
        occupied = np.asarray(mapper.occupied(100000), dtype=np.float32).reshape(-1, 3)
        self.last_map = occupied
        self.map_cells = len(occupied)
        self._map_growth.append((time.monotonic(), len(occupied)))
        stamp = self.clock.stamp(frame.timestamp_s)
        self.sink.on_map(occupied, self.config['resolution'], getattr(mapper, 'epoch', None), stamp)
        self.counters['map_published'] += 1

    # -- control -------------------------------------------------------------
    def start(self):
        if self._threads:
            raise RuntimeError('LiveMapper already started; create a new instance')
        self._started = threading.Event()
        self._t0 = time.monotonic()
        worker = threading.Thread(target=self._worker, name='t265-live-worker', daemon=True)
        worker.start()
        if not self._started.wait(60) or self.errors:
            self.stop()
            raise RuntimeError('Live worker failed to start: '+'; '.join(self.errors))
        self._threads = [worker,
                         threading.Thread(target=self._pose_loop, name='t265-live-pose', daemon=True),
                         threading.Thread(target=self._input, name='t265-live-input', daemon=True)]
        for thread in self._threads[1:]:
            thread.start()
        return self

    def stop(self):
        self._stop.set()
        stop_event = getattr(self.source, 'stop_event', None)
        if stop_event is not None:
            stop_event.set()
        with self._cv:
            self._cv.notify_all()

    def wait(self, seconds, status_period_s=1.):
        """Run until seconds elapse, the source ends or a thread fails."""
        deadline = time.monotonic()+seconds
        next_status = time.monotonic()+status_period_s
        while time.monotonic() < deadline and not self._stop.is_set():
            # The worker exits after the input ends and its queue is drained.
            if self._input_done.is_set() and not self._threads[0].is_alive():
                break
            time.sleep(.02)
            if time.monotonic() >= next_status:
                self.sink.on_status(self.summary(brief=True))
                next_status += status_period_s
        return self.finish()

    def finish(self, join_s=5.):
        self.stop()
        alive = []
        for thread in self._threads:
            thread.join(join_s)
            if thread.is_alive():
                alive.append(thread.name)
        summary = self.summary()
        summary['threads_alive_after_stop'] = alive
        try:
            self.sink.on_status(summary)
        finally:
            self.sink.close()
        return summary

    def run(self, seconds):
        self.start()
        return self.wait(seconds)

    def summary(self, brief=False):
        elapsed = time.monotonic()-getattr(self, '_t0', time.monotonic())
        rows = list(self._rows)
        result = {'schema': 1, 'profile': self.profile, 'config': self.config,
                  'elapsed_s': elapsed, 'decimation': self.decimation, 'queue_size': self.queue_size,
                  'image_size': [self.calibration.width, self.calibration.height],
                  'resize': list(self.resize) if self.resize else None,
                  'depth_backend': self.depth_backend, 'mapper_backend': self.mapper_backend,
                  'counters': dict(self.counters), 'map_cells': self.map_cells,
                  'map_epoch': self.map_epoch, 'errors': list(self.errors),
                  'processed_hz': self.counters['processed']/elapsed if elapsed > 0 else 0.,
                  'poses_published_hz': self.counters['poses_published']/elapsed if elapsed > 0 else 0.,
                  'max_sensor_gap_ms_whole_run': dict(self.max_gap_ms),
                  'peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  'rss_kib': _current_rss_kib()}
        if brief:
            return result
        for name in ('queue_wait_ms', 'worker_ms', 'host_age_ms', 'rectify_ms', 'stereo_ms',
                     'depth_ms', 'map_ms', 'publish_ms', 'resize_ms', 'valid_fraction'):
            result[name] = _stats([r[name] for r in rows if name in r])
        result['pose_publish_host_latency_ms'] = _stats(self._pose_latency_ms)
        result['pose_sensor_gap_ms'] = _stats(self._pose_gaps_ms)
        result['frame_sensor_gap_ms'] = _stats(self._frame_gaps_ms)
        result['clock'] = self.clock.summary()
        median_gap = result['pose_sensor_gap_ms'].get('p50')
        if median_gap:
            seen = sum(v[2] for v in self._pose_span.values())
            expected = sum((v[1]-v[0])*1000/median_gap+1 for v in self._pose_span.values())
            result['pose_time_coverage'] = {'seen': seen, 'expected_at_median_interval': expected,
                                            'coverage': seen/expected if expected else None,
                                            'note': 'meaningful with the device clock; global_time jumps distort it'}
        result['map_growth'] = [[t-self._t0, n] for t, n in list(self._map_growth)[-64:]]
        result['sensor_to_output_latency'] = ('host_age_ms is host receive -> worker publish; '
                                              'device exposure -> host receive is clock.receive_lag_ms '
                                              'only when the SDK clock is host-synchronized')
        return result
