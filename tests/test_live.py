from pathlib import Path
import sys
import threading
import time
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
class ClockMapperTests(unittest.TestCase):
    def test_identity_for_host_synchronized_global_time(self):
        from t265_reborn.live import ClockMapper
        clock=ClockMapper()
        now=time.monotonic_ns()
        lag=clock.observe(clock.wall_s(now)-.004,'TimestampDomain.global_time',now)
        self.assertAlmostEqual(lag,.004,places=6)
        self.assertEqual(clock.selected,'sensor-identity')
        self.assertEqual(clock.stamp(12.5),12.5)

    def test_min_offset_for_device_clock_and_reset_on_domain_change(self):
        from t265_reborn.live import ClockMapper
        clock=ClockMapper(window=10)
        now=time.monotonic_ns()
        base=clock.wall_s(now)
        clock.observe(1.0,'hardware',now)
        clock.observe(1.1,'hardware',now+int(.103e9))   # 3ms more transport delay
        self.assertEqual(clock.selected,'min-offset')
        self.assertAlmostEqual(clock.stamp(2.0),base-1.0+2.0,places=6)
        clock.observe(5.0,'TimestampDomain.global_time',now)
        self.assertEqual(clock.clock,'TimestampDomain.global_time')
        self.assertEqual(clock.selected,'min-offset')  # first lag is not within 1s of wall time
        with self.assertRaises(ValueError):ClockMapper(mode='guess')


class _SlowDepth:
    backend='slow-test-backend'
    def __init__(self,inner,delay):self.inner,self.delay,self.R1,self.K=inner,delay,inner.R1,inner.K
    def compute(self,frame):
        time.sleep(self.delay)
        return self.inner.compute(frame)


class _LiveLikeSource:
    """Poses at 200Hz on their own thread, stereo at 30Hz, like SDKSource."""
    def __init__(self,seconds=1.5):
        from t265_reborn.sources import SyntheticSource,PoseChannel
        self.synthetic=SyntheticSource(frames=int(seconds*30))
        self.calibration=self.synthetic.calibration
        self.poses=PoseChannel(2048);self.stop_event=threading.Event();self.seconds=seconds
        self.pushed=0

    def _pose_thread(self,start):
        from t265_reborn.model import Pose
        i=0
        while not self.stop_event.is_set() and i<self.seconds*200:
            t=i/200;target=start+t
            delay=target-time.monotonic()
            if delay>0:time.sleep(delay)
            T=np.eye(4);T[0,3]=t*.09
            self.poses.push(Pose(t,'synthetic',T,3,sequence=i,receive_ns=time.monotonic_ns()));self.pushed+=1;i+=1

    def __iter__(self):
        from dataclasses import replace
        start=time.monotonic()
        threading.Thread(target=self._pose_thread,args=(start,),daemon=True).start()
        for frame in self.synthetic:
            delay=start+frame.timestamp_s-time.monotonic()
            if delay>0 and self.stop_event.wait(delay):break
            yield replace(frame,receive_ns=time.monotonic_ns())


@unittest.skipUnless(HAVE_STACK,"Use project venv and build/native for processing tests")
class LiveMapperTests(unittest.TestCase):
    def setUp(self):cv2.setNumThreads(1)

    def test_paced_replay_maps_and_publishes(self):
        from t265_reborn.live import LiveMapper,PacedSource,MemorySink
        from t265_reborn.sources import SyntheticSource
        source=PacedSource(SyntheticSource(frames=12),speed=2.)
        sink=MemorySink()
        begin=time.monotonic()
        summary=LiveMapper(source,sink,profile='live-desktop',queue_size=8,map_period_s=.1).run(10)
        self.assertGreater(time.monotonic()-begin,11/30/2-.02)  # paced, not instantaneous
        self.assertEqual(summary['errors'],[])
        self.assertEqual(summary['threads_alive_after_stop'],[])
        self.assertEqual(summary['counters']['frames_in'],12)
        self.assertEqual(summary['counters']['processed']+summary['counters']['queue_dropped'],12)
        self.assertGreater(summary['counters']['integrated'],0)
        self.assertGreater(summary['map_cells'],0)
        self.assertGreater(len(sink.maps),0)
        self.assertGreater(len(sink.poses),0)
        self.assertTrue(sink.started['depth_backend'].startswith('opencv-sgbm-cpu'))
        self.assertEqual(summary['clock']['selected'],'min-offset')
        self.assertIn('paced-replay',next(iter(PacedSource(SyntheticSource(frames=1)))).provenance)
        self.assertTrue(source.stop_event.is_set())  # stop ends iteration promptly

    def test_slow_depth_does_not_block_pose_delivery_and_drops_oldest(self):
        from t265_reborn.live import LiveMapper,MemorySink
        from t265_reborn.depth import StereoDepth
        source=_LiveLikeSource(1.5);sink=MemorySink()
        mapper=LiveMapper(source,sink,profile='live-edge',queue_size=1,pose_rate_hz=1000,
                          depth_factory=lambda c:_SlowDepth(StereoDepth(c),.25))
        summary=mapper.run(1.8)
        c=summary['counters']
        self.assertEqual(summary['errors'],[])
        self.assertLessEqual(c['processed'],9)            # depth ran at <=4Hz
        self.assertGreater(c['queue_dropped'],20)         # latest-first backpressure
        # Every pushed pose is either forwarded or counted as rate-limited; most are forwarded.
        self.assertGreater(c['poses_published'],.6*source.pushed)
        self.assertLess(summary['pose_publish_host_latency_ms']['p95'],50)
        self.assertEqual(summary['depth_backend'],'slow-test-backend')
        self.assertEqual(c['pose_reversals'],0)

    def test_decimation_and_failed_backend(self):
        from t265_reborn.live import LiveMapper,PacedSource
        from t265_reborn.sources import SyntheticSource
        summary=LiveMapper(PacedSource(SyntheticSource(frames=9),speed=10.),decimation=3,queue_size=8).run(10)
        self.assertEqual(summary['errors'],[])
        self.assertEqual(summary['counters']['decimated'],6)
        self.assertEqual(summary['counters']['processed'],3)
        def broken(_):raise RuntimeError('backend init failed')
        with self.assertRaises(RuntimeError):
            LiveMapper(PacedSource(SyntheticSource(frames=3)),depth_factory=broken).start()
        with self.assertRaises(ValueError):LiveMapper(PacedSource(SyntheticSource(frames=3)),profile='desktop')

    def test_resize_inside_worker_uses_resized_calibration(self):
        from t265_reborn.live import LiveMapper,PacedSource,MemorySink
        from t265_reborn.sources import SyntheticSource
        sink=MemorySink()
        summary=LiveMapper(PacedSource(SyntheticSource(frames=4),speed=10.),sink,resize=(96,64),queue_size=8).run(10)
        self.assertEqual(summary['image_size'],[96,64])
        self.assertEqual(summary['counters']['processed'],4)
        self.assertEqual(sink.started['calibration'].width,96)


@unittest.skipUnless(HAVE_STACK,"Use project venv and build/native for processing tests")
class RosLiveFrameTests(unittest.TestCase):
    """ROS-free checks of the declared live TF tree and message layouts."""
    def test_map_world_axes_follow_rep103(self):
        from t265_reborn.ros_live import T_map_world
        from t265_reborn.model import rigid
        t=rigid(T_map_world())
        np.testing.assert_allclose(t[:3,:3]@[0,0,-1],[1,0,0])   # T265 forward (-Z) -> ROS +X
        np.testing.assert_allclose(t[:3,:3]@[0,1,0],[0,0,1])    # T265 up (+Y) -> ROS +Z
        np.testing.assert_allclose(t[:3,:3]@[1,0,0],[0,-1,0])   # T265 right (+X) -> ROS -Y

    def test_optical_chain_matches_mapping_transform(self):
        from t265_reborn.ros_live import T_pose_rectified,transform_fields
        from t265_reborn.geometry import world_rectified,quaternion_matrix
        from t265_reborn.model import Pose
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.depth import StereoDepth
        source=SyntheticSource(frames=1);stereo=StereoDepth(source.calibration)
        T=np.eye(4);T[:3,:3]=quaternion_matrix([.1,.2,.3,.927]);T[:3,3]=[1,2,3]
        pose=Pose(0,'synthetic',T,3)
        chain=pose.T_world_pose@T_pose_rectified(source.calibration,stereo.R1)
        np.testing.assert_allclose(chain,world_rectified(pose,source.calibration,stereo.R1),atol=1e-12)
        f=transform_fields(T,'t265_world','t265_pose',1.25)
        np.testing.assert_allclose(quaternion_matrix(f['rotation_xyzw']),T[:3,:3],atol=1e-9)
        self.assertEqual((f['stamp']['sec'],f['stamp']['nanosec']),(1,250000000))

    def test_cloud_layout_drops_nonfinite(self):
        from t265_reborn.ros_live import cloud_fields
        f=cloud_fields(np.array([[1,2,3],[np.nan,0,0],[4,5,6]]),2.,'t265_world')
        self.assertEqual((f['width'],f['point_step'],f['row_step']),(2,12,24))
        np.testing.assert_array_equal(np.frombuffer(f['data'],'<f4').reshape(-1,3),[[1,2,3],[4,5,6]])
        f=cloud_fields(np.array([[1,2,3],[np.nan,0,0],[4,5,6]]),2.,'t265_world',intensity=[7,8,9])
        self.assertEqual((f['width'],f['point_step'],f['fields'][-1]),(2,16,('intensity',12)))
        np.testing.assert_array_equal(np.frombuffer(f['data'],'<f4').reshape(-1,4)[:,3],[7,9])

    def test_depth_cloud_intensity_follows_cloud_order(self):
        from t265_reborn.ros_live import depth_cloud
        from t265_reborn.depth import DepthResult
        z=np.full((4,6),np.nan,np.float32);z[1,2]=1.;z[3,4]=2.;z[2,2]=-1.
        left=np.arange(24,dtype=np.uint8).reshape(4,6)
        K=np.array([[10.,0,3],[0,10.,2],[0,0,1]])
        d=DepthResult(left,None,None,z,np.isfinite(z),K,np.eye(3),.064,'t',{})
        points,intensity=depth_cloud(d)
        np.testing.assert_allclose(points[:,2],[1.,2.]);np.testing.assert_array_equal(intensity,[8,22])
        self.assertIsNone(depth_cloud(DepthResult(None,None,None,z,None,K,np.eye(3),.064,'t',{}))[1])

    def test_point_map_dedupes_voxels_bounds_and_resets_on_epoch(self):
        from t265_reborn.pointmap import PointMap
        m=PointMap(voxel_m=.1,capacity=1000,max_range_m=4.)
        T=np.eye(4);T[:3,3]=[10,0,0]
        m.insert([[0,0,1],[.01,.01,1.01],[0,0,9],[0,0,-1],[np.nan,0,1]],T,1,[5,6,7,8,9])
        self.assertEqual(len(m.points),1)                     # same voxel, out of range, behind, NaN
        np.testing.assert_allclose(m.points[0],[10,0,1],atol=1e-6)
        self.assertEqual(m.intensity[0],5)                    # first point of a frame in the voxel
        m.insert([[0,0,1]],T,1,[1]);self.assertEqual((len(m.points),m.intensity[0]),(1,1))
        grid=np.stack(np.meshgrid(np.arange(40),np.arange(40),indexing='ij'),-1).reshape(-1,2)*.1
        m.insert(np.c_[grid*.05,np.full(len(grid),1.)],np.eye(4),1)
        many=np.c_[grid,np.full(len(grid),1.5)]-[2,2,0]
        m.insert(many,np.eye(4),1)
        self.assertLessEqual(len(m.points),1100);self.assertGreater(m.evicted,0)   # capacity +10% slack
        m.insert([[0,0,1]],np.eye(4),2)
        self.assertEqual((len(m.points),m.stats()['epoch_resets']),(1,1))
        with self.assertRaises(ValueError):m.insert([[0,0,1]],np.eye(4),2,[1,2])


@unittest.skipUnless(HAVE_STACK,"Use project venv and build/native for processing tests")
class StreamTests(unittest.TestCase):
    def test_live_results_roundtrip_through_stream(self):
        import io
        from t265_reborn.live import LiveMapper,PacedSource,MemorySink
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.stream import StreamSink,relay,read_records
        buffer=io.BytesIO()
        sink=StreamSink(buffer,depth_hz=60.)
        summary=LiveMapper(PacedSource(SyntheticSource(frames=6),speed=10.),sink,queue_size=8,map_period_s=.05).run(10)
        self.assertEqual(summary['errors'],[])
        buffer.seek(0);out=MemorySink();counts=relay(buffer,out)
        self.assertEqual(counts['start'],1)
        self.assertEqual(counts['pose'],len(out.poses))
        self.assertGreater(counts['depth'],0);self.assertGreater(counts['map'],0)
        self.assertEqual(out.started['calibration'].digest,SyntheticSource(frames=1).calibration.digest)
        self.assertEqual(out.maps[-1][0],summary['map_cells'])
        self.assertGreater(out.depths[-1][3],.3)      # valid fraction survives float16 transfer
        integrated=[d[4] for d in out.depths if d[4]['integrated']]
        self.assertTrue(integrated and all(d['T_world_optical'].shape==(4,4) for d in integrated))
        self.assertTrue(all(d['epoch'] is not None for d in integrated))
        records=[r for r in read_records(io.BytesIO(buffer.getvalue())) if r[0]=='depth']
        self.assertTrue(all(r[2]['left'].dtype==np.uint8 and r[2]['left'].shape==r[2]['depth'].shape for r in records))
        self.assertEqual(sink.bytes,len(buffer.getvalue()))
        with self.assertRaises(ValueError):list(read_records(io.BytesIO(b'XXXX'+bytes(4))))
        with self.assertRaises(EOFError):list(read_records(io.BytesIO(buffer.getvalue()[:50])))
        empty=io.BytesIO();StreamSink(empty).on_map(np.zeros((0,3),np.float32),.1,None,1.)
        empty.seek(0);records=list(read_records(empty))
        self.assertEqual(records[0][2]['occupied'].shape,(0,3))  # empty map before first insertion


if __name__=="__main__":
    unittest.main()
