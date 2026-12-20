from pathlib import Path
import csv
import json
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
try:
    import numpy as np
    import cv2
    import _native
    HAVE_STACK = True
except ImportError:
    HAVE_STACK = False


@unittest.skipUnless(HAVE_STACK, "Use project venv and build/native for processing tests")
class ExportTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_calibration_pose_imu_depth_and_ply_roundtrip(self):
        from t265_reborn import export
        from t265_reborn.model import Calibration, Pose
        from t265_reborn.sources import SyntheticSource
        from t265_reborn.depth import StereoDepth
        source = SyntheticSource(frames=2)
        data = export.write_calibration(self.dir/'calibration.json', source.calibration)
        loaded = json.loads((self.dir/'calibration.json').read_text())
        self.assertEqual(Calibration(**loaded['calibration']).digest, source.calibration.digest)
        self.assertEqual(loaded['calibration_sha256'], data['calibration_sha256'])
        with self.assertRaises(FileExistsError):
            export.write_calibration(self.dir/'calibration.json', source.calibration)
        log = export.PoseLog(self.dir/'poses.csv', max_rows=2)
        T = np.eye(4); T[:3, 3] = [1, 2, 3]
        pose = Pose(1.25, 'global', T, 3, epoch=1, sequence=7, receive_ns=99,
                    fields={'velocity': (.1, .2, .3), 'mapper_confidence': 2})
        for _ in range(3):
            log.write(pose)
        log.close()
        rows = list(csv.reader((self.dir/'poses.csv').open()))
        self.assertEqual(rows[0], ['# schema', '1'])
        self.assertEqual(rows[1], list(export.POSE_FIELDS))
        self.assertEqual(len(rows), 4)                # bounded: 2 rows kept, 1 dropped
        self.assertEqual(log.dropped, 1)
        row = dict(zip(rows[1], rows[2]))
        self.assertEqual((float(row['sensor_s']), row['epoch'], row['qw']), (1.25, '1', '1.0'))
        self.assertEqual((row['vx'], row['ax']), ('0.1', ''))  # missing fields stay empty
        frame = next(iter(source))
        frame = frame.__class__(**{**frame.__dict__, 'imu': ({'stream': 'gyro', 'timestamp_s': 1., 'clock': 'g',
                                                               'xyz': [1, 2, 3], 'sequence': 4},)})
        imu = export.ImuLog(self.dir/'imu.csv'); imu.write_frame(frame); imu.close()
        self.assertEqual(list(csv.reader((self.dir/'imu.csv').open()))[2], ['gyro', '1.0', 'g', '4', '1', '2', '3'])
        depth = StereoDepth(source.calibration).compute(frame)
        export.save_depth(self.dir/'d.npz', depth, frame)
        z = np.load(self.dir/'d.npz')
        np.testing.assert_array_equal(z['valid'], depth.valid)
        self.assertEqual(json.loads(str(z['meta']))['calibration_sha256'], frame.calibration_hash)
        cloud = depth.cloud()
        self.assertEqual(export.write_ply(self.dir/'c.ply', np.vstack([cloud, [[np.nan, 0, 0]]])), len(cloud))
        np.testing.assert_array_equal(export.read_ply(self.dir/'c.ply'), cloud)

    def test_events_log(self):
        from t265_reborn import export
        export.write_events(self.dir/'events.jsonl', [{'epoch': 1, 'reason': 'SDK pose relocalization notification',
                                                        'receive_ns': 5}], 9, {'pose_reordered_dropped': 2})
        rows = [json.loads(l) for l in (self.dir/'events.jsonl').read_text().splitlines()]
        self.assertEqual([r['kind'] for r in rows], ['epoch_start', 'device_removed', 'summary'])
        self.assertEqual((rows[0]['epoch'], rows[0]['receive_ns'], rows[2]['pose_reordered_dropped']), (1, 5, 2))

    def test_live_mapper_observers_see_every_pose_and_frame(self):
        from t265_reborn.live import LiveMapper, PacedSource
        from t265_reborn.sources import SyntheticSource
        poses, frames = [], []
        summary = LiveMapper(PacedSource(SyntheticSource(frames=9), speed=10.), decimation=3, queue_size=8,
                             pose_rate_hz=1, pose_observer=poses.append, frame_observer=frames.append).run(10)
        self.assertEqual(summary['errors'], [])
        self.assertEqual(len(frames), 9)              # before decimation
        self.assertEqual(len(poses), 9)               # before pose publication rate limit
        self.assertLess(summary['counters']['poses_published'], 9)


if __name__ == "__main__":
    unittest.main()
