"""Optional isolated librealsense 2.50 backend. Import is lazy; use python_legacy.sh.

Live pose callbacks only feed bounded state; depth/GUI never run in them.
Playback applies bounded backpressure to preserve deterministic frames.
"""
from collections import deque
import fcntl
from pathlib import Path
import queue
import threading
import time
import weakref
import numpy as np
from .model import Calibration, Pose, StereoFrame
from .geometry import quaternion_matrix
from .sources import PoseChannel


TRACKING_OPTIONS = frozenset(('enable_mapping', 'enable_relocalization',
                             'enable_pose_jumping', 'enable_map_preservation',
                             'enable_dynamic_calibration'))


def configure_tracking_options(rs, sensor, values, rollback):
    """Set closed-sensor tracking flags in dependency order; register rollback."""
    if set(values) - TRACKING_OPTIONS or any(type(value) is not bool for value in values.values()):
        raise ValueError('Supported Boolean tracking options required')
    # Mapping enables access to dependent flags. Enable it first, disable it
    # last; reversing this order also makes restoration safe.
    ordered = sorted(values, key=lambda name: (0 if name == 'enable_mapping' and values[name]
                                               else 2 if name == 'enable_mapping' else 1))
    for name in ordered:
        option = getattr(rs.option, name)
        if not sensor.supports(option) or sensor.is_option_read_only(option):
            raise RuntimeError('Tracking option unavailable before stream open: ' + name)
        original = sensor.get_option(option)
        if original == float(values[name]):
            continue
        rollback.append((sensor, option, original))
        sensor.set_option(option, float(values[name]))


def restore_tracking_options(rollback):
    """Restore all changed flags, including a partially failing native setter."""
    errors = []
    for sensor, option, original in reversed(rollback):
        try:
            if sensor.get_option(option) != original:
                sensor.set_option(option, original)
        except RuntimeError as error:
            errors.append(str(error))
    rollback.clear()
    return errors


def release_native_handle(owner):
    """Release this owned patched-SDK wrapper without blocking Python's GIL.

    Streams must already be stopped/closed and notifications cleared. Other
    wrapper aliases remain valid.
    Older external bindings have no helper and retain their weak-callback path;
    they are not promised this native teardown repair.
    """
    release = getattr(owner, 'release_native', None)
    if release is not None:
        release()


def _weak_callback(method):
    # SDK callbacks live in C++ and are not visible to Python's cycle collector.
    # A bound method here would retain Source -> device -> callback -> Source.
    reference = weakref.WeakMethod(method)
    def deliver(*args):
        target = reference()
        if target is not None:
            target(*args)
    return deliver


def extrinsic_matrix(extrinsic):
    t=np.eye(4)
    # librealsense explicitly stores rotation column-major.
    t[:3,:3]=np.asarray(extrinsic.rotation).reshape(3,3,order='F')
    t[:3,3]=extrinsic.translation
    return t


def camera_matrix(intrinsics):
    return np.array([[intrinsics.fx,0,intrinsics.ppx],[0,intrinsics.fy,intrinsics.ppy],[0,0,1.]])


def motion_calibration(rs, profiles, pose_profile, left):
    """Device IMU intrinsics and extrinsics as reported by the SDK (read-only, SI units).

    Per stream: 3x4 `data` (scale/misalignment | bias), noise and bias variances, and
    T_pose_imu / T_left_imu (row-major T_destination_source). Missing values stay absent.
    """
    result={}
    for stream in (rs.stream.gyro,rs.stream.accel):
        profile=profiles.get((stream,0))
        if profile is None:
            continue
        entry={}
        try:
            intr=profile.as_motion_stream_profile().get_motion_intrinsics()
            entry['data']=np.asarray(intr.data,dtype=float).reshape(3,4).tolist()
            entry['noise_variances']=list(intr.noise_variances)
            entry['bias_variances']=list(intr.bias_variances)
        except RuntimeError as error:
            entry['intrinsics_error']=str(error)
        for name,target in (('T_pose_imu',pose_profile),('T_left_imu',left)):
            try:
                entry[name]=extrinsic_matrix(profile.get_extrinsics_to(target)).tolist()
            except RuntimeError as error:
                entry[name+'_error']=str(error)
        result[str(stream).split('.')[-1]]=entry
    return result


class SDKSource:
    TRACKING_OPTIONS = TRACKING_OPTIONS

    def __init__(self, recording=None, wait_s=20., queue_size=4, tracking_options=None, global_time=None):
        if not 0<wait_s<=60 or not 1<=queue_size<=32:
            raise ValueError("Invalid bounded source limits")
        self.recording=recording
        self.wait_s=wait_s
        self.poses=PoseChannel(2048)
        self.stereo=queue.Queue(queue_size)
        self.imu=deque(maxlen=2048)
        self.pending={1:deque(),2:deque()}
        self.received_counts={}
        self.lock=threading.Lock()
        self.stop_event=threading.Event()
        self.opened=[];self.running=[];self._notification_sensors=[];self._owned_sensors=[]
        self.dropped=0;self.errors=[];self.callback_max_ms=0.
        self._device_lock=None;self.playback=None;self.finished=False;self.device=None
        self.motion_calibration={}
        self.device_removed_ns=None
        self.pose_reordered_dropped=0;self.pose_reorder_max_s=0.
        self.epoch=0
        self.discontinuities=deque(maxlen=64)
        self.tracking_options=dict(tracking_options or {})
        if (set(self.tracking_options)-self.TRACKING_OPTIONS
                or any(type(value) is not bool for value in self.tracking_options.values())
                or (recording is not None and self.tracking_options)):
            raise ValueError('Tracking options require supported boolean names and live input')
        if global_time is not None and (type(global_time) is not bool or recording is not None):
            raise ValueError('global_time must be a Boolean and requires live input')
        # None/True keep the SDK's global_time stamps. False uses each frame's
        # FRAME_TIMESTAMP metadata (device hardware clock, domain 'device_hardware').
        # The TM2 backend re-estimates its device->host offset every 500 ms from USB
        # round trips; over USB/IP that estimate jumped +644 ms and back ~0.53 s
        # (soak #3b) while device sequences stayed regular. ClockMapper maps device
        # time to host time instead. TM2 exposes no global_time_enabled option.
        self.global_time=global_time
        self._changed_options=[]
        self._entry_lock=threading.Lock()
        self._entry_consumed=False

    def _configure_tracking(self, sensor):
        configure_tracking_options(self.rs, sensor, self.tracking_options, self._changed_options)

    def __enter__(self):
        # A session owns native callbacks and closed state. Re-entering would
        # overwrite owners or silently keep stop_event set after cleanup.
        with self._entry_lock:
            if self._entry_consumed:
                raise RuntimeError('Create a new SDKSource for each session; this instance was already entered or closed')
            self._entry_consumed=True
        # Never load the old and new SDK into the same process: see ADR-002.
        import pyrealsense2 as rs
        self.rs=rs
        if self.recording is None:
            Path('private').mkdir(exist_ok=True)
            self._device_lock=open('private/t265-collector.lock','a')
            try:fcntl.flock(self._device_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError:
                self._device_lock.close();self._device_lock=None
                raise RuntimeError('Another process owns the T265 collector lock')
        try:
            self.context=rs.context()
            if self.recording:
                device=self.context.load_device(str(Path(self.recording).resolve()))
                self.playback=device.as_playback();self.playback.set_real_time(False)
                self.playback.set_status_changed_callback(_weak_callback(self._playback_status))
            else:
                device=None;end=time.monotonic()+self.wait_s
                while device is None and time.monotonic()<end:
                    for d in self.context.query_devices():
                        if d.supports(rs.camera_info.product_id) and d.get_info(rs.camera_info.product_id).upper()=='0B37':
                            device=d;break
                    if device is None:time.sleep(.2)
                if device is None:raise RuntimeError('BLOCKED: T265 unavailable to isolated SDK')
                # Report removal promptly instead of waiting for the stereo timeout.
                self.context.set_devices_changed_callback(_weak_callback(self._devices_changed))
            self.device=device
            profiles={};selected=[]
            for sensor in device.query_sensors():
                self._owned_sensors.append(sensor)
                items=[]
                for p in sensor.get_stream_profiles():
                    key=(p.stream_type(),p.stream_index())
                    if p.stream_type() in (rs.stream.fisheye,rs.stream.pose,rs.stream.gyro,rs.stream.accel) and key not in profiles:
                        profiles[key]=p;items.append(p)
                if items:selected.append((sensor,items))
            left,right=[profiles[(rs.stream.fisheye,i)].as_video_stream_profile() for i in (1,2)]
            il,ir=left.get_intrinsics(),right.get_intrinsics()
            if il.model!=ir.model or il.model not in (rs.distortion.none,rs.distortion.kannala_brandt4):
                raise ValueError('Unsupported SDK distortion model')
            pose_profile=profiles.get((rs.stream.pose,0))
            if pose_profile is None:raise ValueError('Pose stream/extrinsic missing; no guessed camera-to-pose transform')
            self.calibration=Calibration(il.width,il.height,camera_matrix(il),camera_matrix(ir),
                np.array(il.coeffs[:4]),np.array(ir.coeffs[:4]),extrinsic_matrix(left.get_extrinsics_to(right)),
                extrinsic_matrix(left.get_extrinsics_to(pose_profile)),
                'none' if il.model==rs.distortion.none else 'kannala_brandt4')
            self.motion_calibration=motion_calibration(rs,profiles,pose_profile,left)
            for sensor,items in selected:
                if not self.recording:
                    sensor.set_notifications_callback(_weak_callback(self._notification))
                    self._notification_sensors.append(sensor)
                    self._configure_tracking(sensor)
                if sensor.supports(rs.option.frames_queue_size) and not sensor.is_option_read_only(rs.option.frames_queue_size):
                    sensor.set_option(rs.option.frames_queue_size,64 if self.recording else 16)
                sensor.open(items);self.opened.append(sensor)
            for sensor in self.opened:
                sensor.start(_weak_callback(self._callback));self.running.append(sensor)
            return self
        except BaseException:
            self.close(raise_errors=False);raise

    def _callback(self, frame):
        begin=time.perf_counter()
        try:
            if self.stop_event.is_set():return
            if frame.is_frameset():
                for child in frame.as_frameset():self._callback(child)
                return
            p=frame.get_profile();ts=frame.get_timestamp()/1000
            key=f'{p.stream_type()}:{p.stream_index()}'
            self.received_counts[key]=self.received_counts.get(key,0)+1
            domain=str(frame.get_frame_timestamp_domain());seq=frame.get_frame_number();now=time.monotonic_ns()
            rs=self.rs
            if self.global_time is False:
                stamp=rs.frame_metadata_value.frame_timestamp
                if not frame.supports_frame_metadata(stamp):
                    raise RuntimeError('Device hardware timestamp metadata unavailable')
                ts=frame.get_frame_metadata(stamp)/1e6;domain='device_hardware'
            if p.stream_type()==rs.stream.pose:
                data=frame.as_pose_frame().get_pose_data()
                t=np.eye(4);r=data.rotation
                t[:3,:3]=quaternion_matrix([r.x,r.y,r.z,r.w]);t[:3,3]=[data.translation.x,data.translation.y,data.translation.z]
                fields={name:[getattr(data,name).x,getattr(data,name).y,getattr(data,name).z]
                        for name in ('velocity','acceleration','angular_velocity','angular_acceleration')}
                fields['mapper_confidence']=data.mapper_confidence
                with self.lock:
                    decision=self._pose_time_decision(ts,domain)
                    if decision=='drop':return
                    self.poses.push(Pose(ts,domain,t,int(data.tracker_confidence),self.epoch,seq,now,fields))
            elif p.stream_type() in (rs.stream.gyro,rs.stream.accel):
                d=frame.as_motion_frame().get_motion_data()
                with self.lock:self.imu.append({'stream':str(p.stream_type()),'timestamp_s':ts,'clock':domain,'xyz':[d.x,d.y,d.z],'sequence':seq})
            elif p.stream_type()==rs.stream.fisheye:
                image=np.asanyarray(frame.get_data()).copy() # SDK frame lifetime ends after callback
                pair=None
                with self.lock:
                    pending=self.pending[p.stream_index()]
                    if len(pending)>=64:pending.popleft();self.dropped+=1
                    pending.append((ts,domain,seq,now,image,self.epoch))
                    while self.pending[1] and self.pending[2]:
                        l,r=self.pending[1][0],self.pending[2][0]
                        if l[1]==r[1] and abs(l[0]-r[0])<=.002:
                            pair=(l,r,tuple(self.imu));self.imu.clear()
                            self.pending[1].popleft();self.pending[2].popleft();break
                        else:
                            self.pending[1 if l[0]<r[0] else 2].popleft();self.dropped+=1
                if pair:
                    if self.recording:
                        while not self.stop_event.is_set():
                            try:self.stereo.put(pair,timeout=.1);break
                            except queue.Full:continue
                    else:
                        try:self.stereo.put_nowait(pair)
                        except queue.Full:
                            try:self.stereo.get_nowait();self.dropped+=1
                            except queue.Empty:pass
                            self.stereo.put_nowait(pair)
        except Exception as error:
            self.errors.append(str(error));self.stop_event.set()
        finally:self.callback_max_ms=max(self.callback_max_ms,(time.perf_counter()-begin)*1000)

    def __iter__(self):
        while not self.stop_event.is_set():
            try:l,r,imu=self.stereo.get(timeout=.1)
            except queue.Empty:
                if self.finished:break
                if self.errors:raise RuntimeError(self.errors[0])
                if not hasattr(self,'_last_frame_time'):self._last_frame_time=time.monotonic()
                if time.monotonic()-self._last_frame_time>self.wait_s:raise TimeoutError('No stereo within source timeout')
                continue
            self._last_frame_time=time.monotonic()
            if l[5]!=self.epoch:
                self.dropped+=1
                continue
            pose=self.poses.nearest(l[0],l[1])
            # Video consumer may briefly wait for an independently delivered pose.
            # Neither live callback nor pose delivery is blocked by this alignment.
            deadline=time.monotonic()+.02
            while pose is None and time.monotonic()<deadline and not self.stop_event.is_set():
                time.sleep(.001);pose=self.poses.nearest(l[0],l[1])
            if pose is not None and pose.epoch!=l[5]:pose=None
            yield StereoFrame(l[4],r[4],l[0],l[1],l[2],self.calibration.digest,
                pose,l[3],imu,'sdk-2.50.0-playback' if self.recording else 'sdk-2.50.0-device')
        if self.errors:raise RuntimeError(self.errors[0])

    def _devices_changed(self, event):
        try:
            removed = self.device is not None and event.was_removed(self.device)
        except RuntimeError:
            removed = True
        if removed and not self.stop_event.is_set():
            self.device_removed_ns = time.monotonic_ns()
            self.errors.append('T265 device removed')
            self.stop_event.set()

    def _notification(self, notification):
        if not self.stop_event.is_set() and notification.get_category()==self.rs.notification_category.pose_relocalization:
            self.mark_discontinuity('SDK pose relocalization notification')

    def _playback_status(self, state):
        self.finished = state == self.rs.playback_status.stopped

    def _reset_epoch(self, reason):
        # Caller holds self.lock. Do not join SDK callbacks or do processing here.
        self.epoch+=1
        self.poses.clear()
        self.imu.clear()
        for pending in self.pending.values():
            self.dropped+=len(pending)
            pending.clear()
        while True:
            try:self.stereo.get_nowait();self.dropped+=1
            except queue.Empty:break
        self.discontinuities.append({'epoch':self.epoch,'reason':reason,'receive_ns':time.monotonic_ns()})

    POSE_REORDER_TOLERANCE_S=.5

    def _pose_time_decision(self, ts, domain):
        """Caller holds self.lock. Small same-domain reversals are late deliveries.

        The first WSL soak under heavy host load saw six such reversals; treating them
        as resets cleared the map five times. Larger reversals or a domain change still
        start a new epoch (firmware/SDK reset).
        """
        last=self.poses.latest()
        if last is None:
            return 'accept'
        if domain==last.clock and ts<last.timestamp_s:
            back=last.timestamp_s-ts
            # The device clock is monotonic within a session (a reset re-enumerates and is
            # reported by removal/notification), so any reversal there is late delivery.
            if back<self.POSE_REORDER_TOLERANCE_S or domain=='device_hardware':
                self.pose_reordered_dropped+=1
                self.pose_reorder_max_s=max(self.pose_reorder_max_s,back)
                return 'drop'
            self._reset_epoch(f'pose timestamp moved back {back:.6f}s')
            return 'reset'
        if domain!=last.clock:
            self._reset_epoch(f'pose clock domain changed {last.clock}->{domain}')
            return 'reset'
        return 'accept'

    def temperatures(self):
        """Read-only device temperature options supported by the open sensors (degrees C)."""
        values = {}
        for sensor in list(self.opened):
            for name in ('asic_temperature', 'motion_module_temperature', 'projector_temperature'):
                option = getattr(self.rs.option, name, None)
                if option is not None and name not in values:
                    try:
                        if sensor.supports(option):
                            values[name] = float(sensor.get_option(option))
                    except RuntimeError:
                        pass
        return values

    def mark_discontinuity(self, reason='caller discontinuity'):
        with self.lock:self._reset_epoch(reason)

    def close(self, raise_errors=True):
        with self._entry_lock:
            self._entry_consumed=True
        self.stop_event.set()
        cleanup_errors=[]
        for s in reversed(self.running):
            try:s.stop()
            except RuntimeError as e:cleanup_errors.append(str(e))
        self.running=[]
        for s in reversed(self.opened):
            try:s.close()
            except RuntimeError as e:cleanup_errors.append(str(e))
        self.opened=[]
        for s in reversed(self._notification_sensors):
            # The patched binding joins the native dispatcher with the GIL
            # released, then installs a native no-op. External bindings without
            # this extension retain the earlier weak-callback behavior.
            clear = getattr(s, 'clear_notifications_callback', None)
            if clear is not None:
                try:clear()
                except RuntimeError as e:cleanup_errors.append(str(e))
        self._notification_sensors=[]
        cleanup_errors.extend(restore_tracking_options(self._changed_options))
        # Release native owners while the interpreter and callbacks are alive,
        # preserving owned image/pose values and calibration for callers.
        for s in reversed(self._owned_sensors):
            try:release_native_handle(s)
            except RuntimeError as e:cleanup_errors.append(str(e))
        self._owned_sensors=[]
        for owner in (self.playback, getattr(self, 'device', None), getattr(self, 'context', None)):
            try:release_native_handle(owner)
            except RuntimeError as e:cleanup_errors.append(str(e))
        self.playback=None
        self.device=None
        self.context=None
        if self._device_lock:self._device_lock.close();self._device_lock=None
        self.errors.extend(cleanup_errors)
        if cleanup_errors and raise_errors:
            raise RuntimeError('SDK cleanup failed: '+'; '.join(cleanup_errors))

    def __exit__(self,kind,*_):self.close(raise_errors=kind is None)
