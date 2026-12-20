#!/usr/bin/env python3
"""Index all pinned Office bags using tar headers and ROS footer HTTP ranges.

Metadata only: at most8MiB,64members,180s. No complete archive, raw images,
recorded pose or camera use. Derived metadata remain ignored/private.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import time
from openloris_index import ARCHIVE, REVISION, URL, parse_prefix, parse_index
from openloris_pilot import fetch_range


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--research',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--run',action='store_true')
    a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    a.output.resolve().relative_to(root/'private')
    tree=json.loads((a.research/'hf-tree.json').read_text())
    item=next(x for x in tree if x['path']==ARCHIVE)
    total=item['size'];limit=8*1024**2
    if not a.run:
        print(json.dumps({'status':'PREPARED','download_limit_bytes':limit,
                          'deadline_seconds':180,'source_revision':REVISION}));return
    a.output.mkdir(parents=True,exist_ok=False,mode=0o700)
    begin=time.monotonic();used=0;manifest=[];sequences=[]
    def take(offset,size,label):
        nonlocal used
        if not 0<size<=1024**2 or offset<0 or offset+size>total or used+size>limit:
            raise ValueError('Metadata range budget/bounds exceeded')
        if time.monotonic()-begin>180:raise TimeoutError('Metadata deadline reached')
        data=fetch_range(URL,offset,size,total);used+=len(data)
        name=label+'.bin';(a.output/name).write_bytes(data)
        manifest.append({'file':name,'offset':offset,'bytes':len(data),
                         'sha256':hashlib.sha256(data).hexdigest()})
        (a.output/'ranges.json').write_text(json.dumps(manifest,indent=2)+'\n')
        return data
    offset=0
    for index in range(64):
        header=take(offset,512,'header-'+str(index))
        if header==bytes(512):break
        checksum=int(header[148:156].rstrip(b'\0 ').decode(),8)
        if sum(header[:148])+8*ord(' ')+sum(header[156:])!=checksum:
            raise ValueError('Tar member checksum mismatch')
        name=header[:100].rstrip(b'\0').decode('ascii')
        size=int(header[124:136].rstrip(b'\0 ').decode(),8)
        if offset+512+size>total:raise ValueError('Tar member exceeds archive')
        if re.fullmatch(r'office1-[1-7]\.bag',name):
            prefix=header+take(offset+512,65536,'prefix-'+name)
            meta=parse_prefix(prefix,total,member_offset=offset,member_name=name)
            footer=take(meta['bag_offset']+meta['index_pos'],meta['bag_size']-meta['index_pos'],'index-'+name)
            connections,chunks=parse_index(footer,meta)
            directory=a.output/name.removesuffix('.bag');directory.mkdir(mode=0o700)
            for n,v in [('office-first-bag',meta),('office-connections',connections),('office-chunks',chunks),('hf-tree',tree)]:
                (directory/(n+'.json')).write_text(json.dumps(v,indent=2)+'\n')
            span=(max(c['end_ns'] for c in chunks)-min(c['start_ns'] for c in chunks))*1e-9
            topics={c['topic'] for c in connections}
            required={'/gt','/odom','/tf_static'}|{'/t265/'+n for n in ('fisheye1/image_raw','fisheye2/image_raw','gyro/sample','accel/sample','fisheye1/camera_info','fisheye2/camera_info','gyro/imu_info','accel/imu_info')}
            sequences.append({'sequence':name,'span_s':span,'chunks':len(chunks),
                              'required_topics_present':required<=topics,'metadata_directory':str(directory)})
            print(json.dumps(sequences[-1]),flush=True)
        offset+=512+((size+511)//512)*512
    else:raise ValueError('Tar member enumeration exceeded64headers')
    if {x['sequence'] for x in sequences}!={f'office1-{i}.bag' for i in range(1,8)}:
        raise ValueError('Expected seven uniquely indexed Office runs')
    result={'status':'PASS_PUBLIC_OFFICE_INDEX','source_revision':REVISION,
            'source_url':URL,'archive_bytes':total,'download_bytes':used,
            'elapsed_s':time.monotonic()-begin,'sequences':sequences,
            'full_upstream_hash_verified':False,'groundtruth_kind':'Office OptiTrack; other scenes have LiDAR GT'}
    (a.output/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
