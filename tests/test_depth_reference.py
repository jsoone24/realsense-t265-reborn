"""Independent sensor-reference decoding and projection contracts."""
import struct
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
try:
    import numpy as np
except ImportError:
    np=None
from openloris_depth_reference import decode_depth


def text(value):
    value=value.encode();return struct.pack('<I',len(value))+value


def message(pixels, *, bigendian=0,step=4,frame='depth'):
    return (struct.pack('<III',30000,123,456)+text(frame)+struct.pack('<II',2,2)
            +text('mono16')+struct.pack('<BII',bigendian,step,len(pixels))+pixels)


class DepthWireTests(unittest.TestCase):
    def test_native_depth_units_endianness_and_padding_are_explicit(self):
        for endian in (0,1):
            values=struct.pack(('>' if endian else '<')+'4H',1000,0,2500,8000)
            result=decode_depth(message(values,bigendian=endian),2,2,'depth')
            self.assertEqual(result['pixels'],values)
            self.assertEqual(result['bigendian'],endian)
        padded=struct.pack('<3H',1000,0,999)+struct.pack('<3H',2500,8000,999)
        self.assertEqual(decode_depth(message(padded,step=6),2,2,'depth')['step'],6)

    def test_mismatched_frame_truncation_and_trailing_bytes_fail(self):
        data=message(struct.pack('<4H',1000,0,2500,8000))
        for bad in (data[:-1],data+b'x',message(b'\0'*8,frame='color')):
            with self.assertRaises(ValueError):decode_depth(bad,2,2,'depth')


    def test_known_source_alias_is_explicit_and_never_changes_original_header(self):
        data=message(struct.pack('<4H',1000,0,2500,8000),frame='d400_color')
        with self.assertRaises(ValueError):decode_depth(data,2,2,'d400_depth')
        result=decode_depth(data,2,2,'d400_depth',source_header_alias=True)
        self.assertEqual(result['header']['frame'],'d400_color')
        self.assertEqual(result['geometry_frame'],'d400_depth')
        self.assertEqual(result['pixels'],struct.pack('<4H',1000,0,2500,8000))
        self.assertTrue(result['source_header_alias_applied'])
        with self.assertRaises(ValueError):decode_depth(data,2,2,'t265_fisheye1',source_header_alias=True)
