#!/usr/bin/env python3
"""Extract a bounded raw/wheel/GT window from the official OpenLORIS Office bag.

Uses indexed HTTP ranges; never downloads the whole multi-GB archive. No ROS,
camera, SDK, NumPy or external image service is needed for extraction. Derived
data remain private (OpenLORIS CC BY-ND4.0); this script publishes code only.
"""
import argparse
import bz2
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import time
import urllib.request


class Binary:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, size):
        if size < 0 or self.pos + size > len(self.data):
            raise ValueError('Truncated ROS record')
        value = self.data[self.pos:self.pos + size]
        self.pos += size
        return value

    def unpack(self, fmt):
        return struct.unpack('<' + fmt, self.take(struct.calcsize('<' + fmt)))

    def string(self):
        size, = self.unpack('I')
        if size > 65536:
            raise ValueError('Oversized ROS string')
        return self.take(size).decode('utf-8')

    def header(self):
        sequence, seconds, nanos = self.unpack('III')
        if nanos >= 10**9:
            raise ValueError('Invalid ROS timestamp')
        return {'seq': sequence, 'stamp_ns': seconds * 10**9 + nanos,
                'frame': self.string()}

    def done(self):
        if self.pos != len(self.data):
            raise ValueError('Unexpected trailing ROS message bytes')


def fields(data):
    reader = Binary(data)
    result = {}
    while reader.pos < len(data):
        size, = reader.unpack('I')
        key, value = reader.take(size).split(b'=', 1)
        key = key.decode('ascii')
        if key in result:
            raise ValueError('Duplicate bag header field')
        result[key] = value
    return result


def records(data):
    reader = Binary(data)
    while reader.pos < len(data):
        size, = reader.unpack('I')
        if size > 65536:
            raise ValueError('Oversized bag header')
        header = fields(reader.take(size))
        size, = reader.unpack('I')
        if size > 8 * 1024 * 1024:
            raise ValueError('Oversized bag record')
        yield header, reader.take(size)


def unpack_chunk(data):
    header, compressed = next(records(data))
    if header['op'] != b'\x05':
        raise ValueError('Expected bag chunk')
    size, = struct.unpack('<I', header['size'])
    if not 0 < size <= 8 * 1024 * 1024:
        raise ValueError('Uncompressed chunk budget exceeded')
    if header['compression'] == b'bz2':
        decoder = bz2.BZ2Decompressor()
        raw = decoder.decompress(compressed, max_length=size + 1)
        if not decoder.eof or decoder.unused_data:
            raise ValueError('Invalid bz2 chunk')
    elif header['compression'] == b'none':
        raw = compressed
    else:
        raise ValueError('Unsupported chunk compression')
    if len(raw) != size:
        raise ValueError('Chunk size mismatch')
    return raw


def decode(topic, data):
    """Decode only required, explicitly identified ROS1 wire message types."""
    reader = Binary(data)
    if topic in ('/gt', '/tf_static'):
        count, = reader.unpack('I')
        if count > 128:
            raise ValueError('Too many transforms')
        value = []
        for _ in range(count):
            header = reader.header()
            child = reader.string()
            transform = reader.unpack('7d')
            value.append({'header': header, 'child': child,
                          'translation': transform[:3], 'quaternion_xyzw': transform[3:]})
    elif topic.endswith('/imu_info'):
        value = {'frame': reader.string(), 'data': reader.unpack('12d'),
                 'noise_variances': reader.unpack('3d'), 'bias_variances': reader.unpack('3d')}
    elif topic.endswith('/camera_info'):
        value = {'header': reader.header()}
        height, width = reader.unpack('II')
        value.update(height=height, width=width, model=reader.string())
        count, = reader.unpack('I')
        if count > 8:
            raise ValueError('Too many distortion coefficients')
        value.update(D=reader.unpack(f'{count}d'), K=reader.unpack('9d'),
                     R=reader.unpack('9d'), P=reader.unpack('12d'),
                     binning=reader.unpack('II'), roi=reader.unpack('IIIIB'))
    elif topic.endswith('/image_raw'):
        value = {'header': reader.header()}
        height, width = reader.unpack('II')
        encoding = reader.string()
        bigendian, step, size = reader.unpack('BII')
        if (height, width, step) != (800, 848, 848) or encoding not in ('mono8', '8UC1') or size != height * step:
            raise ValueError('Expected tightly packed native848x800 Y8 T265 image')
        value.update(height=height, width=width, encoding=encoding, bigendian=bigendian,
                     pixels=reader.take(size))
    elif topic.endswith('/sample'):
        value = {'header': reader.header(), 'orientation': reader.unpack('4d'),
                 'orientation_covariance': reader.unpack('9d'), 'angular_velocity': reader.unpack('3d'),
                 'angular_covariance': reader.unpack('9d'), 'linear_acceleration': reader.unpack('3d'),
                 'linear_covariance': reader.unpack('9d')}
    elif topic == '/odom':
        value = {'header': reader.header(), 'child': reader.string(), 'pose': reader.unpack('7d'),
                 'pose_covariance': reader.unpack('36d'), 'linear_velocity': reader.unpack('3d'),
                 'angular_velocity': reader.unpack('3d'), 'twist_covariance': reader.unpack('36d')}
    else:
        raise ValueError('Topic is not an experiment input: ' + topic)
    reader.done()
    # Reject non-finite values before any later device injection.
    json.dumps(value if not isinstance(value, dict) or 'pixels' not in value
               else {k: v for k, v in value.items() if k != 'pixels'}, allow_nan=False)
    return value


def fetch_range(url, start, size, total):
    request = urllib.request.Request(url, headers={
        'Range': f'bytes={start}-{start + size - 1}',
        'User-Agent': 't265-reborn-bounded-public-pilot'})
    with urllib.request.urlopen(request, timeout=30) as response:
        expected = f'bytes {start}-{start + size - 1}/{total}'
        if response.status != 206 or response.headers.get('Content-Range') != expected:
            raise ValueError('Server did not honor the exact HTTP range')
        data = response.read(size + 1)
    if len(data) != size:
        raise ValueError('HTTP range length mismatch')
    return data


def grouped_ranges(selected, max_bytes=8 * 1024**2):
    """Join exactly adjacent selected chunks, without fetching excluded data."""
    groups = []
    previous_end = -1
    for index, chunk, size in selected:
        start = chunk['pos']
        if size <= 0 or size > max_bytes or start < previous_end:
            raise ValueError('Invalid or overlapping selected chunk range')
        end = start + size
        if groups and start == groups[-1]['end'] and end - groups[-1]['start'] <= max_bytes:
            groups[-1]['end'] = end
            groups[-1]['chunks'].append((index, chunk, size))
        else:
            groups.append({'start': start, 'end': end, 'chunks': [(index, chunk, size)]})
        previous_end = end
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--research', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=float, default=6)
    parser.add_argument('--offset-seconds', type=float, default=0)
    parser.add_argument('--max-disk-mib', type=int, default=1024)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--max-download-mib', type=int, default=192)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    args.output.resolve().relative_to(root / 'private')
    if not 1 <= args.seconds <= 60 or not 0 <= args.offset_seconds <= 60 or not 1 <= args.max_download_mib <= 2048 or not 1024 <= args.max_disk_mib <= 8192:
        parser.error('Explicit segment limits:1..60s,0..60s offset,download<=2GiB,disk1..8GiB')
    meta = json.loads((args.research / 'office-first-bag.json').read_text())
    if not re.fullmatch(r'https://huggingface.co/datasets/shixuesong/openloris-scene/resolve/[0-9a-f]{40}/rosbag/office1-1_7-rosbag.tar', meta['url']):
        raise ValueError('Expected pinned official Office source')
    info = json.loads((args.research / 'hf-tree.json').read_text())
    total = next(x['size'] for x in info if x['path'] == 'rosbag/office1-1_7-rosbag.tar')
    connections = json.loads((args.research / 'office-connections.json').read_text())
    topics = {x['id']: x['topic'] for x in connections}
    required = {'/gt', '/tf_static', '/odom'} | {
        '/t265/' + name for name in ('fisheye1/image_raw', 'fisheye2/image_raw',
        'gyro/sample', 'accel/sample', 'fisheye1/camera_info', 'fisheye2/camera_info',
        'gyro/imu_info', 'accel/imu_info')}
    keep = {key for key, value in topics.items() if value in required}
    if {topics[key] for key in keep} != required:
        raise ValueError('Required topics missing')
    chunks = json.loads((args.research / 'office-chunks.json').read_text())
    start = chunks[0].get('start_ns', round(chunks[0]['start'] * 10**9))
    start += round(args.offset_seconds * 10**9)
    end = start + round(args.seconds * 10**9)
    selected = [(i, c, (chunks[i + 1]['pos'] if i + 1 < len(chunks) else meta['index_pos']) - c['pos'])
                for i, c in enumerate(chunks) if c.get('start_ns', round(c['start'] * 10**9)) <= end
                and c.get('end_ns', round(c['end'] * 10**9)) >= start and keep & {int(k) for k in c['counts']}]
    # Calibration can be latched before a later selected motion window.
    calibration_ids = {key for key, topic in topics.items() if topic == '/tf_static' or
                       topic.startswith('/t265/') and topic.endswith(('/camera_info', '/imu_info'))}
    extra = {next(i for i, c in enumerate(chunks) if str(key) in c['counts']) for key in calibration_ids}
    selected_ids = {i for i, _, _ in selected}
    for i in extra - selected_ids:
        selected.append((i, chunks[i], (chunks[i+1]['pos'] if i+1 < len(chunks) else meta['index_pos']) - chunks[i]['pos']))
    selected.sort(key=lambda row: row[0])
    groups = grouped_ranges(selected)
    amount = sum(group['end'] - group['start'] for group in groups)
    if amount > args.max_download_mib * 1024**2 or any(size > 8 * 1024**2 for _, _, size in selected):
        raise ValueError('Range download budget exceeded')
    plan = {'status': 'PREPARED', 'source_revision': meta['revision'], 'sequence': meta['tar_first_bag_name'],
            'selected_seconds': args.seconds, 'offset_seconds': args.offset_seconds,
            'selected_chunks': len(selected), 'http_ranges': len(groups), 'download_bytes': amount,
            'download_limit_bytes': args.max_download_mib * 1024**2, 'disk_limit_bytes': args.max_disk_mib * 1024**2,
            'raw_pose_forwarded': False, 'license': 'CC BY-ND4.0; no derived-data redistribution'}
    if not args.run:
        print(json.dumps(plan))
        return
    if shutil.disk_usage(root).free < plan['disk_limit_bytes'] + 1024**3:
        raise ValueError('Configured segment scratch plus1GiB free reserve required')
    output = args.output.resolve()
    if args.resume:
        if json.loads((output / 'plan.json').read_text()) != plan or (output / 'result.json').exists():
            raise ValueError('Resume requires the unchanged unfinished segment plan')
    else:
        output.mkdir(parents=True, exist_ok=False, mode=0o700)
        (output / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
    cache, images = output / 'chunks', output / 'images'
    cache.mkdir(mode=0o700, exist_ok=args.resume)
    images.mkdir(mode=0o700, exist_ok=args.resume)
    download_manifest = json.loads((output / 'ranges.json').read_text()) if args.resume else []
    known = {row['file']: row for row in download_manifest}
    for row in download_manifest:
        data = (cache / row['file']).read_bytes()
        if len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
            raise ValueError('Resume cache hash/length mismatch')
    pending = []
    for group in groups:
        present = []
        for i, chunk, size in group['chunks']:
            row = known.get(f'{i:04d}.bin')
            if row and (row['offset'] != meta['bag_offset'] + chunk['pos'] or row['bytes'] != size):
                raise ValueError('Resume range differs from the frozen index')
            present.append(row is not None)
        if not all(present):pending.append(group)
    begin = time.monotonic()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(fetch_range, meta['url'], meta['bag_offset'] + g['start'], g['end'] - g['start'], total): g for g in pending}
        for future in as_completed(futures):
            group = futures[future]
            try:
                data = future.result()
            except BaseException:
                for pending_future in futures:pending_future.cancel()
                raise
            for i, chunk, size in group['chunks']:
                name = f'{i:04d}.bin'
                if name in known:continue
                block = data[chunk['pos'] - group['start']:chunk['pos'] - group['start'] + size]
                if len(block) != size:raise ValueError('Grouped chunk slice differs')
                (cache / name).write_bytes(block)
                row = {'file': name, 'offset': meta['bag_offset'] + chunk['pos'], 'bytes': size,
                       'sha256': hashlib.sha256(block).hexdigest()}
                download_manifest.append(row);known[name] = row
            # Checkpoint validated ranges before decoding, so a transport failure
            # cannot turn previously fetched bytes into a second full download.
            checkpoint = output / 'ranges.pending.json'
            checkpoint.write_text(json.dumps(sorted(download_manifest, key=lambda x: x['offset']), indent=2) + '\n')
            checkpoint.replace(output / 'ranges.json')
            if len(download_manifest) % 50 < len(group['chunks']):
                print(f'RANGES={len(download_manifest)}/{len(selected)} elapsed_s={time.monotonic()-begin:.1f}', flush=True)
    events, wheel, truth, calibration, counts = [], [], [], {}, Counter()
    image_counter = Counter()
    image_bytes = 0
    for i, chunk, size in selected:
        for header, data in records(unpack_chunk((cache / f'{i:04d}.bin').read_bytes())):
            if header['op'] != b'\x02':
                continue
            connection, = struct.unpack('<I', header['conn'])
            if connection not in keep:
                continue
            topic = topics[connection]
            value = decode(topic, data)
            if topic == '/tf_static' or topic.endswith(('/camera_info', '/imu_info')):
                calibration[topic] = value
                continue
            if topic == '/gt':
                for transform in value:
                    stamp = transform['header']['stamp_ns']
                    if start <= stamp <= end:
                        truth.append(transform)
                continue
            stamp = value['header']['stamp_ns']
            if not start <= stamp <= end:
                continue
            if topic == '/odom':
                wheel.append(value)
                continue
            event = {'topic': topic, 'timestamp_ns': stamp}
            if 'pixels' in value:
                pixels = value.pop('pixels')
                image_bytes += len(pixels)
                if amount + image_bytes + 20 * 1024**2 > plan['disk_limit_bytes']:
                    raise ValueError('Private scratch disk budget exceeded')
                image_counter[topic] += 1
                eye = 1 if 'fisheye1' in topic else 2
                path = f'images/f{eye}-{image_counter[topic]:06d}.y8'
                (output / path).write_bytes(pixels)
                event.update(path=path, sha256=hashlib.sha256(pixels).hexdigest(),
                             exposure=value['header']['seq'], bytes=len(pixels))
            else:
                event['xyz'] = value['angular_velocity'] if '/gyro/' in topic else value['linear_acceleration']
                event['source_sequence'] = value['header']['seq']
            events.append(event)
            counts[topic] += 1
    events.sort(key=lambda e: (e['timestamp_ns'], e['topic']))
    counters = Counter()
    for event in events:
        counters[event['topic']] += 1
        event['frame_number'] = counters[event['topic']]
    wheel.sort(key=lambda row: row['header']['stamp_ns'])
    truth.sort(key=lambda row: row['header']['stamp_ns'])
    if any(row['child'] != 'base_link' or max(abs(x) for x in row['linear_velocity'][1:]) > 1e-6 for row in wheel):
        raise ValueError('Wheel velocity is not the fixed-release base_link forward velocity')
    if not wheel or not truth or len(calibration) != 5 or len(counts) != 4:
        raise ValueError('Incomplete raw/calibration/wheel/GT window')
    for name, value in (('events', events), ('wheel', wheel), ('groundtruth', truth), ('calibration', calibration)):
        (output / (name + '.json')).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    raw_origin = min(e['timestamp_ns'] for e in events)
    result = {**plan, 'status': 'EXTRACTED_PUBLIC_DATA', 'elapsed_s': time.monotonic() - begin,
              'raw_counts': dict(counts), 'wheel_samples': len(wheel), 'groundtruth_samples': len(truth),
              'raw_origin_ns': raw_origin, 'wheel_frame': 'base_link', 'groundtruth_frame': 'gt_map -> base_link',
              'wheel_max_forward_m_s': max(abs(row['linear_velocity'][0]) for row in wheel),
              'firmware_fusion_status': 'NOT_TESTED', 'partial_source_integrity': 'Each received range locally hashed; whole9.3GB LFS hash not verified',
              'artifacts': {name: hashlib.sha256((output / (name + '.json')).read_bytes()).hexdigest()
                            for name in ('events', 'wheel', 'groundtruth', 'calibration')}}
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
