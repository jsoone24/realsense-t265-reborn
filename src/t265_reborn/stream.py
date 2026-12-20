"""Compact framed event stream for LiveMapper results over a pipe (e.g. SSH stdout).

An edge host (Nano) runs sensor, depth and mapping and writes this stream; a display
host decodes it and drives any sink (RosLiveSink) locally. This keeps DDS on loopback
and needs no LAN service. Record: b'T2S1', uint32 header length, JSON header, raw
little-endian arrays listed in the header. No pickle; array sizes are bounded.
"""
import json
import struct
import threading
import time
from types import SimpleNamespace
import numpy as np
from .model import Calibration, Pose

MAGIC = b'T2S1'
MAX_HEADER = 1 << 20
MAX_ARRAY = 64 << 20


def _write(stream, kind, fields, arrays=()):
    specs, blobs = [], []
    for name, value in arrays:
        a = np.ascontiguousarray(value)
        a = a.astype(a.dtype.newbyteorder('<'), copy=False)
        specs.append([name, a.dtype.str, list(a.shape), a.nbytes])
        blobs.append(a.tobytes())
    header = json.dumps({'type': kind, 'fields': fields, 'arrays': specs}, allow_nan=False,
                        separators=(',', ':')).encode()
    record = MAGIC+struct.pack('<I', len(header))+header+b''.join(blobs)
    stream.write(record)
    return len(record)


class StreamSink:
    """LiveMapper sink that serializes results; depth is sent as float16 at a bounded rate."""
    def __init__(self, stream, depth_hz=5., cloud_stride=4, flush=True, image=True):
        if not 0 <= depth_hz <= 60 or not 1 <= cloud_stride <= 32:
            raise ValueError('Invalid stream depth rate/cloud stride')
        self.stream, self.depth_interval = stream, (1/depth_hz if depth_hz else None)
        self.cloud_stride, self.flush, self.image = cloud_stride, flush, image
        self.lock = threading.Lock()
        self._last_depth = None
        self.bytes = 0
        self.records = {}

    def _emit(self, kind, fields, arrays=()):
        with self.lock:
            self.bytes += _write(self.stream, kind, fields, arrays)
            if self.flush:
                self.stream.flush()
            self.records[kind] = self.records.get(kind, 0)+1

    def on_start(self, info):
        c = info['calibration']
        self._emit('start', {'calibration': c.as_dict(), 'depth_backend': info.get('depth_backend'),
                             'mapper_backend': info.get('mapper_backend'), 'profile': info.get('profile'),
                             'config': info.get('config')},
                   [(n, info[n]) for n in ('R_rect_left', 'K_rect') if info.get(n) is not None])

    def on_pose(self, pose, stamp_s):
        self._emit('pose', {'t': pose.timestamp_s, 'clock': pose.clock, 'confidence': pose.confidence,
                            'epoch': pose.epoch, 'sequence': pose.sequence, 'stamp': stamp_s},
                   [('T', pose.T_world_pose)])

    def on_depth(self, frame, depth, stamp_s, mapping):
        # Optional arrays: rectified left image (u8, display texture) and the world
        # placement used by the map (integrated frames only).
        if self.depth_interval is None:
            return
        if self._last_depth is not None and abs(stamp_s-self._last_depth) < .95*self.depth_interval:
            return
        self._last_depth = stamp_s
        arrays = [('depth', depth.depth.astype(np.float16)), ('K', depth.K), ('R', depth.R_rect_left)]
        if self.image and depth.left is not None and np.shape(depth.left) == np.shape(depth.depth):
            arrays.append(('left', np.asarray(depth.left, np.uint8)))
        T = mapping.get('T_world_optical')
        if mapping.get('integrated') and T is not None:
            arrays.append(('T_world_optical', np.asarray(T, np.float64)))
        epoch = mapping.get('epoch')
        self._emit('depth', {'stamp': stamp_s, 'sequence': frame.sequence, 't': frame.timestamp_s,
                             'baseline_m': float(depth.baseline_m), 'backend': depth.backend,
                             'integrated': bool(mapping.get('integrated')),
                             'epoch': None if epoch is None else int(epoch)}, arrays)

    def on_map(self, occupied, resolution, epoch, stamp_s):
        self._emit('map', {'resolution': resolution, 'epoch': epoch, 'stamp': stamp_s},
                   [('occupied', np.asarray(occupied, np.float32))])

    def on_status(self, status):
        self._emit('status', {'status': json.loads(json.dumps(status, default=str))})

    def close(self):
        with self.lock:
            try:
                self.stream.flush()
            except (OSError, ValueError):
                pass


def _read_exact(stream, n):
    data = b''
    while len(data) < n:
        part = stream.read(n-len(data))
        if not part:
            return None if not data else _truncated()
        data += part
    return data


def _truncated():
    raise EOFError('Truncated stream record')


def read_records(stream):
    """Yield (type, fields, arrays) until EOF; malformed input raises."""
    while True:
        prefix = _read_exact(stream, 8)
        if prefix is None:
            return
        if prefix[:4] != MAGIC:
            raise ValueError('Bad stream magic')
        size = struct.unpack('<I', prefix[4:])[0]
        if size > MAX_HEADER:
            raise ValueError('Stream header too large')
        header = json.loads(_read_exact(stream, size) or _truncated())
        arrays = {}
        for name, dtype, shape, nbytes in header['arrays']:
            dt = np.dtype(dtype)
            if nbytes > MAX_ARRAY or dt.kind not in 'fiub' or int(np.prod(shape))*dt.itemsize != nbytes:
                raise ValueError('Invalid stream array')
            # Zero-length arrays (e.g. an empty map before the first insertion) are valid.
            data = _read_exact(stream, nbytes) if nbytes else b''
            if data is None:
                _truncated()
            arrays[name] = np.frombuffer(data, dt).reshape(shape)
        yield header['type'], header['fields'], arrays


def relay(stream, sink, on_record=None):
    """Decode a stream and drive `sink` (e.g. RosLiveSink). Returns record counts."""
    from .depth import DepthResult
    counts = {}
    for kind, f, a in read_records(stream):
        counts[kind] = counts.get(kind, 0)+1
        if on_record:
            on_record(kind, f)
        if kind == 'start':
            sink.on_start({**f, 'calibration': Calibration(**f['calibration']),
                           'R_rect_left': a.get('R_rect_left'), 'K_rect': a.get('K_rect')})
        elif kind == 'pose':
            sink.on_pose(Pose(f['t'], f['clock'], a['T'], f['confidence'], f['epoch'], f['sequence'],
                              time.monotonic_ns()), f['stamp'])
        elif kind == 'depth':
            z = a['depth'].astype(np.float32)
            depth = DepthResult(a.get('left'), None, None, z, np.isfinite(z), a['K'], a['R'], f['baseline_m'],
                                f['backend']+'+stream-f16', {})
            mapping = {'integrated': f['integrated'], 'epoch': f.get('epoch')}
            if 'T_world_optical' in a:
                mapping['T_world_optical'] = a['T_world_optical']
            sink.on_depth(SimpleNamespace(sequence=f['sequence'], timestamp_s=f['t']), depth, f['stamp'], mapping)
        elif kind == 'map':
            sink.on_map(a['occupied'], f['resolution'], f['epoch'], f['stamp'])
        elif kind == 'status':
            sink.on_status(f['status'])
    return counts
