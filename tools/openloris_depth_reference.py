#!/usr/bin/env python3
"""Bounded native D435 depth references for already extracted long Office inputs.

No SDK or camera. Reuse exact indexed ranges; keep all derived depth privately.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import shutil
from pathlib import Path
import struct
import time
from openloris_pilot import Binary, decode, fetch_range, records, unpack_chunk

ROOT=Path(__file__).resolve().parents[1]
PIN='cbc03108723d08322b23d0338680bffa9404cce9'
DEPTH_TOPIC='/d400/depth/image_raw'
DEPTH_INFO='/d400/depth/camera_info'
PUBLISHER_BLOB='023b3ca0f893974fa40fe9ddcd0d78a877c7c56c'


def sha(data):return hashlib.sha256(data).hexdigest()


def decode_depth(data, width, height, frame, *, source_header_alias=False):
    reader=Binary(data)
    header=reader.header()
    h,w=reader.unpack('II')
    encoding=reader.string()
    bigendian,step,size=reader.unpack('BII')
    matched=(header['frame']==frame or source_header_alias and frame=='d400_depth' and header['frame']=='d400_color')
    if ((w,h)!=(width,height) or not matched
            or encoding not in ('mono16','16UC1') or bigendian not in (0,1)
            or not width*2<=step<=width*2+1024 or size!=height*step
            or not 0<size<=8*1024**2):
        raise ValueError('Unexpected native D435 depth contract')
    pixels=reader.take(size)
    reader.done()
    return dict(header=header,width=w,height=h,encoding=encoding,bigendian=bigendian,
                step=step,pixels=pixels,geometry_frame=frame,source_header_alias_applied=header['frame']!=frame)


def load_inputs(source, research):
    meta=json.loads((research/'office-first-bag.json').read_text())
    if meta['revision']!=PIN:raise ValueError('Pinned Office revision required')
    manifest=json.loads((source/'result.json').read_text())
    for name in ('events','calibration','groundtruth'):
        if sha((source/(name+'.json')).read_bytes())!=manifest['artifacts'][name]:
            raise ValueError('Original input changed: '+name)
    connections=json.loads((research/'office-connections.json').read_text())
    chunks=json.loads((research/'office-chunks.json').read_text())
    topics={row['id']:row['topic'] for row in connections}
    depth_id=next(row['id'] for row in connections if row['topic']==DEPTH_TOPIC and row['type']=='sensor_msgs/Image')
    info_id=next(row['id'] for row in connections if row['topic']==DEPTH_INFO and row['type']=='sensor_msgs/CameraInfo')
    cache={int(Path(row['file']).stem):row for row in json.loads((source/'ranges.json').read_text())}
    latched=next(i for i,c in enumerate(chunks) if str(info_id) in c['counts'])
    row=cache.get(latched)
    if row is None:raise ValueError('Existing calibration chunk missing')
    block=(source/'chunks'/row['file']).read_bytes()
    if sha(block)!=row['sha256']:raise ValueError('Cached calibration chunk changed')
    calibration={}
    for header,data in records(unpack_chunk(block)):
        if header['op']==b'\x02':
            cid=struct.unpack('<I',header['conn'])[0]
            if topics[cid] in (DEPTH_INFO,'/tf_static'):
                calibration[topics[cid]]=decode(topics[cid],data)
    if set(calibration)!={DEPTH_INFO,'/tf_static'}:raise ValueError('Depth/rig calibration incomplete')
    events=json.loads((source/'events.json').read_text())
    return meta,manifest,chunks,depth_id,cache,calibration,events


def plan_reference(source,research,frames,maximum,reuse_cache=None,publisher_proof=None):
    if not 2<=frames<=64:raise ValueError('Reference samples must be2..64')
    meta,manifest,chunks,depth_id,cache,calibration,events=load_inputs(source,research)
    left=[e for e in events if e['topic']=='/t265/fisheye1/image_raw']
    right=[e for e in events if e['topic']=='/t265/fisheye2/image_raw']
    if any(a['timestamp_ns']>=b['timestamp_ns'] for rows in (left,right) for a,b in zip(rows,rows[1:])):
        raise ValueError('Non-increasing source eye timestamps')
    begin=left[0]['timestamp_ns']+750000000
    end=left[-1]['timestamp_ns']-200000000
    if end-begin<30*10**9:raise ValueError('A long existing run is required')
    pool=[i for i,c in enumerate(chunks) if str(depth_id) in c['counts']]
    rows=[];selected=set()
    for sample in range(frames):
        target=begin+(end-begin)*sample//(frames-1)
        l=min(left,key=lambda e:abs(e['timestamp_ns']-target))
        r=min(right,key=lambda e:abs(e['timestamp_ns']-l['timestamp_ns']))
        if abs(l['timestamp_ns']-r['timestamp_ns'])>2000000:raise ValueError('Unpaired source stereo')
        # Bag chunk order is not sensor-time order. Rank integer intervals.
        nearest=sorted(pool,key=lambda i:max(chunks[i]['start_ns']-l['timestamp_ns'],
                         l['timestamp_ns']-chunks[i]['end_ns'],0))[:3]
        selected.update(nearest)
        rows.append(dict(sample=sample,left=l,right=r,candidate_chunks=nearest))
    downloads=[]
    for i in sorted(selected):
        size=(chunks[i+1]['pos'] if i+1<len(chunks) else meta['index_pos'])-chunks[i]['pos']
        offset=meta['bag_offset']+chunks[i]['pos']
        if not 0<size<=8*1024**2:raise ValueError('Depth chunk size outside budget')
        existing=cache.get(i)
        if existing and (existing['bytes']!=size or existing['offset']!=offset):
            raise ValueError('Cached range differs from index')
        downloads.append(dict(index=i,offset=offset,bytes=size,cached=existing))
    proof=None
    if publisher_proof:
        code=publisher_proof.read_bytes()
        if hashlib.sha1(f'blob {len(code)}\0'.encode()+code).hexdigest()!=PUBLISHER_BLOB:
            raise ValueError('Exact pinned publisher header-alias proof required')
        proof=dict(git_blob_sha1=PUBLISHER_BLOB,sha256=sha(code),
                   actual_dataset_publisher_commit_verified=False)
    if reuse_cache:
        old=json.loads((reuse_cache/'plan.json').read_text())
        if any(old[key]!=value for key,value in (
                ('source',str(source.resolve())),('research',str(research.resolve())),
                ('revision',PIN),('source_artifacts',manifest['artifacts']),('samples',rows))):
            raise ValueError('Reusable failed cache belongs to another frozen input')
        known={int(Path(row['file']).stem):row for row in json.loads((reuse_cache/'ranges.json').read_text())}
        for row in downloads:
            if row['cached'] is not None or row['index'] not in known:continue
            prior=known[row['index']]
            if prior['bytes']!=row['bytes'] or prior['offset']!=row['offset']:
                raise ValueError('Failed cache range differs from selected index')
            if sha((reuse_cache/'chunks'/prior['file']).read_bytes())!=prior['sha256']:
                raise ValueError('Failed cache hash changed')
            row['cached']=prior
            row['cache_directory']=str((reuse_cache/'chunks').resolve())
    amount=sum(row['bytes'] for row in downloads if row['cached'] is None)
    if amount>maximum:raise ValueError('Supplementary download budget exceeded')
    return dict(schema=1,source=str(source.resolve()),research=str(research.resolve()),
                sequence=meta['tar_first_bag_name'],revision=PIN,
                source_artifacts=manifest['artifacts'],source_origin_ns=manifest['raw_origin_ns'],
                target_count=frames,selected_span_s=(end-begin)*1e-9,
                download_bytes=amount,download_limit_bytes=maximum,
                association_limit_ns=20000000,depth_scale_m=.001,reference_kind='D435 sensor reference, not absolute ground truth',
                calibration=calibration,meta=meta,ranges=downloads,samples=rows,publisher_header_alias_proof=proof)


def execute(plan,output):
    if not output.resolve().is_relative_to(ROOT/'private'):raise ValueError('Derived data must stay private')
    parent=output.parent
    while not parent.exists():parent=parent.parent
    if shutil.disk_usage(parent).free<512*1024**2:raise ValueError('512MiB free reference scratch required')
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    (output/'chunks').mkdir(mode=0o700)
    (output/'depth').mkdir(mode=0o700)
    (output/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    meta=plan['meta']
    total=json.loads((Path(plan['research'])/'hf-tree.json').read_text())
    total=next(row['size'] for row in total if row['path']=='rosbag/office1-1_7-rosbag.tar')
    new=[row for row in plan['ranges'] if row['cached'] is None]
    checkpoint=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        pending={pool.submit(fetch_range,meta['url'],row['offset'],row['bytes'],total):row for row in new}
        for future in as_completed(pending):
            row=pending[future];block=future.result()
            name=f"{row['index']:04d}.bin";(output/'chunks'/name).write_bytes(block)
            checkpoint.append(dict(file=name,offset=row['offset'],bytes=len(block),sha256=sha(block)))
            (output/'ranges.json').write_text(json.dumps(checkpoint,indent=2)+'\n')
    info=plan['calibration'][DEPTH_INFO]
    connections=json.loads((Path(plan['research'])/'office-connections.json').read_text())
    depth_id=next(row['id'] for row in connections if row['topic']==DEPTH_TOPIC)
    observed={}
    written_depth_bytes=0
    by_index={}
    for row in plan['ranges']:
        if row['cached'] is not None:
            saved=row['cached'];file=Path(row.get('cache_directory',str(Path(plan['source'])/'chunks')))/saved['file']
            block=file.read_bytes()
            if sha(block)!=saved['sha256']:raise ValueError('Existing reference range changed')
        else:
            saved=next(x for x in checkpoint if x['file']==f"{row['index']:04d}.bin")
            block=(output/'chunks'/saved['file']).read_bytes()
            if sha(block)!=saved['sha256']:raise ValueError('New reference range changed')
        messages=[]
        for header,data in records(unpack_chunk(block)):
            if header['op']!=b'\x02' or struct.unpack('<I',header['conn'])[0]!=depth_id:continue
            value=decode_depth(data,info['width'],info['height'],info['header']['frame'],
                               source_header_alias=plan['publisher_header_alias_proof'] is not None)
            stamp=value['header']['stamp_ns']
            if stamp in observed and observed[stamp]['sha256']!=sha(value['pixels']):
                raise ValueError('Different raw depth states at identical time')
            if stamp not in observed:
                pixels=value.pop('pixels')
                written_depth_bytes+=len(pixels)
                if written_depth_bytes+plan['download_bytes']>256*1024**2:
                    raise ValueError('Reference output disk budget256MiB exceeded')
                name=f"depth/{stamp}.u16";(output/name).write_bytes(pixels)
                value.update(path=name,sha256=sha((output/name).read_bytes()))
                observed[stamp]=value
            messages.append(observed[stamp])
        by_index[row['index']]=messages
    paired=[];rejected=[]
    for row in plan['samples']:
        candidates=[v for i in row['candidate_chunks'] for v in by_index[i]]
        if not candidates:
            rejected.append(dict(sample=row['sample'],reason='no-depth-message'));continue
        value=min(candidates,key=lambda v:abs(v['header']['stamp_ns']-row['left']['timestamp_ns']))
        dt=value['header']['stamp_ns']-row['left']['timestamp_ns']
        if abs(dt)>plan['association_limit_ns']:
            rejected.append(dict(sample=row['sample'],reason='depth-time-gap',delta_ns=dt));continue
        paired.append(dict(**row,depth=value,depth_minus_left_ns=dt))
    result=dict(status='EXTRACTED_SENSOR_REFERENCE',reference_kind=plan['reference_kind'],
                source_revision=PIN,source_artifacts=plan['source_artifacts'],
                new_download_bytes=plan['download_bytes'],selected_samples=plan['target_count'],
                paired_samples=len(paired),rejected_samples=rejected,samples=paired,
                calibration=plan['calibration'],source=plan['source'],source_origin_ns=plan['source_origin_ns'],
                depth_scale_m=.001,association_limit_ns=plan['association_limit_ns'],
                whole_upstream_archive_hash_verified=False,publisher_header_alias_proof=plan['publisher_header_alias_proof'])
    (output/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True);p.add_argument('--research',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--frames',type=int,default=32)
    p.add_argument('--max-download-mib',type=int,default=16);p.add_argument('--run',action='store_true')
    p.add_argument('--reuse-cache',type=Path)
    p.add_argument('--publisher-header-alias-proof',type=Path,help='Exact pinned source; explicitly interpret the shared-header label bug without changing raw bytes')
    a=p.parse_args()
    if not 1<=a.max_download_mib<=32:raise ValueError('Supplementary budget must be1..32MiB')
    plan=plan_reference(a.input,a.research,a.frames,a.max_download_mib*1024**2,a.reuse_cache,a.publisher_header_alias_proof)
    summary={k:plan[k] for k in ('sequence','selected_span_s','target_count','download_bytes','reference_kind')}
    if a.run:
        begin=time.monotonic();result=execute(plan,a.output)
        summary.update(status=result['status'],paired_samples=result['paired_samples'],elapsed_s=time.monotonic()-begin)
    else:summary['status']='PREPARED_NOT_RUN'
    print(json.dumps(summary))
if __name__=='__main__':main()
