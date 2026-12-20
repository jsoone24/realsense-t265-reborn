"""Wire/ownership checks before connecting the experimental server to vhci."""
import errno
import io
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import usbip_protocol as wire


class Backend:
    def __init__(self):
        self.calls = []
        self.callback = None

    def descriptor(self):
        return b'\0' * wire.DESC.size, b'\xff\0\0\0'

    def open(self): self.calls.append('open')
    def close(self): self.calls.append('close')
    def control(self, kind, request, value, index, length, payload):
        return (length, bytes(range(length))) if kind & 128 else (len(payload), b'')
    def submit(self, sequence, endpoint, length, payload, flags, callback):
        self.calls.append(('submit', endpoint, length, payload))
        self.callback = lambda status=0, actual=0, data=b'': callback(sequence, status, actual, data)
        return sequence
    def cancel(self, transfer): self.calls.append(('cancel', transfer))
    def error_status(self, error): return -errno.EIO


def submit(sequence, direction, endpoint, length, payload=b'', setup=b'\0'*8, packets=0):
    return struct.pack('!IIIIIIiiii8s', 1, sequence, wire.DEVICE_ID, direction, endpoint,
                       0, length, 0, packets, 0, setup) + payload


def unlink(sequence, target):
    return struct.pack('!IIIIII24x', 2, sequence, wire.DEVICE_ID, 0, 0, target)


class USBIPProtocolTests(unittest.TestCase):
    def test_superspeed_uses_linux_enum(self):
        self.assertEqual(wire.usbip_speed(3),3)
        self.assertEqual(wire.usbip_speed(4),5)
        self.assertEqual(wire.usbip_speed(5),6)

    def session(self, data):
        backend, output = Backend(), []
        return wire.Session(io.BytesIO(data), output.append, backend), backend, output

    def test_list_wire_lengths_and_import_bus_guard(self):
        s, b, out = self.session(bytes.fromhex('0111800500000000'))
        s.run()
        self.assertEqual(out[0][:12], bytes.fromhex('011100050000000000000001'))
        self.assertEqual(len(out[0]), 12+312+4)
        s, b, out = self.session(bytes.fromhex('0111800300000000') + b'other'.ljust(32,b'\0'))
        s.run()
        self.assertEqual(out, [bytes.fromhex('0111000300000001')])
        self.assertEqual(b.calls, [])

    def test_control_and_out_do_not_append_out_payload(self):
        setup=struct.pack('<BBHHH', 0x80, 6, 0x100, 0, 4)
        s, b, out = self.session(submit(7,1,0,4,setup=setup)+submit(8,0,1,3,b'abc'))
        s.urb(); s.urb(); b.callback(0,3)
        self.assertEqual(len(out[0]),52)
        self.assertEqual(out[0][48:],b'\0\1\2\3')
        self.assertEqual(len(out[1]),48)
        self.assertEqual(struct.unpack('!i',out[1][24:28])[0],3)
        self.assertEqual(out[1][8:20],b'\0'*12)

    def test_successful_unlink_replaces_submit_reply(self):
        s, b, out = self.session(submit(7,1,1,8)+unlink(8,7))
        s.urb(); s.urb()
        self.assertEqual(out,[])
        b.callback(-errno.ECONNRESET,0)
        self.assertEqual(len(out),1)
        self.assertEqual(struct.unpack('!II',out[0][:8]),(4,8))
        self.assertEqual(struct.unpack('!i',out[0][20:24])[0],-errno.ECONNRESET)
        self.assertEqual(s.pending_bytes,0)

    def test_unlink_after_completion_returns_zero(self):
        s, b, out = self.session(submit(7,1,1,8)+unlink(8,7))
        s.urb(); b.callback(0,2,b'ab'); s.urb()
        self.assertEqual([struct.unpack('!I',v[:4])[0] for v in out],[3,4])
        self.assertEqual(struct.unpack('!i',out[-1][20:24])[0],0)

    def test_invalid_lengths_iso_and_control_mismatch(self):
        for data in [submit(1,1,1,-1),submit(1,1,1,wire.MAX_TRANSFER+1),
                     submit(1,1,1,1,packets=3),submit(1,1,0,4)]:
            s,b,out=self.session(data)
            with self.assertRaises(wire.ProtocolError):s.urb()
            self.assertEqual(b.calls,[])

    def test_pending_limit_and_duplicate_sequence(self):
        s,b,out=self.session(submit(1,1,1,1)*2)
        s.urb()
        with self.assertRaises(wire.ProtocolError):s.urb()
        s,b,out=self.session(b''.join(submit(i,1,1,1) for i in range(wire.MAX_PENDING+1)))
        for _ in range(wire.MAX_PENDING+1):s.urb()
        self.assertEqual(len(s.pending),wire.MAX_PENDING)
        self.assertEqual(struct.unpack('!i',out[0][20:24])[0],-errno.ENOMEM)

    def test_backend_overflow_is_bounded(self):
        s,b,out=self.session(submit(1,1,1,2))
        s.urb();b.callback(0,3,b'abc')
        self.assertEqual(len(out[0]),48)
        self.assertEqual(struct.unpack('!i',out[0][20:24])[0],-errno.EOVERFLOW)

    def test_import_closes_backend_on_partial_urb(self):
        data=bytes.fromhex('0111800300000000')+b'1-1'.ljust(32,b'\0')+b'\0\0'
        s,b,out=self.session(data);s.run()
        self.assertEqual(b.calls,['open','close'])
        self.assertEqual(len(out[0]),320)


if __name__ == '__main__': unittest.main()
