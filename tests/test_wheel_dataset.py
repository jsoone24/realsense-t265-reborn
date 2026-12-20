"""Boundary tests for real wheel experiments using only synthetic wire fixtures."""
from pathlib import Path
import sys
import struct
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from openloris_pilot import Binary, decode, fetch_range, fields, grouped_ranges
from openloris_index import parse_prefix, parse_index


def string(value):
    data = value.encode()
    return struct.pack('<I', len(data)) + data


def record(header, data):
    wire = b''
    for key, value in header.items():
        field = key.encode() + b'=' + value
        wire += struct.pack('<I', len(field)) + field
    return struct.pack('<I', len(wire)) + wire + struct.pack('<I', len(data)) + data


class NativeReleaseDiagnosticTests(unittest.TestCase):
    def test_pose_clock_duplicates_fail_without_rewriting_the_measurements(self):
        try:
            from t265_wheel_loopback import pose_time_anomalies
        except ImportError as error:self.skipTest(str(error))
        rows = [{'timestamp_ms': stamp, 'confidence': confidence} for stamp, confidence in
                [(1000., 0), (1000., 0), (1750., 2), (1755., 3), (1755., 3), (1754., 3)]]
        original = [dict(row) for row in rows]
        errors = pose_time_anomalies(rows, 1000., 30.)
        self.assertEqual([error['delta_ms'] for error in errors], [0., -1.])
        self.assertEqual(rows, original)
        self.assertEqual(pose_time_anomalies(rows[:4], 1000., 30.), [])
        self.assertEqual(pose_time_anomalies(rows, None, 30.)[0]['reason'], 'missing_raw_clock_anchor')

    def test_wrapper_destruction_occurs_inside_the_watched_stage(self):
        try:
            import t265_wheel_loopback as module
        except ImportError as error:
            self.skipTest(str(error))
        active, released, stages = [False], [], []
        class Owner:
            def __init__(self, name): self.name = name
            def __del__(self): released.append((self.name, active[0]))
        owners = {name: Owner(name) for name in ('profiles', 'sensor', 'tm', 'device', 'context')}
        def watched(output, name, function, *args):
            stages.append(name)
            active[0] = True
            try:
                return function(*args)
            finally:
                active[0] = False
        with patch.object(module, 'measured_stage', watched):
            module.release_native_handles(None, owners, 'isolation')
        self.assertEqual(owners, {})
        self.assertEqual(released, [(name, True) for name in
                                  ('profiles', 'sensor', 'tm', 'device', 'context')])
        self.assertEqual(stages, ['isolation_release_' + name for name, _ in released])


class VerifiedInputTests(unittest.TestCase):
    def test_changed_bag_is_rejected_before_camera_access(self):
        import hashlib
        import tempfile
        try:
            import t265_wheel_loopback as module
        except ImportError as error:self.skipTest(str(error))
        with tempfile.TemporaryDirectory() as directory:
            bag, proof = Path(directory) / 'raw.bag', Path(directory) / 'verified.json'
            bag.write_bytes(b'synthetic verified bytes')
            expected = hashlib.sha256(bag.read_bytes()).hexdigest()
            original = module.verify_bag(bag, expected, save=proof)
            with patch.object(module, 'digest_file', side_effect=AssertionError('Unexpected large-file reread')):
                self.assertEqual(module.verify_bag(bag, expected, certificate=proof), original)
            bag.write_bytes(b'changed input')
            with self.assertRaises(ValueError):module.verify_bag(bag, expected, certificate=proof)
            with self.assertRaises(ValueError):module.verify_bag(bag, expected)

    def test_proof_does_not_accept_a_new_inode_or_other_digest(self):
        import hashlib
        import tempfile
        try:
            import t265_wheel_loopback as module
        except ImportError as error:self.skipTest(str(error))
        with tempfile.TemporaryDirectory() as directory:
            bag, proof = Path(directory) / 'raw.bag', Path(directory) / 'verified.json'
            bag.write_bytes(b'same bytes')
            expected = hashlib.sha256(bag.read_bytes()).hexdigest()
            module.verify_bag(bag, expected, save=proof)
            with self.assertRaises(ValueError):module.verify_bag(bag, '0' * 64, certificate=proof)
            replacement = Path(directory) / 'replacement.bag';replacement.write_bytes(b'same bytes')
            replacement.replace(bag)
            with self.assertRaises(ValueError):module.verify_bag(bag, expected, certificate=proof)


class BagBoundaryTests(unittest.TestCase):
    def test_tar_and_bag_index_bounds_are_checked_before_download(self):
        import tarfile
        info = tarfile.TarInfo('office1-1.bag');info.size = 100000
        bag_header = record({'op': b'\x03', 'index_pos': struct.pack('<Q', 96000),
                             'conn_count': struct.pack('<I', 1), 'chunk_count': struct.pack('<I', 1)}, b'')
        prefix = info.tobuf() + b'#ROSBAG V2.0\n' + bag_header
        parsed = parse_prefix(prefix, 200000)
        self.assertEqual(parsed['bag_offset'], 512)
        self.assertEqual(parsed['index_pos'], 96000)
        with self.assertRaises(ValueError):parse_prefix(prefix, 1000)
        damaged = bytearray(prefix);damaged[0] = ord('X')
        with self.assertRaises(ValueError):parse_prefix(damaged, 200000)
        oversized = record({'op': b'\x03', 'index_pos': struct.pack('<Q', 4096),
                            'conn_count': struct.pack('<I', 1), 'chunk_count': struct.pack('<I', 1)}, b'')
        with self.assertRaises(ValueError):parse_prefix(info.tobuf() + b'#ROSBAG V2.0\n' + oversized, 200000)

    def test_later_tar_member_checks_absolute_archive_bounds(self):
        import tarfile
        info = tarfile.TarInfo('office1-6.bag');info.size = 100000
        bag_header = record({'op': b'\x03', 'index_pos': struct.pack('<Q', 96000),
                             'conn_count': struct.pack('<I', 1), 'chunk_count': struct.pack('<I', 1)}, b'')
        prefix = info.tobuf() + b'#ROSBAG V2.0\n' + bag_header
        parsed = parse_prefix(prefix, 200000, member_offset=4096, member_name=info.name)
        self.assertEqual(parsed['bag_offset'], 4608)
        with self.assertRaises(ValueError):parse_prefix(prefix, 100000, member_offset=4096, member_name=info.name)
        with self.assertRaises(ValueError):parse_prefix(prefix, 200000, member_offset=1, member_name=info.name)
        with self.assertRaises(ValueError):parse_prefix(prefix, 200000)

    def test_grouping_never_downloads_skipped_or_overlapping_chunks(self):
        groups = grouped_ranges([(0, {'pos': 100}, 10), (1, {'pos': 110}, 5),
                                 (3, {'pos': 200}, 20)], max_bytes=32)
        self.assertEqual([(g['start'], g['end']) for g in groups], [(100, 115), (200, 220)])
        self.assertEqual([i for g in groups for i, _, _ in g['chunks']], [0, 1, 3])
        with self.assertRaises(ValueError):grouped_ranges([(0, {'pos': 100}, 10), (1, {'pos': 109}, 5)])
        with self.assertRaises(ValueError):grouped_ranges([(0, {'pos': 100}, 33)], max_bytes=32)

    def test_footer_rejects_unknown_connections_and_incomplete_chunks(self):
        definition = b''.join(struct.pack('<I', len(field)) + field
                              for field in (b'type=nav_msgs/Odometry', b'md5sum=synthetic'))
        connection = record({'op': b'\x07', 'conn': struct.pack('<I', 0), 'topic': b'/odom'}, definition)
        header = {'op': b'\x06', 'ver': struct.pack('<I', 1), 'chunk_pos': struct.pack('<Q', 4117),
                  'start_time': struct.pack('<II', 10, 123), 'end_time': struct.pack('<II', 11, 456),
                  'count': struct.pack('<I', 1)}
        meta = {'index_pos': 100000, 'conn_count': 1, 'chunk_count': 1}
        connections, chunks = parse_index(connection + record(header, struct.pack('<II', 0, 120)), meta)
        self.assertEqual(connections[0]['type'], 'nav_msgs/Odometry')
        self.assertEqual(chunks[0]['start_ns'], 10000000123)
        for damaged in (record(header, struct.pack('<II', 1, 120)),
                        record(header, struct.pack('<II', 0, 120)[:-1]),
                        record({**header, 'ver': struct.pack('<I', 2)}, struct.pack('<II', 0, 120))):
            with self.assertRaises(ValueError):parse_index(connection + damaged, meta)

    def test_odometry_twist_is_independent_of_pose_and_header_sequence(self):
        header = struct.pack('<III', 10000, 17, 123) + string('base_odom')
        body = (header + string('base_link') + struct.pack('<7d', 123, 456, 789, 0, 0, 0, 1)
                + bytes(36 * 8) + struct.pack('<6d', -.4, 0, 0, 0, 0, .2) + bytes(36 * 8))
        value = decode('/odom', body)
        self.assertEqual(value['pose'][:3], (123., 456., 789.))
        self.assertEqual(value['linear_velocity'], (-.4, 0., 0.))
        self.assertEqual(value['header']['stamp_ns'], 17000000123)
        for truncated in (body[:-1], body[:12]):
            with self.assertRaises(ValueError):
                decode('/odom', truncated)

    def test_invalid_stamp_trailing_data_and_duplicate_bag_fields(self):
        with self.assertRaises(ValueError):
            Binary(struct.pack('<III', 0, 1, 10**9) + string('frame')).header()
        field = struct.pack('<I', 4) + b'op=x'
        with self.assertRaises(ValueError):
            fields(field + field)
        with self.assertRaises(ValueError):
            decode('/gt', struct.pack('<I', 0) + b'junk')

    def test_range_rejection_does_not_read_the_whole_archive(self):
        class Response:
            def __init__(self, status, span, data):
                self.status, self.headers, self.data, self.requests = status, {'Content-Range': span}, data, []
            def __enter__(self):return self
            def __exit__(self, *args):pass
            def read(self, count):self.requests.append(count);return self.data[:count]
        for status, span in [(200, None), (206, 'bytes 0-3/1000')]:
            response = Response(status, span, b'huge archive')
            with patch('urllib.request.urlopen', return_value=response):
                with self.assertRaises(ValueError):fetch_range('https://example.test/data', 8, 4, 1000)
            self.assertEqual(response.requests, [])
        response = Response(206, 'bytes 8-11/1000', b'abcd')
        with patch('urllib.request.urlopen', return_value=response):
            self.assertEqual(fetch_range('https://example.test/data', 8, 4, 1000), b'abcd')
        self.assertEqual(response.requests, [5])


try:
    import numpy as np
    HAVE_NUMPY = True
except ImportError:
    HAVE_NUMPY = False


@unittest.skipUnless(HAVE_NUMPY, 'Optional NumPy processing dependency')
class WheelGeometryTests(unittest.TestCase):
    def test_firmware_pose_association_is_serializable_and_never_bridges_stale_data(self):
        import json
        from openloris_neutral_record import nearest_firmware_pose
        rows = [{'position': [i, 0., 0.], 'quaternion_xyzw': [0., 0., 0., 1.], 'confidence': 3}
                for i in range(3)]
        times = np.array([1., 1.005, 1.010])
        pose = nearest_firmware_pose(rows, times, 1.006)
        self.assertEqual(pose.sequence, 1)
        json.dumps(pose.as_dict(), allow_nan=False)
        self.assertIsNone(nearest_firmware_pose(rows, times, 1.1))
        rows[1]['confidence'] = 1
        self.assertIsNone(nearest_firmware_pose(rows, times, 1.006))

    def test_velocity_audit_uses_independent_gt_in_body_frame(self):
        from t265_reborn.wheel import WheelSample
        from wheel_input_audit import velocity_audit
        # Body forward is world+y; confusing world/body velocity gives a large
        # residual even though the actual encoder input is the correct+x.
        truth = [{'header': {'frame': 'gt_map', 'stamp_ns': int(t * 1e9)},
                  'child': 'base_link', 'translation': [0., .2 * t, 0.],
                  'quaternion_xyzw': [0., 0., np.sqrt(.5), np.sqrt(.5)]}
                 for t in np.linspace(0, 2, 401)]
        wheel = [WheelSample(timestamp_s=float(t), velocity=(.2, 0., 0.), sequence=i)
                 for i, t in enumerate(np.linspace(.1, 1.9, 37))]
        result = velocity_audit(wheel, truth, 0)
        self.assertEqual(result['associated_samples'], 37)
        # Integer nanosecond timestamps round the analytic sample times.
        self.assertLess(result['residual_vector_rmse_mps'], 1e-8)
        self.assertFalse(result['groundtruth_sent_to_firmware'])
        wrong = [WheelSample(timestamp_s=s.timestamp_s, velocity=(0., .2, 0.), sequence=s.sequence) for s in wheel]
        self.assertGreater(velocity_audit(wrong, truth, 0)['residual_vector_rmse_mps'], .28)
        with self.assertRaises(ValueError):velocity_audit(wheel, [{**truth[0], 'child': 'recorded_pose'}], 0)

    def test_echo_diagnostic_distinguishes_loss_from_time_reversal(self):
        from t265_wheel_loopback import raw_echo_anomaly
        gap = raw_echo_anomaly('gyro:0', 24, 115., 22, 105., 115., 105., 'GLOBAL_TIME')
        self.assertEqual(gap['reasons'], ['counter_discontinuity'])
        self.assertEqual((gap['expected_counter'], gap['observed_counter']), (23, 24))
        self.assertEqual(gap['source_delta_ms'], 10.)
        reverse = raw_echo_anomaly('gyro:0', 23, 104., 22, 105., 110., 105., 'GLOBAL_TIME')
        self.assertEqual(reverse['reasons'], ['timestamp_not_increasing'])
        self.assertEqual(reverse['timestamp_delta_ms'], -1.)
        # Continuing from the last observed sample does not cascade a lost23.
        self.assertIsNone(raw_echo_anomaly('gyro:0', 25, 120., 24, 115., 120., 115., 'GLOBAL_TIME'))
        unknown = raw_echo_anomaly('gyro:0', 25, np.nan, 24, 115., None, 115., 'GLOBAL_TIME')
        self.assertIn('nonfinite_timestamp', unknown['reasons'])
        self.assertIn('counter_absent_from_verified_input', unknown['reasons'])
        self.assertIsNone(unknown['observed_timestamp_ms'])

    def test_encoder_conversion_never_reads_pose(self):
        from t265_reborn.wheel import encoder_samples
        rows = [{'header': {'stamp_ns': 10**18 + 50_000_000, 'seq': 0},
                 'child': 'base_link', 'linear_velocity': [-.3, 0., 0.], 'pose': 'forbidden'}]
        sample, = encoder_samples(rows, 10**18)
        self.assertAlmostEqual(sample.timestamp_s, .05)
        self.assertEqual(sample.velocity, (-.3, 0., 0.))
        with self.assertRaises(ValueError):encoder_samples(rows + rows, 10**18)
        with self.assertRaises(ValueError):encoder_samples([{**rows[0], 'child': 'odom'}], 10**18)

    def test_wheel_configuration_is_sensor_to_pose_axis_angle(self):
        import json
        from t265_reborn.wheel import WheelCalibration
        t = np.eye(4);t[:3, :3] = [[0., -1., 0.], [1., 0., 0.], [0., 0., 1.]];t[:3, 3] = [1., 2., 3.]
        row = json.loads(WheelCalibration(t, .01).as_bytes())['velocimeters'][0]
        np.testing.assert_allclose(row['extrinsics']['W'], [0., 0., np.pi / 2])
        self.assertEqual(row['extrinsics']['T'], [1., 2., 3.])
        with self.assertRaises(ValueError):WheelCalibration(t, 0)
        t[0, 0] = 2
        with self.assertRaises(ValueError):WheelCalibration(t, .01)

    def test_invalid_samples_are_rejected_before_usb(self):
        from t265_reborn.wheel import WheelSample
        for kwargs in ({'timestamp_s': -1}, {'velocity': [np.nan, 0, 0]},
                       {'sequence': 2**32}, {'sensor_id': 2}, {'sensor_id': True}):
            with self.assertRaises(ValueError):WheelSample(**({'timestamp_s': 0., 'velocity': (0, 0, 0), 'sequence': 0} | kwargs))

    def test_metrics_accept_rigid_alignment_and_do_not_fit_scale(self):
        from wheel_fusion_metrics import metrics
        times = np.linspace(0, 2, 101)
        gt = np.repeat(np.eye(4)[None], len(times), axis=0)
        gt[:, 0, 3] = times;gt[:, 1, 3] = .2 * times**2
        align = np.eye(4);align[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]];align[:3, 3] = [10, -3, 2]
        estimated = np.asarray([np.linalg.inv(align) @ pose for pose in gt])
        result = metrics(times, estimated, times, gt)
        self.assertLess(result['ate_rmse_m'], 1e-12)
        self.assertLess(result['rpe_translation_rmse_m'], 1e-12)
        self.assertLess(result['rpe_rotation_rmse_deg'], 1e-9)
        scaled = gt.copy();scaled[:, :3, 3] *= 1.2
        bad = metrics(times, scaled, times, gt)
        self.assertGreater(bad['ate_rmse_m'], .1)
        self.assertGreater(bad['rpe_translation_rmse_m'], .1)

    def test_interpolation_rejects_long_gaps_and_handles_half_turns(self):
        from wheel_fusion_metrics import interpolate
        from t265_reborn.geometry import quaternion_matrix
        t = np.repeat(np.eye(4)[None], 2, axis=0)
        t[1, :3, :3] = quaternion_matrix([0, 0, 1, 0])
        out, valid = interpolate([0, .02], t, [.01])
        self.assertTrue(valid[0])
        np.testing.assert_allclose(out[0, :3, :3] @ [1, 0, 0], [0, 1, 0], atol=1e-8)
        _, valid = interpolate([0, .1], t, [.05])
        self.assertFalse(valid[0])


if __name__ == '__main__':unittest.main()
