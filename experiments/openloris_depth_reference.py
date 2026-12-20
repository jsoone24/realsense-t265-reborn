#!/usr/bin/env python3
"""Compare public API stereo Z-depth with an independent D435 measurement.

OptiTrack compensates only evaluation-time body motion; it is never an input
to StereoDepth. This is sensor agreement, not absolute depth/map ground truth.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import cv2
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from t265_reborn.depth import StereoDepth
from t265_reborn.geometry import cloud, quaternion_matrix, rasterize_depth, transform
from t265_reborn.model import Calibration, StereoFrame
from t265_reborn.sources import ResizedSource
from wheel_fusion_metrics import interpolate

PROFILES=((212,200),(424,400))


def digest(data):return hashlib.sha256(data).hexdigest()


def matrix(row):
    t=np.eye(4);t[:3,:3]=quaternion_matrix(row['quaternion_xyzw'])
    t[:3,3]=row['translation'];return t


def load_image(source,event):
    p=(source/event['path']).resolve()
    if not p.is_relative_to((source/'images').resolve()):raise ValueError('Image path leaves verified source')
    data=p.read_bytes()
    if len(data)!=678400 or len(data)!=event['bytes'] or digest(data)!=event['sha256']:
        raise ValueError('Source image size/hash changed')
    return np.frombuffer(data,dtype=np.uint8).reshape(800,848)


def agreement(predicted,reference):
    mask=np.isfinite(predicted)&np.isfinite(reference)
    errors=predicted[mask].astype(float)-reference[mask]
    if not len(errors):return dict(status='NO_COMMON_REFERENCE',pixels=0),errors
    absolute=np.abs(errors)
    return dict(status='MEASURED_SENSOR_AGREEMENT',pixels=len(errors),
        median_abs_m=float(np.median(absolute)),rmse_m=float(np.sqrt(np.mean(errors**2))),
        median_signed_m=float(np.median(errors)),p90_abs_m=float(np.percentile(absolute,90)),
        within_10percent=float(np.mean(absolute<=.1*reference[mask]))),errors


def source_stereo_calibration(cal):
    """Declare the published base frame; no measured or estimated pose input."""
    transforms={(row['header']['frame'],row['child']):matrix(row) for row in cal['/tf_static']}
    left=cal['/t265/fisheye1/camera_info'];right=cal['/t265/fisheye2/camera_info']
    if left['model']!='Kannala Brandt4' or right['model']!=left['model']:
        raise ValueError('Expected source native fisheye calibration')
    base_left=transforms['base_link','t265_fisheye1']
    base_depth=transforms['base_link','d400_color']@transforms['d400_color','d400_depth']
    native_cal=Calibration(848,800,np.array(left['K']).reshape(3,3),np.array(right['K']).reshape(3,3),
        np.array(left['D'][:4]),np.array(right['D'][:4]),np.linalg.inv(transforms['t265_fisheye1','t265_fisheye2']),
        base_left,'kannala_brandt4')
    return native_cal,base_left,base_depth

def evaluate(reference,output):
    if not output.resolve().is_relative_to(ROOT/'private'):raise ValueError('Keep derived results private')
    data=json.loads((reference/'result.json').read_text())
    if data['status']!='EXTRACTED_SENSOR_REFERENCE':raise ValueError('Successful raw reference required')
    source=Path(data['source'])
    result=json.loads((source/'result.json').read_text())
    if result['artifacts']!=data['source_artifacts']:raise ValueError('Reference source snapshot changed')
    for name in ('calibration','groundtruth','events'):
        if digest((source/(name+'.json')).read_bytes())!=result['artifacts'][name]:
            raise ValueError('Source artifact changed: '+name)
    cal=json.loads((source/'calibration.json').read_text())
    transforms={(row['header']['frame'],row['child']):matrix(row) for row in cal['/tf_static']}
    ref_transforms={(row['header']['frame'],row['child']):matrix(row) for row in data['calibration']['/tf_static']}
    if transforms.keys()!=ref_transforms.keys() or any(not np.allclose(t,ref_transforms[k],atol=1e-10) for k,t in transforms.items()):
        raise ValueError('Independent rig snapshots differ')
    native_cal,base_left,base_depth=source_stereo_calibration(cal)
    depth_info=data['calibration']['/d400/depth/camera_info']
    if depth_info['header']['frame']!='d400_depth' or not np.allclose(depth_info['D'],0) or not np.allclose(np.array(depth_info['R']).reshape(3,3),np.eye(3)):
        raise ValueError('Reference requires the verified undistorted native D435 frame')
    kd=np.array(depth_info['K']).reshape(3,3)
    gt=json.loads((source/'groundtruth.json').read_text())
    origin=data['source_origin_ns']
    gt_times=np.array([(row['header']['stamp_ns']-origin)*1e-9 for row in gt])
    gt_matrices=np.array([matrix(row) for row in gt])
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    output_rows=[];aggregate={};excluded=[]
    cv2.setNumThreads(1)
    started=time.monotonic()
    for width,height in PROFILES:
        empty=SimpleNamespace(calibration=native_cal)
        resize=ResizedSource(empty,width,height)
        stereo=StereoDepth(resize.calibration,disparities=32,block_size=5,max_depth=8.,lr_check=True)
        errors_static=[];errors_motion=[];valid_counts=[];support_counts=[];times=[]
        for sample in data['samples']:
            key=sample['sample']
            ltime=(sample['left']['timestamp_ns']-origin)*1e-9
            dtime=(sample['depth']['header']['stamp_ns']-origin)*1e-9
            if abs(sample['depth_minus_left_ns'])>20000000:raise ValueError('Camera gap exceeds frozen20ms')
            poses,valid=interpolate(gt_times,gt_matrices,[ltime,dtime],max_gap=.025)
            if not valid.all():
                excluded.append(dict(profile=[width,height],sample=key,reason='OptiTrack bracket exceeds25ms or is missing'))
                continue
            frame=StereoFrame(load_image(source,sample['left']),load_image(source,sample['right']),ltime,
                'openloris-source',sample['left']['frame_number'],native_cal.digest,
                provenance='public-source-fisheye; no estimated or GT pose input')
            # Special methods resolve on the type; use a small existing-contract source.
            class OneFrame:
                calibration=native_cal
                def __iter__(self):return iter([frame])
            resized=ResizedSource(OneFrame(),width,height)
            begin=time.perf_counter();depth=stereo.compute(next(iter(resized)))
            compute_ms=(time.perf_counter()-begin)*1000
            meta=sample['depth'];p=(reference/meta['path']).resolve()
            if meta['geometry_frame']!=depth_info['header']['frame']:raise ValueError('Unverified reference geometry frame')
            if not p.is_relative_to((reference/'depth').resolve()):raise ValueError('Reference image path escape')
            raw=p.read_bytes()
            if digest(raw)!=meta['sha256']:raise ValueError('Reference pixels changed')
            dtype=np.dtype('>u2' if meta['bigendian'] else '<u2')
            z=np.ndarray((meta['height'],meta['width']),dtype=dtype,buffer=raw,strides=(meta['step'],2)).astype(np.float64)*data['depth_scale_m']
            z[z<=0]=np.nan
            points=cloud(z,kd)
            rect=np.eye(4);rect[:3,:3]=depth.R_rect_left
            static=rect@np.linalg.inv(base_left)@base_depth
            corrected=rect@np.linalg.inv(base_left)@np.linalg.inv(poses[0])@poses[1]@base_depth
            reference_static=rasterize_depth(transform(points,static),depth.K,(height,width),8.)
            reference_motion=rasterize_depth(transform(points,corrected),depth.K,(height,width),8.)
            ms,e_static=agreement(depth.depth,reference_static)
            mm,e_motion=agreement(depth.depth,reference_motion)
            errors_static.append(e_static);errors_motion.append(e_motion)
            valid_counts.append(int(depth.valid.sum()));support_counts.append(int(np.isfinite(reference_motion).sum()));times.append(compute_ms)
            arrays=output/f'{width}x{height}-{key:02d}.npz'
            np.savez_compressed(arrays,predicted=depth.depth,reference_motion=reference_motion.astype(np.float32),
                reference_static=reference_static.astype(np.float32),valid=depth.valid)
            output_rows.append(dict(profile=[width,height],sample=key,relative_s=ltime,
                depth_minus_left_ms=sample['depth_minus_left_ns']/1e6,valid_fraction=float(depth.valid.mean()),
                reference_fraction=float(np.isfinite(reference_motion).mean()),static=ms,motion_corrected=mm,
                processing_with_resize_ms=compute_ms,backend=depth.backend,arrays_sha256=digest(arrays.read_bytes())))
        aggregate[f'{width}x{height}']={}
        for label,errors in (('static',errors_static),('motion_corrected',errors_motion)):
            values=np.concatenate(errors) if errors else np.array([])
            aggregate[f'{width}x{height}'][label]=dict(pixels=len(values),
                median_abs_m=float(np.median(np.abs(values))) if len(values) else None,
                rmse_m=float(np.sqrt(np.mean(values**2))) if len(values) else None,
                p90_abs_m=float(np.percentile(np.abs(values),90)) if len(values) else None,
                median_signed_m=float(np.median(values)) if len(values) else None)
        aggregate[f'{width}x{height}'].update(rectified_K=stereo.K.tolist(),R_rect_left=stereo.R1.tolist(),baseline_m=float(stereo.baseline),fisheye_vertical_fov_degrees=stereo.fisheye_fov_degrees,samples=len(times),
            mean_valid_fraction=float(np.mean(valid_counts)/(width*height)) if times else None,
            mean_reference_fraction=float(np.mean(support_counts)/(width*height)) if times else None,
            processing_with_resize_median_ms=float(np.median(times)) if times else None)
    report=dict(status='EXECUTED_SENSOR_REFERENCE_COMPARISON',scope='WSL CPU stereo with independent D435 reference; no absolute depth/map truth',
        input_sha256=digest((reference/'result.json').read_bytes()),source_artifacts=data['source_artifacts'],
        publisher_header_alias_proof=data['publisher_header_alias_proof'],
        source_calibration_sha256=digest((source/'calibration.json').read_bytes()),
        backend='OpenCV SGBM CPU/native CPU Z; OptiTrack only in evaluation transform',
        numpy=np.__version__,opencv=cv2.__version__,profiles=aggregate,frames=output_rows,excluded=excluded,
        raw_reference_samples=len(data['samples']),elapsed_s=time.monotonic()-started,
        stereo_or_wheel_thresholds_changed=False,firmware_or_device_used=False,
        geometry_revision='explicit90degree-forward-view; automatic-view measurements retained separately',
        accuracy_status='MEASURED_SENSOR_AGREEMENT_ONLY; absolute depth/map accuracy not established',
        sources={name:digest((ROOT/name).read_bytes()) for name in (
            'experiments/openloris_depth_reference.py','src/t265_reborn/depth.py','src/t265_reborn/geometry.py','src/t265_reborn/sources.py')})
    (output/'result.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=evaluate(a.reference,a.output)
    print(json.dumps({k:r[k] for k in ('status','profiles','raw_reference_samples','excluded','elapsed_s')}))
if __name__=='__main__':main()
