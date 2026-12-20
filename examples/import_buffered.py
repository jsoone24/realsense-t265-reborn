#!/usr/bin/env python3
"""Convert the bounded Windows diagnostic to the public neutral recording API.

The private raw input retains every captured event. Neutral output contains
stereo-aligned poses and IMU batches; it is not a high-rate pose event archive.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import numpy as np
from t265_reborn.geometry import quaternion_matrix
from t265_reborn.model import Calibration, Pose, StereoFrame
from t265_reborn.recording import Recorder, digest_file
from t265_reborn.sources import PoseChannel


def convert(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    for path in (source, output):
        path.relative_to(Path('private').resolve())
    raw = json.loads((source/'raw-capture.json').read_text())
    if raw['schema'] != 1 or len(raw['events']) > 10000:
        raise ValueError('Unsupported or oversized diagnostic')
    measured = json.loads((source/'result.json').read_text())
    if measured['status'] != 'PASS_WINDOWS_REFERENCE':
        raise ValueError('Source diagnostic failed; do not silently import as complete')
    c = raw['calibration']; left, right = c['left'], c['right']
    if (left['width'], left['height'], left['model']) != (right['width'], right['height'], right['model']):
        raise ValueError('Incompatible stereo calibration')
    if left['model'] not in ('distortion.none', 'distortion.kannala_brandt4'):
        raise ValueError('Unsupported distortion')

    def matrix(k):
        return np.array([[k['fx'],0,k['ppx']],[0,k['fy'],k['ppy']],[0,0,1.]])

    def transform(e):
        t=np.eye(4);t[:3,:3]=np.array(e['rotation_column_major']).reshape(3,3,order='F')
        t[:3,3]=e['translation'];return t

    calibration = Calibration(left['width'], left['height'], matrix(left), matrix(right),
        left['coeffs'][:4], right['coeffs'][:4], transform(c['right_from_left']),
        transform(c['pose_from_left']), left['model'].split('.')[-1])
    poses=PoseChannel(2048); eyes={1:{},2:{}}; imu=[]
    for event in sorted(raw['events'], key=lambda e:e['timestamp_ms']):
        stream=event['stream'];ts=event['timestamp_ms']/1000
        if stream == 'stream.pose:0':
            p=event['pose'];t=np.eye(4);t[:3,:3]=quaternion_matrix(p['rotation']);t[:3,3]=p['translation']
            fields={k:p[k] for k in ('velocity','acceleration','angular_velocity','angular_acceleration','mapper_confidence')}
            poses.push(Pose(ts,event['clock'],t,p['tracker_confidence'],sequence=event['sequence'],fields=fields))
        elif stream in ('stream.gyro:0','stream.accel:0'):
            imu.append(dict(stream=stream.rsplit(':',1)[0],timestamp_s=ts,clock=event['clock'],
                            xyz=event['xyz'],sequence=event['sequence']))
        elif stream in ('stream.fisheye:1','stream.fisheye:2'):
            eye=eyes[int(stream[-1])];key=(event['clock'],event['sequence'])
            if key in eye:raise ValueError('Duplicate image sequence')
            eye[key]=event
        else:raise ValueError('Unexpected raw stream')
    if not eyes[1] or eyes[1].keys()!=eyes[2].keys():
        raise ValueError('Unpaired raw stereo input')

    def image(event):
        name=event['file'];path=source/name
        if Path(name).name!=name or path.is_symlink() or digest_file(path)!=raw['image_sha256'][name]:
            raise ValueError('Diagnostic image path/hash mismatch')
        if (event['width'],event['height'])!=(calibration.width,calibration.height):
            raise ValueError('Image/calibration mismatch')
        stride=event['stride'];pixels=path.read_bytes()
        if not calibration.width<=stride<=calibration.width+4096 or len(pixels)!=stride*calibration.height:
            raise ValueError('Invalid image byte layout')
        return np.frombuffer(pixels,dtype=np.uint8).reshape(calibration.height,stride)[:,:calibration.width]

    aligned=0;index=0
    with Recorder(output,calibration) as writer:
        for key in sorted(eyes[1], key=lambda k:eyes[1][k]['timestamp_ms']):
            l,r=eyes[1][key],eyes[2][key];ts=l['timestamp_ms']/1000
            if abs(l['timestamp_ms']-r['timestamp_ms'])>2:raise ValueError('Stereo skew exceeds 2ms')
            batch=[]
            while index<len(imu) and imu[index]['timestamp_s']<=ts:
                batch.append(imu[index]);index+=1
            pose=poses.nearest(ts,l['clock']);aligned+=pose is not None
            writer.append(StereoFrame(image(l),image(r),ts,l['clock'],l['sequence'],calibration.digest,
                pose,imu=tuple(batch),provenance=raw['provenance']))
    summary={'status':'PASS','stereo_pairs':len(eyes[1]),'aligned_poses':aligned,
        'raw_stream_counts':dict(Counter(e['stream'] for e in raw['events'])),
        'source_gap_free':measured['gap_free_observation'],
        'unattached_tail_imu_preserved_in_raw':len(imu)-index,
        'raw_manifest_sha256':digest_file(source/'raw-capture.json'),
        'neutral_manifest_sha256':digest_file(output/'manifest.json')}
    (output/'import-summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();print(json.dumps(convert(a.source,a.output)))
