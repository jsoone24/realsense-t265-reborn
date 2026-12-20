#!/usr/bin/env python3
"""Predeclared component diagnosis of the unchanged synthetic VO endpoint failure."""
import argparse
from dataclasses import replace
import importlib
import json
from pathlib import Path
import resource
import sys
import time

import cv2
import numpy as np
from t265_reborn.depth import StereoDepth
from t265_reborn.model import StereoFrame
from t265_reborn.recording import digest_file
from t265_reborn.sources import SyntheticSource
from t265_reborn.wheel import rotation_vector

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'experiments'))
import research_integrity_vo as prior

PROTOCOL_PATH=ROOT/'experiments/research_synthetic_diagnosis_protocol.json'
PROTOCOL=json.loads(PROTOCOL_PATH.read_text())
CONFIG=prior.CONFIG


def summaries(x):
    a=np.asarray(x,dtype=float)
    return dict(count=int(a.size),mean=float(a.mean()),median=float(np.median(a)),
        rms=float(np.sqrt(np.mean(a*a))),min=float(a.min()),max=float(a.max()),
        p05=float(np.percentile(a,5)),p95=float(np.percentile(a,95))) if a.size else None


def correspondences(previous,current,K):
    """Mirror the frozen public-input LK portion; equivalence is checked against original."""
    c=CONFIG
    mask=np.uint8(np.isfinite(previous.depth)&previous.valid&
        (previous.depth>=c['min_depth_m'])&(previous.depth<=c['max_depth_m']))*255
    features=cv2.goodFeaturesToTrack(previous.left,c['max_features'],c['feature_quality'],
        c['feature_min_distance_px'],mask=mask,blockSize=c['feature_block_size'])
    if features is None:return None
    options=dict(winSize=tuple(c['lk_window']),maxLevel=c['lk_levels'],
        criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,c['lk_iterations'],c['lk_epsilon']))
    tracked,status,_=cv2.calcOpticalFlowPyrLK(previous.left,current.left,features,None,**options)
    if tracked is None:return None
    back,reverse,_=cv2.calcOpticalFlowPyrLK(current.left,previous.left,tracked,None,**options)
    if back is None:return None
    old,new=features.reshape(-1,2),tracked.reshape(-1,2)
    good=(status.ravel()==1)&(reverse.ravel()==1)&np.isfinite(new).all(1)&(
        np.linalg.norm(back.reshape(-1,2)-old,axis=1)<=c['max_forward_backward_px'])
    good&=(new[:,0]>=0)&(new[:,0]<current.left.shape[1])&(new[:,1]>=0)&(new[:,1]<current.left.shape[0])
    old,new=old[good],new[good]
    pixels=np.rint(old).astype(int);z=previous.depth[pixels[:,1],pixels[:,0]]
    return old,new,z


def object_points(old,z,K):
    return np.column_stack(((old[:,0]-K[0,2])*z/K[0,0],(old[:,1]-K[1,2])*z/K[1,1],z))


def measured_group(frames,calibration,variants,expected_step_m,output,deadline):
    stereo=StereoDepth(calibration,disparities=CONFIG['disparities'],block_size=CONFIG['block_size'],
        max_depth=CONFIG['max_depth_m'],lr_check=CONFIG['lr_check'],fisheye_fov_degrees=CONFIG['fisheye_fov_degrees'])
    states={name:np.eye(4) for name in variants}
    rows={name:[] for name in variants};failed={name:[] for name in variants}
    previous=None;components=[];lk_x=[];lk_y=[];depth_samples=[];equivalence=[]
    ideal_flow=np.array([-calibration.K_left[0,0]*expected_step_m/2,0])
    for index,frame in enumerate(frames):
        if time.monotonic()>deadline:raise TimeoutError('Component deadline')
        if frame.pose is not None or frame.imu:raise ValueError('Image-only component input required')
        current=stereo.compute(frame)
        if previous is not None:
            pairs=correspondences(previous,current,current.K)
            if pairs is None:
                for name in variants:failed[name].append(index)
                components.append(dict(index=index,status='LK_UNAVAILABLE'))
                previous=current;continue
            old,new,z=pairs
            flow=new-old;lx=flow[:,0];ly=flow[:,1]
            lk_x.extend(lx.tolist());lk_y.extend(ly.tolist());depth_samples.extend(z.tolist())
            component=dict(index=index,feature_count=len(old),lk_dx=summaries(lx),lk_dy=summaries(ly),
                observed_feature_z=summaries(z),ideal_flow_px=ideal_flow.tolist(),
                valid_depth_fraction=float(previous.valid.mean()))
            for name in variants:
                oracle_z='oracle_depth' in name
                oracle_flow='oracle_flow' in name
                selected_z=np.full_like(z,2.) if oracle_z else z
                selected_pixels=old+ideal_flow if oracle_flow else new
                T,info=prior.pnp_motion(object_points(old,selected_z,current.K),selected_pixels,current.K)
                if T is None:
                    failed[name].append(index)
                    rows[name].append(dict(index=index,status=info['status'],motion=info))
                    continue
                if name in ('actual_depth_actual_lk','integer_render_actual_depth_lk'):
                    original,original_info=prior.track_motion(previous,current,current.K)
                    if original is None:raise ValueError('Mirrored LK/pnp changed original acceptance')
                    difference=float(np.max(np.abs(T-original)));equivalence.append(difference)
                    if difference>1e-12:raise ValueError('Mirrored component differs from original motion')
                states[name]=states[name]@np.linalg.inv(T)
                rows[name].append(dict(index=index,status='TRACKED',T_current_previous=T.tolist(),
                    T_origin_current=states[name].tolist(),motion=info))
            components.append(component)
        previous=current
    expected=(len(frames)-1)*expected_step_m
    output.write_text(json.dumps(dict(rows=rows,components=components),allow_nan=False)+'\n')
    results=[]
    for name in variants:
        endpoint=states[name][:3,3]
        error=endpoint-np.array([expected,0,0])
        results.append(dict(variant=name,oracle_component=('oracle' in name),
            tracked_steps=sum(r['status']=='TRACKED' for r in rows[name]),failed_steps=failed[name],
            connected=not failed[name],expected_endpoint_x_m=expected,estimated_endpoint_m=endpoint.tolist(),
            endpoint_x_error_m=float(error[0]),endpoint_translation_error_m=float(np.linalg.norm(error)),
            end_rotation_deg=float(np.linalg.norm(rotation_vector(states[name][:3,:3]))*180/np.pi),
            original_3mm_endpoint_gate=('PASS' if abs(error[0])<.003 else 'FAIL') if expected_step_m==.003 else 'NOT_ORIGINAL_FIXTURE',
            partial_composition_invalid_if_fail=bool(failed[name])))
    return dict(variants=results,observed_lk_dx=summaries(lk_x),observed_lk_dy=summaries(lk_y),
        observed_feature_depth_m=summaries(depth_samples),ideal_flow_per_step_px=ideal_flow.tolist(),
        stereo_K=stereo.K.tolist(),baseline_m=stereo.baseline,backend=stereo.backend,
        original_function_equivalence_max_abs=max(equivalence) if equivalence else None,
        component_rows_sha256=digest_file(output))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    args.output=args.output.resolve();args.output.relative_to(ROOT/'private/research-synthetic-diagnosis')
    args.output.mkdir(parents=True,mode=0o700,exist_ok=False)
    cv2.setNumThreads(1)
    start=time.monotonic();deadline=start+110
    report=dict(status='IN_PROGRESS',protocol=PROTOCOL,protocol_sha256=digest_file(PROTOCOL_PATH),
        diagnosis_source_sha256=digest_file(Path(__file__)),groups=[])
    def save():
        report.update(runtime_s=time.monotonic()-start,max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        (args.output/'result.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    save()
    try:
        for rel,sha in PROTOCOL['original_snapshot'].items():
            if digest_file(ROOT/rel)!=sha:raise ValueError('Original immutable snapshot changed: '+rel)
        original=SyntheticSource(frames=20,seed=7)
        native_frames=[replace(f,pose=None,imu=()) for f in original]
        group=measured_group(native_frames,original.calibration,[v['id'] for v in PROTOCOL['variants'][:4]],
            .003,args.output/'original-components.json',deadline)
        if abs(group['variants'][0]['estimated_endpoint_m'][0]-.06164717193370928)>1e-9:
            raise ValueError('Instrumentation does not reproduce original endpoint')
        report['groups'].append(group);save()
        integer_frames=[]
        c=original.calibration
        for i in range(20):
            warp=lambda shift:cv2.warpAffine(original.texture,np.float32([[1,0,shift],[0,1,0]]),
                (c.width,c.height),flags=cv2.INTER_LINEAR)
            integer_frames.append(StereoFrame(warp(-i),warp(-i-8),i/30,'synthetic-integer-control',i,c.digest,
                pose=None,imu=(),provenance='diagnostic integer-rendered same2mplane,1pxstep'))
        report['groups'].append(measured_group(integer_frames,c,[PROTOCOL['variants'][4]['id']],.0125,
            args.output/'integer-components.json',deadline));save()
        for rel,sha in PROTOCOL['original_snapshot'].items():
            if digest_file(ROOT/rel)!=sha:raise ValueError('Original immutable snapshot changed after trial')
        report.update(status='MEASURED_PREDECLARED_SYNTHETIC_COMPONENTS',
            original_snapshot_unchanged=True,new_download_bytes=0,camera_initialized=False,firmware_initialized=False,
            backend='OpenCV SGBM/LK/PnP CPU and native depth converter',
            imported_source={module:{'path':str(Path(importlib.import_module(module).__file__)),
                'sha256':digest_file(Path(importlib.import_module(module).__file__))} for module in
                ['t265_reborn.depth','t265_reborn.sources','t265_reborn.model','t265_reborn.geometry']},
            fixed_pnp_source_sha256=digest_file(Path(prior.__file__)),
            versions=dict(python=sys.version.split()[0],numpy=np.__version__,opencv=cv2.__version__))
        size=sum(p.stat().st_size for p in args.output.rglob('*') if p.is_file())
        if size>PROTOCOL['new_evidence_limit_bytes']:raise RuntimeError('16MiB evidence limit exceeded')
        report['output_bytes_before_final']=size
    except BaseException as exc:
        report.update(status='FAIL',error_type=type(exc).__name__,error=str(exc));raise
    finally:save()
    print(json.dumps(report),flush=True)


if __name__=='__main__':main()
