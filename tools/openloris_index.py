#!/usr/bin/env python3
"""Read a pinned Office archive index with at most2MiB of public HTTP data.

This builds the research metadata consumed by openloris_pilot.py without ROS
or a multi-GB archive download. --cached-research audits already fetched bytes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import urllib.request

from openloris_pilot import fields, records, fetch_range


REVISION = 'cbc03108723d08322b23d0338680bffa9404cce9'
ARCHIVE = 'rosbag/office1-1_7-rosbag.tar'
DATASET = 'shixuesong/openloris-scene'
URL = f'https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}/{ARCHIVE}'
LIMIT = 2 * 1024**2


def parse_prefix(prefix, total, *, member_offset=0, member_name='office1-1.bag'):
    header = prefix[:512]
    if len(header) != 512 or header[:100].rstrip(b'\0') != member_name.encode('ascii') or header[156:157] not in (b'0', b'\0'):
        raise ValueError('Expected the selected regular Office bag tar member')
    size = int(header[124:136].rstrip(b'\0 ').decode(), 8)
    checksum = int(header[148:156].rstrip(b'\0 ').decode(), 8)
    if sum(header[:148]) + 8 * ord(' ') + sum(header[156:]) != checksum:
        raise ValueError('Tar header checksum mismatch')
    if member_offset < 0 or member_offset % 512 or member_offset + 512 + size > total or prefix[512:525] != b'#ROSBAG V2.0\n':
        raise ValueError('Invalid bag bounds or ROS1 version')
    bag_header, _ = next(records(prefix[525:]))
    if bag_header['op'] != b'\x03':
        raise ValueError('Expected ROS bag file header')
    index_pos, = struct.unpack('<Q', bag_header['index_pos'])
    connections, = struct.unpack('<I', bag_header['conn_count'])
    chunks, = struct.unpack('<I', bag_header['chunk_count'])
    if not 4096 < index_pos < size or size - index_pos > 1024**2 or not 0 < connections <= 128 or not 0 < chunks <= 10000:
        raise ValueError('Bag index exceeds the bounded pilot limits')
    return {'url': URL, 'revision': REVISION, 'tar_first_bag_name': member_name,
            'bag_offset': member_offset + 512, 'bag_size': size, 'index_pos': index_pos,
            'conn_count': connections, 'chunk_count': chunks}


def stamp(data):
    seconds, nanos = struct.unpack('<II', data)
    if nanos >= 10**9:
        raise ValueError('Invalid chunk timestamp')
    return seconds * 10**9 + nanos


def parse_index(data, meta):
    connections, chunks = [], []
    for header, payload in records(data):
        if header['op'] == b'\x07':
            identity, = struct.unpack('<I', header['conn'])
            definition = fields(payload)
            connections.append({'id': identity, 'topic': header['topic'].decode(),
                                'type': definition['type'].decode(), 'md5sum': definition['md5sum'].decode()})
        elif header['op'] == b'\x06':
            version, = struct.unpack('<I', header['ver'])
            position, = struct.unpack('<Q', header['chunk_pos'])
            count, = struct.unpack('<I', header['count'])
            begin, end = stamp(header['start_time']), stamp(header['end_time'])
            if version != 1 or not 4096 < position < meta['index_pos'] or begin > end or len(payload) != 8 * count:
                raise ValueError('Invalid chunk index bounds/version/count')
            pairs = list(struct.iter_unpack('<II', payload))
            counts = {str(connection): amount for connection, amount in pairs}
            if len(counts) != count or any(amount == 0 for _, amount in pairs):
                raise ValueError('Duplicate or empty chunk connection count')
            chunks.append({'pos': position, 'start': begin * 1e-9, 'end': end * 1e-9,
                           'start_ns': begin, 'end_ns': end, 'counts': counts})
        else:
            raise ValueError('Unexpected record in the final ROS bag index')
    if len(connections) != meta['conn_count'] or len(chunks) != meta['chunk_count']:
        raise ValueError('Incomplete bag index')
    identities = {row['id'] for row in connections}
    if len(identities) != len(connections) or any(
            int(connection) not in identities for chunk in chunks for connection in chunk['counts']):
        raise ValueError('Duplicate or unknown bag connection')
    if any(a['pos'] >= b['pos'] for a, b in zip(chunks, chunks[1:])):
        raise ValueError('Chunk positions must be strictly ordered')
    return connections, chunks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--cached-research', type=Path)
    p.add_argument('--run', action='store_true')
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    args.output.resolve().relative_to(root / 'private')
    if args.cached_research:
        args.cached_research.resolve().relative_to(root / 'private')
    if not args.run:
        print(json.dumps({'status': 'PREPARED', 'source': URL, 'maximum_download_bytes': LIMIT,
                          'mode': 'cached byte audit' if args.cached_research else 'bounded HTTP index'}))
        return
    if args.output.exists():
        raise ValueError('Preserve prior evidence; choose a new private index directory')
    if args.cached_research:
        tree = json.loads((args.cached_research / 'hf-tree.json').read_text())
        prefix = (args.cached_research / 'office-tar-prefix.bin').read_bytes()
    else:
        endpoint = f'https://huggingface.co/api/datasets/{DATASET}/tree/{REVISION}/rosbag'
        request = urllib.request.Request(endpoint, headers={'User-Agent': 't265-reborn-bounded-public-index'})
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError('Public metadata budget exceeded')
        tree = json.loads(raw)
        item = next(row for row in tree if row['path'] == ARCHIVE)
        prefix = fetch_range(URL, 0, 65536, item['size'])
    item = next(row for row in tree if row['path'] == ARCHIVE)
    meta = parse_prefix(prefix, item['size'])
    index_size = meta['bag_size'] - meta['index_pos']
    if index_size + len(prefix) + 256 * 1024 > LIMIT:
        raise ValueError('Public index download budget exceeded')
    index = ((args.cached_research / 'office-bag-index.bin').read_bytes() if args.cached_research
             else fetch_range(URL, meta['bag_offset'] + meta['index_pos'], index_size, item['size']))
    if len(index) != index_size:
        raise ValueError('Final index byte count differs')
    connections, chunks = parse_index(index, meta)
    args.output.mkdir(parents=True, mode=0o700)
    for name, value in [('hf-tree', tree), ('office-first-bag', meta),
                        ('office-connections', connections), ('office-chunks', chunks)]:
        (args.output / (name + '.json')).write_text(json.dumps(value, indent=2) + '\n')
    (args.output / 'office-tar-prefix.bin').write_bytes(prefix)
    (args.output / 'office-bag-index.bin').write_bytes(index)
    result = {'status': 'PASS_PUBLIC_INDEX', 'source_revision': REVISION,
              'connections': len(connections), 'chunks': len(chunks),
              'sequence_span_s': (chunks[-1]['end_ns'] - chunks[0]['start_ns']) * 1e-9,
              'source_archive_bytes': item['size'], 'index_bytes': len(index),
              'network': 'not used; cached bytes audited' if args.cached_research else 'exact HTTP206 ranges',
              'maximum_download_bytes': LIMIT, 'full_upstream_lfs_hash_verified': False,
              'prefix_sha256': hashlib.sha256(prefix).hexdigest(), 'index_sha256': hashlib.sha256(index).hexdigest()}
    (args.output / 'index-result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':main()
