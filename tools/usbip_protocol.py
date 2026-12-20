"""Bounded USB/IP 1.1.1 bulk/control transport for the T265 diagnostic.

Wire format and unlink semantics follow docs.kernel.org/usb/usbip_protocol.html.
No camera, socket, driver, or system access occurs when importing this module.
"""
import errno
import struct
import threading

VERSION = 0x0111
DEVICE_ID = 0x10001
BUS_ID = b'1-1'
MAX_TRANSFER = 16 * 1024 * 1024
MAX_PENDING_BYTES = 64 * 1024 * 1024
MAX_PENDING = 128
DESC = struct.Struct('!256s32sIIIHHHBBBBBB')
HEADER = struct.Struct('!IIIII')
SUBMIT = struct.Struct('!Iiiii8s')
REPLY = struct.Struct('!IIIIIiiiii8s')


def usbip_speed(libusb_speed):
    # Linux reserves speed 4 for wireless; libusb uses 4 for SuperSpeed.
    return {0: 0, 1: 1, 2: 2, 3: 3, 4: 5, 5: 6}[libusb_speed]


class ProtocolError(ValueError):
    pass


def read_exact(reader, size):
    chunks = bytearray()
    while len(chunks) < size:
        part = reader.read(size - len(chunks))
        if not part:
            raise EOFError('USB/IP peer disconnected')
        chunks.extend(part)
    return bytes(chunks)


def reply(command, sequence, status=0, actual=0):
    # Server basic-header devid/direction/ep must all be zero.
    return REPLY.pack(command, sequence, 0, 0, 0, status, actual, 0, 0, 0, b'')


class Session:
    """Backend supplies descriptor, open/control/submit/cancel/close operations.

    submit invokes complete(sequence, status, actual, payload); status is a Linux
    negative errno, payload is IN data only. send must write one complete packet.
    """
    def __init__(self, reader, send, backend):
        self.reader, self.send, self.backend = reader, send, backend
        self.pending = {}
        self.pending_bytes = 0
        self.lock = threading.RLock()
        self.closed = False
        self.counts = dict(submit=0, unlink=0, completed=0, rejected=0)

    def complete(self, sequence, status, actual, payload=b''):
        with self.lock:
            item = self.pending.pop(sequence, None)
            if item is None or self.closed:
                return
            self.pending_bytes -= item['length']
            if item['unlink'] is not None:
                self.send(reply(4, item['unlink'], -errno.ECONNRESET))
            else:
                if not 0 <= actual <= item['length']:
                    status, actual, payload = -errno.EOVERFLOW, 0, b''
                if (item['direction'] == 1 and len(payload) != actual) or (item['direction'] == 0 and payload):
                    status, actual, payload = -errno.EPROTO, 0, b''
                self.send(reply(3, sequence, status, actual) + payload)
            self.counts['completed'] += 1

    def unlink(self, sequence, target):
        self.counts['unlink'] += 1
        with self.lock:
            item = self.pending.get(target)
            if item is None:
                self.send(reply(4, sequence, 0))
                return
            if item['unlink'] is not None:
                raise ProtocolError('Duplicate unlink request')
            item['unlink'] = sequence
            transfer = item['transfer']
        self.backend.cancel(transfer)

    def urb(self):
        command, sequence, device, direction, endpoint = HEADER.unpack(read_exact(self.reader, 20))
        tail = read_exact(self.reader, 28)
        if device != DEVICE_ID or direction not in (0, 1) or endpoint > 15:
            raise ProtocolError('Invalid device, direction or endpoint')
        if command == 2:
            if endpoint != 0:
                raise ProtocolError('Unlink endpoint must be zero')
            self.unlink(sequence, struct.unpack('!I', tail[:4])[0])
            return
        if command != 1:
            raise ProtocolError('Unsupported USB/IP command')
        flags, length, start_frame, packets, interval, setup = SUBMIT.unpack(tail)
        if not 0 <= length <= MAX_TRANSFER or packets not in (0, -1):
            raise ProtocolError('Invalid length or unsupported isochronous transfer')
        payload = read_exact(self.reader, length) if direction == 0 else b''
        with self.lock:
            if sequence in self.pending:
                raise ProtocolError('Duplicate pending sequence')
            if len(self.pending) >= MAX_PENDING or self.pending_bytes + length > MAX_PENDING_BYTES:
                self.counts['rejected'] += 1
                self.send(reply(3, sequence, -errno.ENOMEM))
                return
            self.pending[sequence] = dict(length=length, direction=direction, unlink=None, transfer=None)
            self.pending_bytes += length
        self.counts['submit'] += 1
        try:
            if endpoint == 0:
                request_type, request, value, index, setup_length = struct.unpack('<BBHHH', setup)
                if setup_length != length or (request_type >> 7) != direction:
                    raise ProtocolError('Control direction/length differs from setup')
                actual, data = self.backend.control(request_type, request, value, index, length, payload)
                self.complete(sequence, 0, actual, data)
            else:
                transfer = self.backend.submit(sequence, endpoint | direction << 7, length, payload, flags, self.complete)
                with self.lock:
                    if sequence in self.pending:
                        self.pending[sequence]['transfer'] = transfer
        except ProtocolError:
            raise
        except Exception as error:
            self.complete(sequence, self.backend.error_status(error), 0)

    def run(self):
        version, operation, status = struct.unpack('!HHI', read_exact(self.reader, 8))
        if version != VERSION or status != 0:
            raise ProtocolError('Invalid USB/IP management header')
        if operation == 0x8005:
            desc, interfaces = self.backend.descriptor()
            self.send(struct.pack('!HHII', VERSION, 5, 0, 1) + desc + interfaces)
            return
        if operation != 0x8003:
            raise ProtocolError('Unsupported management operation')
        bus = read_exact(self.reader, 32)
        if bus != BUS_ID.ljust(32, b'\0'):
            self.send(struct.pack('!HHI', VERSION, 3, 1))
            return
        self.backend.open()
        desc, _ = self.backend.descriptor()
        if len(desc) != DESC.size:
            raise ProtocolError('Invalid descriptor size')
        self.send(struct.pack('!HHI', VERSION, 3, 0) + desc)
        try:
            while True:
                self.urb()
        except EOFError:
            pass
        finally:
            with self.lock:
                self.closed = True
            self.backend.close()
