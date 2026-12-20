import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
try:
    import numpy as np
    import cv2
    import _native
    HAVE_STACK=True
except ImportError:
    HAVE_STACK=False

@unittest.skipUnless(HAVE_STACK,"Use project venv and build/native for processing tests")
class PipelineTests(unittest.TestCase):
    def setUp(self):
        cv2.setNumThreads(1)
        from t265_reborn.sources import SyntheticSource
        self.source=SyntheticSource(frames=3)
        self.frames=list(self.source)

    def test_depth_known_plane_and_invalid(self):
        from t265_reborn.depth import StereoDepth
        result=StereoDepth(self.source.calibration).compute(self.frames[0])
        self.assertGreater(result.valid.mean(),.45)
        self.assertLess(abs(np.nanmedian(result.depth)-2),.03)
        self.assertTrue(np.isnan(result.depth[~result.valid]).all())
        self.assertFalse(StereoDepth(self.source.calibration,max_depth=1).compute(self.frames[0]).valid.any())
        self.assertAlmostEqual(float(_native.depth_from_disparity(np.array([[8]],np.float32),120,.1,2,10)[0,0]),2)

    def test_frame_owns_image_and_calibration(self):
        from t265_reborn.model import StereoFrame
        original=self.frames[0].left.copy()
        f=StereoFrame(original,original,0,"synthetic",0,self.source.calibration.digest)
        original.fill(0)
        self.assertGreater(f.left.mean(),1)
        with self.assertRaises(ValueError): f.left[0,0]=10
        with self.assertRaises(ValueError): self.source.calibration.K_left[0,0]=0

    def test_resized_source_preserves_rays_and_metric_depth(self):
        from t265_reborn.sources import ResizedSource
        from t265_reborn.depth import StereoDepth
        resized=ResizedSource(self.source,96,64)
        frame=next(iter(resized));c=resized.calibration
        self.assertEqual(frame.left.shape,(64,96))
        self.assertEqual(frame.calibration_hash,c.digest)
        self.assertNotEqual(c.digest,self.source.calibration.digest)
        # A pixel center maps to the same optical ray after area resize.
        original=np.array([73.,49.,1.])
        smaller=np.array([(73.+.5)/2-.5,(49.+.5)/2-.5,1.])
        np.testing.assert_allclose(np.linalg.solve(c.K_left,smaller),
                                   np.linalg.solve(self.source.calibration.K_left,original))
        np.testing.assert_array_equal(c.T_right_left,self.source.calibration.T_right_left)
        self.assertEqual(frame.pose.timestamp_s,self.frames[0].pose.timestamp_s)
        result=StereoDepth(c,disparities=16).compute(frame)
        self.assertGreater(result.valid.mean(),.25)
        self.assertLess(abs(np.nanmedian(result.depth)-2),.05)
        with self.assertRaises(ValueError):ResizedSource(self.source,384,256)

    def test_recording_roundtrip_and_tampering(self):
        from t265_reborn.recording import Recorder,RecordingSource
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'record'
            with Recorder(path,self.source.calibration) as writer:
                for f in self.frames:writer.append(f)
            read=list(RecordingSource(path))
            for before,after in zip(self.frames,read):
                np.testing.assert_array_equal(before.left,after.left)
                np.testing.assert_array_equal(before.pose.T_world_pose,after.pose.T_world_pose)
                self.assertEqual(before.timestamp_s,after.timestamp_s)
            with (path/'000001.npz').open('ab') as file:file.write(b'corruption')
            with self.assertRaises(ValueError):list(RecordingSource(path))

    def test_invalid_metadata_preserves_a_recoverable_record_prefix(self):
        from dataclasses import replace
        from t265_reborn.recording import Recorder, RecordingSource
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'record'
            broken = replace(self.frames[1], pose=replace(self.frames[1].pose, sequence=np.int64(7)))
            with self.assertRaisesRegex(ValueError, 'JSON-compatible'):
                with Recorder(path, self.source.calibration) as writer:
                    writer.append(self.frames[0])
                    writer.append(broken)
            self.assertEqual([p.name for p in path.glob('*.npz')], ['000000.npz'])
            with self.assertRaises(ValueError):RecordingSource(path)
            read = list(RecordingSource(path, allow_partial=True))
            self.assertEqual(len(read), 1)
            np.testing.assert_array_equal(read[0].left, self.frames[0].left)
            self.assertFalse(json.loads((path / 'manifest.json').read_text())['complete'])

    def test_rejected_metadata_can_be_corrected_without_orphan_payload(self):
        from dataclasses import replace
        from t265_reborn.recording import Recorder, RecordingSource
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'record'
            with Recorder(path, self.source.calibration) as writer:
                writer.append(self.frames[0])
                with self.assertRaises(ValueError):writer.append(replace(self.frames[1], sequence=np.int64(7)))
                writer.append(self.frames[1])
            self.assertEqual([f.sequence for f in RecordingSource(path)], [0, 1])

    def test_recorded_epochs_survive_replay_and_trajectory_export(self):
        import csv
        from dataclasses import replace
        from t265_reborn.recording import Recorder,RecordingSource
        from t265_reborn.pipeline import run
        frames=list(self.frames)
        t=frames[-1].pose.T_world_pose.copy();t[0,3]+=10
        frames[-1]=replace(frames[-1],pose=replace(frames[-1].pose,T_world_pose=t,epoch=1))
        with tempfile.TemporaryDirectory() as tmp:
            record=Path(tmp)/'record'
            with Recorder(record,self.source.calibration) as writer:
                for frame in frames:writer.append(frame)
            read=list(RecordingSource(record))
            summary=run(RecordingSource(record),Path(tmp)/'run',profile='edge',max_frames=3)
            with (Path(tmp)/'run/trajectory.csv').open() as stream:
                exported=list(csv.DictReader(stream))
            self.assertEqual([row['pose_epoch'] for row in exported],['0','0','1'])
            self.assertEqual([frame.pose.epoch for frame in read],[0,0,1])
            self.assertEqual(summary['map_epoch'],1)
            self.assertEqual(summary['trajectory_epoch_counts'],{0:2,1:1})

    def test_pose_channel_time_epoch_clock_and_capacity(self):
        from t265_reborn.sources import PoseChannel
        from t265_reborn.model import Pose
        channel=PoseChannel(2)
        for f in self.frames:channel.push(f.pose)
        self.assertEqual(channel.dropped,1)
        self.assertIsNone(channel.nearest(0,"synthetic",.01))
        self.assertIsNone(channel.nearest(2/30,"hardware_clock"))
        self.assertEqual(channel.nearest(2/30+.001,"synthetic").sequence,2)
        channel.push(Pose(0,"synthetic",np.eye(4),epoch=1))
        self.assertIsNone(channel.nearest(2/30,"synthetic",.01))

    def test_extrinsic_and_quaternion_conventions(self):
        from t265_reborn.geometry import quaternion_matrix,transform,project,world_rectified
        from t265_reborn.model import Pose,Calibration
        np.testing.assert_allclose(quaternion_matrix([0,0,np.sqrt(.5),np.sqrt(.5)])@np.array([1,0,0]),[0,1,0],atol=1e-6)
        d=self.source.calibration.as_dict(); t=np.eye(4);t[:3,:3]=np.diag([1,-1,-1]);t[0,3]=.03;d['T_pose_left']=t
        c=Calibration(**d);pose=Pose(0,"synthetic",np.eye(4))
        p=transform(np.array([[0,0,2]]),world_rectified(pose,c,np.eye(3)))
        np.testing.assert_allclose(p,[[.03,0,-2]])
        uv,valid=project(np.array([[0,0,-1],[0,0,2]]),c.K_left)
        self.assertFalse(valid[0]);self.assertTrue(valid[1])

    def test_map_accept_reject_and_capacity(self):
        from t265_reborn.mapping import OctomapMapper
        from t265_reborn.depth import StereoDepth
        d=StereoDepth(self.source.calibration).compute(self.frames[0])
        m=OctomapMapper(max_points=100)
        self.assertFalse(m.integrate(self.frames[0],d,self.source.calibration,accepted=False)['integrated'])
        self.assertEqual(len(m.occupied()),0)
        self.assertTrue(m.integrate(self.frames[0],d,self.source.calibration)['integrated'])
        self.assertGreater(len(m.occupied()),0)
        self.assertLess(abs(np.median(m.occupied()[:,2])-2),.12)
        m=OctomapMapper(max_nodes=100,max_points=100)
        result=m.integrate(self.frames[0],d,self.source.calibration)
        self.assertTrue(result['reset_this_frame']);self.assertEqual(len(m.occupied()),0)

@unittest.skipUnless(HAVE_STACK,"Use project venv/native module")
class VerificationTests(unittest.TestCase):
    def test_known_motion_and_pose_jump(self):
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.depth import StereoDepth
        from t265_reborn.verification import GeometricVerifier
        cv2.setNumThreads(1)
        source=SyntheticSource(frames=3,pose_errors={2:.18})
        frames=list(source);stereo=StereoDepth(source.calibration)
        depths=[stereo.compute(f) for f in frames];checker=GeometricVerifier()
        normal=checker.check(frames[0],depths[0],frames[1],depths[1],source.calibration)
        bad=checker.check(frames[1],depths[1],frames[2],depths[2],source.calibration)
        self.assertEqual(normal.status,'PASS');self.assertLess(normal.median_px,.5)
        self.assertEqual(bad.status,'REJECT');self.assertGreater(bad.median_px,8)

    def test_budget_and_no_ground_truth_input(self):
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.verification import InspectionPolicy
        frames=list(SyntheticSource(frames=6))
        policy=InspectionPolicy('always',max_checks=2)
        decisions=[policy.choose(i,frames[i-1] if i else None,f)[0] for i,f in enumerate(frames)]
        self.assertEqual(sum(decisions),2)

    def test_expired_reference_reseeds_without_inserting_the_unchecked_frame(self):
        import csv
        from dataclasses import replace
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.pipeline import run
        source=SyntheticSource(frames=3)
        frames=list(source)
        for i,stamp in ((1,1.2),(2,1.2+1/30)):
            frames[i]=replace(frames[i],timestamp_s=stamp,
                              pose=replace(frames[i].pose,timestamp_s=stamp))
        class Input:
            calibration=source.calibration
            def __iter__(self):return iter(frames)
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'run'
            summary=run(Input(),out,policy='always',profile='edge',max_frames=3)
            with (out/'metrics.csv').open() as stream:rows=list(csv.DictReader(stream))
            self.assertEqual(rows[1]['decision'],'UNAVAILABLE')
            self.assertEqual(rows[1]['reason'],'invalid-time-gap')
            self.assertEqual(rows[1]['integrated'],'False')
            self.assertEqual(rows[1]['reference_reseeded'],'True')
            self.assertEqual(rows[2]['decision'],'PASS')
            self.assertEqual(rows[2]['integrated'],'True')
            self.assertEqual(summary['reference_reseeds'],1)
            self.assertEqual(summary['map_epoch'],0)
            self.assertEqual(summary['integrated_frames'],2)

    def test_reference_reseed_never_bridges_epoch_clock_stale_or_reverse_time(self):
        from dataclasses import replace
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.verification import Verification,update_verification_reference
        previous,current=list(SyntheticSource(frames=2))
        current=replace(current,timestamp_s=1.2,pose=replace(current.pose,timestamp_s=1.2))
        notice=Verification('UNAVAILABLE','invalid-time-gap')
        clock=replace(current,clock='other',pose=replace(current.pose,clock='other'))
        epoch=replace(current,pose=replace(current.pose,epoch=1))
        stale=replace(current,pose=replace(current.pose,timestamp_s=1.1))
        reverse=replace(current,timestamp_s=-1.,pose=replace(current.pose,timestamp_s=-1.))
        for frame in (clock,epoch,stale,reverse):
            ref,_,reseed=update_verification_reference(previous,None,frame,None,notice)
            self.assertIs(ref,previous);self.assertFalse(reseed)
        ref,_,reseed=update_verification_reference(previous,None,current,None,
                                                   Verification('UNAVAILABLE','insufficient-tracks'))
        self.assertIs(ref,previous);self.assertFalse(reseed)

@unittest.skipUnless(HAVE_STACK,"Use project venv/native module")
class FisheyeTests(unittest.TestCase):
    def test_fisheye_rectification_has_common_epipolar_rows(self):
        from t265_reborn.model import Calibration
        from t265_reborn.depth import StereoDepth
        k=np.array([[120.,0,96],[0,120.,64],[0,0,1.]])
        d=np.array([.015,-.002,.0003,0.])
        rotation,_=cv2.Rodrigues(np.array([0,.04,0.]));t=np.eye(4);t[:3,:3]=rotation;t[:3,3]=[-.064,0,0]
        c=Calibration(192,128,k,k,d,d,t,np.eye(4),'kannala_brandt4')
        backend=StereoDepth(c)
        R1,R2,P1,P2,_=cv2.fisheye.stereoRectify(k,d,k,d,(192,128),rotation,t[:3,3],flags=cv2.CALIB_ZERO_DISPARITY,newImageSize=(192,128),balance=0.,fov_scale=1.)
        points=np.array([[-.3,-.2,1.5],[.2,.1,2.],[0,0,3.]],dtype=float).reshape(-1,1,3)
        rvec,_=cv2.Rodrigues(rotation)
        left,_=cv2.fisheye.projectPoints(points,np.zeros(3),np.zeros(3),k,d)
        right,_=cv2.fisheye.projectPoints(points,rvec,t[:3,3],k,d)
        np.testing.assert_allclose(backend.R1,R1,atol=1e-12)
        ul=cv2.fisheye.undistortPoints(left,k,d,R=R1,P=backend.K)[:,0]
        ur=cv2.fisheye.undistortPoints(right,k,d,R=R2,P=backend.K)[:,0]
        np.testing.assert_allclose(ul[:,1],ur[:,1],atol=1e-7)
        recovered=_native.depth_from_disparity((ul[:,0]-ur[:,0]).astype(np.float32)[None,:],backend.K[0,0],backend.baseline,backend.offset,8)[0]
        expected=(points[:,0]@R1.T)[:,2]
        np.testing.assert_allclose(recovered,expected,rtol=1e-6)

    def test_superwide_fisheye_forward_view_survives_resolution_changes(self):
        from types import SimpleNamespace
        from t265_reborn.model import Calibration
        from t265_reborn.sources import ResizedSource
        from t265_reborn.depth import StereoDepth
        from t265_reborn.geometry import project
        # Synthetic superwide camera: the boundary inversion reaches beyond
        # the forward hemisphere. No private device calibration is embedded.
        k=np.array([[280.,0,425.],[0,281.,396.],[0,0,1.]])
        d=np.array([-.05,0.,0.,0.])
        t=np.eye(4);t[0,3]=-.064
        c=Calibration(848,800,k,k,d,d,t,np.eye(4),'kannala_brandt4')
        original=StereoDepth(c)
        points=np.array([[0.,0.,2.],[-.5,.2,2.],[.4,-.3,1.5]])
        uv,_=project(points@original.R1.T,original.K)
        self.assertLess(abs(uv[0,0]-(c.width-1)/2),c.width*.05)
        self.assertLess(abs(uv[0,1]-(c.height-1)/2),c.height*.05)
        for w,h in ((212,200),(424,400)):
            small=StereoDepth(ResizedSource(SimpleNamespace(calibration=c),w,h).calibration)
            uv_small,_=project(points@small.R1.T,small.K)
            np.testing.assert_allclose(uv_small+.5,(uv+.5)*np.array([w/848,h/800]),atol=1e-9)
            self.assertAlmostEqual(small.baseline,original.baseline)
        for fov in (0.,180.,float('nan')):
            with self.assertRaises(ValueError):StereoDepth(c,fisheye_fov_degrees=fov)

    def test_fisheye_remap_matches_calibrated_forward_rays(self):
        from t265_reborn.model import Calibration
        from t265_reborn.depth import StereoDepth
        k=np.array([[70.,0,106.],[0,70.,99.],[0,0,1.]])
        d=np.array([-.05,0.,0.,0.])
        t=np.eye(4);t[0,3]=-.064
        c=Calibration(212,200,k,k,d,d,t,np.eye(4),'kannala_brandt4')
        backend=StereoDepth(c)
        pixels=np.array([[50,50],[106,100],[150,130]])
        rays=np.linalg.solve(backend.K,np.column_stack((pixels,np.ones(3))).T).T@backend.R1
        expected,_=cv2.fisheye.projectPoints(rays.reshape(-1,1,3),np.zeros(3),np.zeros(3),k,d)
        actual=np.array([[backend.maps[0][0][v,u],backend.maps[0][1][v,u]] for u,v in pixels])
        np.testing.assert_allclose(actual,expected[:,0],atol=1e-5)

    def test_sdk_column_major_extrinsics_without_sdk_import(self):
        from t265_reborn.sdk import extrinsic_matrix
        class Extrinsic:
            rotation=[0,1,0,-1,0,0,0,0,1]
            translation=[.1,.2,.3]
        t=extrinsic_matrix(Extrinsic())
        np.testing.assert_allclose(t@np.array([1,0,0,1]),[.1,1.2,.3,1])

@unittest.skipUnless(HAVE_STACK,"Use project venv/native module")
class RecoveryTests(unittest.TestCase):
    def test_explicit_recovery_of_unclosed_recording(self):
        from t265_reborn.recording import Recorder,RecordingSource
        from t265_reborn.sources import SyntheticSource
        source=SyntheticSource(frames=1)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'partial';writer=Recorder(path,source.calibration)
            writer.append(next(iter(source)))
            # Simulate interruption after payload+journal, before final manifest.
            with (path/'frames.jsonl').open('a') as f:f.write('{"incomplete":')
            with self.assertRaises(ValueError):RecordingSource(path)
            recovered=list(RecordingSource(path,allow_partial=True))
            self.assertEqual(len(recovered),1)
            self.assertEqual(recovered[0].calibration_hash,source.calibration.digest)

@unittest.skipUnless(HAVE_STACK,"Use project venv/native module")
class RosContractTests(unittest.TestCase):
    def test_pose_conversion_preserves_rotation_and_explicit_time(self):
        from t265_reborn.ros import quaternion_xyzw,pose_fields,stamp_fields
        from t265_reborn.geometry import quaternion_matrix
        from t265_reborn.model import Pose
        for q in ([1,0,0,0],[0,0,0,1],[0,.7071067811865476,0,.7071067811865476]):
            r=quaternion_matrix(q)
            np.testing.assert_allclose(quaternion_matrix(quaternion_xyzw(r)),r,atol=1e-6)
        pose=Pose(12.,'hardware_clock',np.eye(4),confidence=2)
        fields=pose_fields(pose,1.25)
        self.assertEqual(fields['stamp'],{'sec':1,'nanosec':250000000})
        self.assertEqual(fields['sensor_timestamp_s'],12.)
        self.assertNotIn('covariance',fields)
        self.assertEqual(stamp_fields(.9999999999),{'sec':1,'nanosec':0})

@unittest.skipUnless(HAVE_STACK,"Use project venv/native module")
class SdkEpochTests(unittest.TestCase):
    def test_tracking_configuration_rejects_invalid_and_playback_options(self):
        from t265_reborn.sdk import SDKSource
        for options in ({'enable_map_preservation': 1}, {'exposure': True}):
            with self.assertRaises(ValueError):SDKSource(tracking_options=options)
        with self.assertRaises(ValueError):
            SDKSource(recording='synthetic.bag', tracking_options={'enable_map_preservation': True})

    def test_owned_sdk_handles_release_after_stop_and_restore(self):
        from t265_reborn.sdk import SDKSource
        events = []
        class Sensor:
            def stop(self):events.append('stop')
            def close(self):events.append('close')
            def clear_notifications_callback(self):events.append('notifications')
            def release_native(self):events.append('sensor-release')
        class Owner:
            def __init__(self, name):self.name = name
            def release_native(self):events.append(self.name + '-release')
        source = SDKSource()
        sensor = Sensor()
        source.running = source.opened = source._notification_sensors = source._owned_sensors = [sensor]
        source.device = Owner('device')
        source.context = Owner('context')
        source.close()
        self.assertEqual(events, ['stop', 'close', 'notifications', 'sensor-release',
                                  'device-release', 'context-release'])
        source.close()
        self.assertEqual(len(events), 6)

    def test_tracking_options_restore_after_partial_native_failure(self):
        from types import SimpleNamespace
        from t265_reborn.sdk import SDKSource
        class Sensor:
            values={1:0.,2:1.}
            def supports(self,option):return True
            def is_option_read_only(self,option):return False
            def get_option(self,option):return self.values[option]
            def set_option(self,option,value):
                if option==2 and value==0.:raise RuntimeError('injected option rejection')
                self.values[option]=value
        sensor=Sensor()
        source=SDKSource(tracking_options={'enable_map_preservation': True, 'enable_mapping': False})
        source.rs=SimpleNamespace(option=SimpleNamespace(enable_map_preservation=1, enable_mapping=2))
        with self.assertRaisesRegex(RuntimeError,'option rejection'):source._configure_tracking(sensor)
        self.assertEqual(sensor.values[1],1.)
        source.close()
        self.assertEqual(sensor.values,{1:0.,2:1.})
        self.assertFalse(source._changed_options)

    def test_native_callback_does_not_retain_source_and_ignores_late_notice(self):
        import gc
        import weakref
        from types import SimpleNamespace
        from t265_reborn.sdk import SDKSource, _weak_callback
        source=SDKSource()
        source.rs=SimpleNamespace(notification_category=SimpleNamespace(pose_relocalization=5))
        native_callback=_weak_callback(source._notification)
        notice=SimpleNamespace(get_category=lambda:5)
        native_callback(notice)
        self.assertEqual(source.epoch,1)
        source.close()
        native_callback(notice)
        self.assertEqual(source.epoch,1)
        reference=weakref.ref(source)
        del source
        gc.collect()
        self.assertIsNone(reference())
        native_callback(notice)  # A C++ holder may briefly outlive the consumer.

    def test_mapping_dependency_order_is_restored_after_vio_only_configuration(self):
        from types import SimpleNamespace
        from t265_reborn.sdk import SDKSource
        names = ['enable_mapping', 'enable_relocalization', 'enable_pose_jumping',
                 'enable_map_preservation', 'enable_dynamic_calibration']
        class Sensor:
            def __init__(self):
                self.values = {name: float(name != 'enable_map_preservation') for name in names}
                self.original = dict(self.values)
                self.writes = []
            def supports(self, option):
                return option in ('enable_mapping', 'enable_dynamic_calibration') or bool(self.values['enable_mapping'])
            def is_option_read_only(self, option):return False
            def get_option(self, option):return self.values[option]
            def set_option(self, option, value):
                if not self.supports(option):raise RuntimeError('dependent option disabled by mapping')
                self.writes.append((option, value));self.values[option] = value
        sensor = Sensor()
        source = SDKSource(tracking_options=dict.fromkeys(names, False))
        source.rs = SimpleNamespace(option=SimpleNamespace(**dict(zip(names, names))))
        source._configure_tracking(sensor)
        self.assertEqual(sensor.writes[-1], ('enable_mapping', 0.))
        self.assertFalse(any(sensor.values.values()))
        count = len(sensor.writes)
        source.close()
        self.assertEqual(sensor.writes[count], ('enable_mapping', 1.))
        self.assertEqual(sensor.values, sensor.original)

    def test_unchanged_tracking_flags_do_not_require_restore_writes(self):
        from types import SimpleNamespace
        from t265_reborn.sdk import SDKSource
        sensor = SimpleNamespace(supports=lambda option: True,
                                 is_option_read_only=lambda option: False,
                                 get_option=lambda option: 0.,
                                 set_option=lambda *_: self.fail('unchanged option must not be written'))
        source = SDKSource(tracking_options={'enable_map_preservation': False})
        source.rs = SimpleNamespace(option=SimpleNamespace(enable_map_preservation=1))
        source._configure_tracking(sensor)
        self.assertFalse(source._changed_options)
        source.close()

    def test_shutdown_reports_failure_after_attempting_all_cleanup(self):
        from t265_reborn.sdk import SDKSource
        closed=[]
        class Sensor:
            def stop(self):raise RuntimeError('injected stop failure')
            def close(self):closed.append(True)
        source=SDKSource();sensor=Sensor()
        source.running=[sensor];source.opened=[sensor]
        with self.assertRaisesRegex(RuntimeError,'SDK cleanup failed'):
            source.close()
        self.assertEqual(closed,[True])
        self.assertFalse(source.running);self.assertFalse(source.opened)
        self.assertIsNone(source.device);self.assertIsNone(source.context)
        self.assertTrue(source.stop_event.is_set())

    def test_always_policy_recovers_from_missing_pose_and_new_epoch(self):
        import csv
        from dataclasses import replace
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.pipeline import run
        original=SyntheticSource(frames=5)
        frames=list(original)
        frames[0]=replace(frames[0],pose=None)
        for i in (3,4):
            t=frames[i].pose.T_world_pose.copy();t[0,3]+=1.
            frames[i]=replace(frames[i],pose=replace(frames[i].pose,T_world_pose=t,epoch=1))
        class Source:
            calibration=original.calibration
            def __iter__(self):return iter(frames)
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)/'run'
            summary=run(Source(),out,policy='always',max_frames=5)
            self.assertEqual(summary['integrated_frames'],4)
            with (out/'metrics.csv').open() as stream:
                rows=list(csv.DictReader(stream))
            self.assertEqual(rows[3]['reason'],'pose-epoch-reference-reset')
            self.assertEqual(rows[3]['epoch_reset'],'True')
            self.assertEqual(rows[4]['decision'],'PASS')

    def test_small_pose_reversal_is_dropped_not_a_new_epoch(self):
        from t265_reborn.sdk import SDKSource
        from t265_reborn.model import Pose
        source=SDKSource()
        source.poses.push(Pose(10.,'global',np.eye(4)))
        with source.lock:
            self.assertEqual(source._pose_time_decision(10.005,'global'),'accept')
            self.assertEqual(source._pose_time_decision(9.99,'global'),'drop')
        self.assertEqual((source.epoch,source.pose_reordered_dropped),(0,1))
        self.assertAlmostEqual(source.pose_reorder_max_s,.01)
        with source.lock:
            self.assertEqual(source._pose_time_decision(8.,'global'),'reset')
        self.assertEqual(source.epoch,1)
        self.assertIn('moved back 2.000000s',source.discontinuities[-1]['reason'])
        source.poses.push(Pose(8.,'global',np.eye(4),epoch=1))
        with source.lock:
            self.assertEqual(source._pose_time_decision(8.1,'device_hardware'),'reset')  # domain change
        self.assertEqual(source.epoch,2)
        source.poses.push(Pose(8.1,'device_hardware',np.eye(4),epoch=2))
        with source.lock:
            self.assertEqual(source._pose_time_decision(7.4,'device_hardware'),'drop')  # late delivery, any size
        self.assertEqual(source.epoch,2)
        source.close()

    def test_relocalization_drops_unaligned_buffered_data(self):
        from types import SimpleNamespace
        from t265_reborn.sdk import SDKSource
        from t265_reborn.model import Pose
        source=SDKSource()
        source.rs=SimpleNamespace(notification_category=SimpleNamespace(pose_relocalization=5))
        source.poses.push(Pose(1.,'sensor',np.eye(4)))
        source.pending[1].append('old left')
        source.stereo.put_nowait('old pair')
        source._notification(SimpleNamespace(get_category=lambda:5))
        self.assertEqual(source.epoch,1)
        self.assertIsNone(source.poses.nearest(1.,'sensor'))
        self.assertTrue(source.stereo.empty())
        self.assertFalse(source.pending[1])
        source.poses.push(Pose(1.001,'sensor',np.eye(4),epoch=1))
        self.assertEqual(source.poses.latest().epoch,1)
        source._notification(SimpleNamespace(get_category=lambda:0))
        self.assertEqual(source.epoch,1)

@unittest.skipUnless(HAVE_STACK,"Use project venv/native module")
class RasterReferenceTests(unittest.TestCase):
    def test_zbuffer_keeps_nearest_surface_and_nan_holes(self):
        from t265_reborn.geometry import rasterize_depth
        k=np.array([[1.,0,1],[0,1,1],[0,0,1]])
        points=np.array([[0,0,2],[0,0,1],[0,0,-1],[np.nan,0,1],[1e10,0,1e-12],[1,0,1]])
        z=rasterize_depth(points,k,(3,3),8.)
        self.assertEqual(z[1,1],1.)
        self.assertEqual(z[1,2],1.)
        self.assertEqual(np.isfinite(z).sum(),2)

    def test_known_rig_and_motion_transform_projects_in_declared_camera(self):
        from t265_reborn.geometry import rasterize_depth,transform
        k=np.array([[20.,0,2],[0,20,2],[0,0,1]])
        t=np.eye(4);t[0,3]=.1
        # Known same-time rig point moves one pixel; independently measured body
        # motion of -.1m cancels that offset at the target observation.
        point=np.array([[0.,0.,2.]])
        shifted=rasterize_depth(transform(point,t),k,(5,5))
        self.assertEqual(shifted[2,3],2.)
        motion=np.eye(4);motion[0,3]=-.1
        corrected=rasterize_depth(transform(point,motion@t),k,(5,5))
        self.assertEqual(corrected[2,2],2.)
        self.assertTrue(np.isnan(corrected[2,3]))
        with self.assertRaises(ValueError):rasterize_depth(point,np.zeros((3,3)),(5,5))

if __name__=='__main__': unittest.main()
