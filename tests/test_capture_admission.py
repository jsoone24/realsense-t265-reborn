"""Offline admission regressions: preserve failed physical arms and pose clocks."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


class PhysicalCaptureAdmissionTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("Optional NumPy dependency unavailable")
        spec = importlib.util.spec_from_file_location("neutral_converter",
            Path(__file__).resolve().parents[1]/"tools/openloris_neutral_record.py")
        self.converter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.converter)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source, self.capture = self.root/"source", self.root/"capture"
        self.source.mkdir();self.capture.mkdir()
        topics = ('/t265/fisheye1/image_raw','/t265/fisheye2/image_raw',
                  '/t265/gyro/sample','/t265/accel/sample')
        keys = ('fisheye:1','fisheye:2','gyro:0','accel:0')
        self.expected = dict(bag_sha256='a'*64,raw_counts=dict.fromkeys(topics,2),
                             raw_sha256=dict.fromkeys(topics,'b'*64))
        self.report = dict(status='CAPTURED_ARM',recorded_pose_forwarded=False,bag_sha256='a'*64,
                           arm_label='raw-1',source_calibration_readback='PASS',
                           calibration_restored=True,tracking_options_restored=True,cleanup_errors=[])
        self.case = dict(status='PASS_CAPTURE',raw_echo_matches=True,label='raw-1',with_wheel=False,
                         errors=[],raw_anomalies=[],counts={**dict.fromkeys(keys,2),'pose:0':2},
                         raw_echo_sha256=dict.fromkeys(keys,'b'*64),sensor_origin_ms=1000.,
                         poses=[dict(timestamp_ms=1100.),dict(timestamp_ms=1105.)])
        self.write()

    def write(self):
        for path,value in ((self.source/'raw-input.json',self.expected),
                           (self.capture/'result.json',self.report),
                           (self.capture/'raw-1.json',self.case),
                           (self.capture/'recovery.json',dict(status='PASS'))):
            path.write_text(json.dumps(value))

    def load(self):
        return self.converter.verified_capture(self.source,self.capture/'result.json','raw-1')

    def test_verified_single_arm_is_read_without_pose_rewriting(self):
        rows=self.load()[2]['poses']
        self.assertEqual(rows,self.case['poses'])
        self.assertEqual(self.load()[0]['status'],'CAPTURED_ARM')

    def test_failed_cleanup_and_recorded_pose_input_are_never_admitted(self):
        for field,value in (('status','FAIL'),('cleanup_errors',['native close failed']),
                            ('calibration_restored',False),('tracking_options_restored',False),
                            ('recorded_pose_forwarded',True)):
            with self.subTest(field=field):
                old=self.report[field];self.report[field]=value;self.write()
                with self.assertRaises(ValueError):self.load()
                self.report[field]=old

    def test_distinct_pose_states_at_same_time_remain_invalid(self):
        self.case['poses'][1]['timestamp_ms']=self.case['poses'][0]['timestamp_ms']
        self.write()
        original=(self.capture/'raw-1.json').read_bytes()
        with self.assertRaisesRegex(ValueError,'strictly increasing'):self.load()
        self.assertEqual(original,(self.capture/'raw-1.json').read_bytes())

    def test_echo_payload_and_condition_identity_are_checked(self):
        for field,value in (('raw_echo_matches',False),('with_wheel',True),('label','raw-2'),
                            ('raw_echo_sha256',dict.fromkeys(self.case['raw_echo_sha256'],'c'*64))):
            with self.subTest(field=field):
                old=self.case[field];self.case[field]=value;self.write()
                with self.assertRaises(ValueError):self.load()
                self.case[field]=old


if __name__=='__main__':
    unittest.main()
