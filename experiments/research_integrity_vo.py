#!/usr/bin/env python3
"""Fixed exploratory stereo-depth VO; firmware pose and GT are offline only."""
import argparse
from collections import Counter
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
from t265_reborn.model import Calibration, StereoFrame
from t265_reborn.recording import digest_file
from t265_reborn.sources import ResizedSource, SyntheticSource

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from openloris_sdk_bag import transform
from wheel_fusion_metrics import interpolate
from t265_reborn.wheel import rotation_vector

CONFIG = json.loads((ROOT/'experiments/research_integrity_config.json').read_text())


def pnp_motion(points_previous, pixels_current, K, config=CONFIG):
    """Return T_current_previous from optical 3D/2D only; failure stays unavailable."""
    objects=np.asarray(points_previous,dtype=np.float64).reshape(-1,3)
    pixels=np.asarray(pixels_current,dtype=np.float64).reshape(-1,2)
    count=len(objects)
    if count!=len(pixels) or not np.isfinite(objects).all() or not np.isfinite(pixels).all():
        raise ValueError('Finite equal-size correspondence arrays required')
    if count<config['min_correspondences']:
        return None,dict(status='INSUFFICIENT_CORRESPONDENCES',correspondences=count,inliers=0)
    cv2.setRNGSeed(config['rng_seed'])
    success,rvec,tvec,inliers=cv2.solvePnPRansac(objects,pixels,np.asarray(K),None,
        iterationsCount=config['pnp_iterations'],reprojectionError=config['pnp_reprojection_px'],
        confidence=config['pnp_confidence'],flags=cv2.SOLVEPNP_EPNP)
    n=0 if inliers is None else len(inliers)
    if not success or n<config['min_inliers'] or n/count<config['min_inlier_fraction']:
        return None,dict(status='PNP_RANSAC_REJECTED',correspondences=count,inliers=n)
    selected=inliers.ravel()
    success,rvec,tvec=cv2.solvePnP(objects[selected],pixels[selected],np.asarray(K),None,
        rvec,tvec,True,flags=cv2.SOLVEPNP_ITERATIVE)
    if not success:
        return None,dict(status='PNP_REFINEMENT_FAILED',correspondences=count,inliers=n)
    T=np.eye(4);T[:3,:3]=cv2.Rodrigues(rvec)[0];T[:3,3]=tvec.ravel()
    predicted=cv2.projectPoints(objects[selected],rvec,tvec,np.asarray(K),None)[0].reshape(-1,2)
    errors=np.linalg.norm(predicted-pixels[selected],axis=1)
    return T,dict(status='TRACKED',correspondences=count,inliers=n,
        reprojection_median_px=float(np.median(errors)),
        reprojection_p95_px=float(np.percentile(errors,95)),
        estimated_translation_m=float(np.linalg.norm(T[:3,3])),
        estimated_rotation_deg=float(np.linalg.norm(rotation_vector(T[:3,:3]))*180/np.pi))


def track_motion(previous,current,K,config=CONFIG):
    """LK + previous stereo depth + PnP, with no pose/GT/IMU arguments."""
    mask=np.uint8(np.isfinite(previous.depth)&previous.valid&
        (previous.depth>=config['min_depth_m'])&(previous.depth<=config['max_depth_m']))*255
    features=cv2.goodFeaturesToTrack(previous.left,config['max_features'],
        config['feature_quality'],config['feature_min_distance_px'],mask=mask,
        blockSize=config['feature_block_size'])
    if features is None:
        return None,dict(status='NO_DEPTH_FEATURES',features=0,correspondences=0,inliers=0)
    options=dict(winSize=tuple(config['lk_window']),maxLevel=config['lk_levels'],
        criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,
            config['lk_iterations'],config['lk_epsilon']))
    tracked,status,_=cv2.calcOpticalFlowPyrLK(previous.left,current.left,features,None,**options)
    if tracked is None:
        return None,dict(status='LK_FAILED',features=len(features),correspondences=0,inliers=0)
    back,reverse_status,_=cv2.calcOpticalFlowPyrLK(current.left,previous.left,tracked,None,**options)
    if back is None:
        return None,dict(status='LK_REVERSE_FAILED',features=len(features),correspondences=0,inliers=0)
    old,new=features.reshape(-1,2),tracked.reshape(-1,2)
    good=(status.ravel()==1)&(reverse_status.ravel()==1)&np.isfinite(new).all(1)&(
        np.linalg.norm(back.reshape(-1,2)-old,axis=1)<=config['max_forward_backward_px'])
    good &= (new[:,0]>=0)&(new[:,0]<current.left.shape[1])&(
        new[:,1]>=0)&(new[:,1]<current.left.shape[0])
    old,new=old[good],new[good]
    pixels=np.rint(old).astype(int)
    z=previous.depth[pixels[:,1],pixels[:,0]]
    objects=np.column_stack(((old[:,0]-K[0,2])*z/K[0,0],
        (old[:,1]-K[1,2])*z/K[1,1],z))
    T,info=pnp_motion(objects,new,K,config)
    info['features']=len(features)
    info['forward_backward_pass']=len(old)
    return T,info


class ImageOnlySource:
    """SHA-checked pixels/calibration/timestamps; pose and IMU are never loaded into frames."""
    def __init__(self,directory):
        self.path=Path(directory)
        self.manifest=json.loads((self.path/'manifest.json').read_text())
        self.calibration=Calibration(**self.manifest['calibration'])
        if (self.manifest['schema']!=1 or not self.manifest['complete'] or
                self.calibration.digest!=self.manifest['calibration_hash']):
            raise ValueError('Complete calibrated neutral recording required')
        self.entries=self.manifest['frames']

    def __iter__(self):
        last=None
        for item in self.entries:
            name=item['file'];path=self.path/name
            if Path(name).name!=name or not name.endswith('.npz') or path.is_symlink():
                raise ValueError('Invalid recording member')
            if digest_file(path)!=item['sha256']:
                raise ValueError('Neutral image SHA mismatch')
            stamp=item['timestamp_s']
            if last is not None and stamp<=last:
                raise ValueError('Strict image timestamps required')
            last=stamp
            with np.load(path,allow_pickle=False) as x:
                frame=StereoFrame(x['left'],x['right'],stamp,item['clock'],item['sequence'],
                    self.calibration.digest,pose=None,imu=(),provenance='image-only exploratory VO')
            yield frame


def run_vo(source,config=CONFIG,deadline=None):
    resized=ResizedSource(source,*config['size'])
    depth=StereoDepth(resized.calibration,disparities=config['disparities'],
        block_size=config['block_size'],max_depth=config['max_depth_m'],
        lr_check=config['lr_check'],fisheye_fov_degrees=config['fisheye_fov_degrees'])
    rows=[];previous=None;world=np.eye(4);segment=0
    online_start=time.perf_counter()
    for i,frame in enumerate(resized):
        if deadline is not None and time.monotonic()>deadline:
            raise TimeoutError('Fixed exploratory VO work deadline reached')
        if frame.pose is not None:
            # Synthetic callers explicitly remove it; real ImageOnlySource never adds it.
            raise ValueError('VO must not receive a firmware or GT pose')
        begin=time.perf_counter();current=depth.compute(frame);depth_ms=(time.perf_counter()-begin)*1000
        info=dict(status='INITIALIZED',features=0,correspondences=0,inliers=0)
        T=None
        if previous is not None:
            T,info=track_motion(previous,current,current.K,config)
            if T is None:
                segment+=1;world=np.eye(4)
            else:
                world=world@np.linalg.inv(T)
        row=dict(index=i,sequence=frame.sequence,timestamp_s=frame.timestamp_s,
            segment=segment,T_origin_rect=world.tolist(),motion=info,
            depth_valid_fraction=float(current.valid.mean()),depth_ms=depth_ms,
            resize_ms=resized.last_resize_ms,vo_step_ms=(time.perf_counter()-begin)*1000)
        rows.append(row);previous=current
    return rows,dict(backend=depth.backend,K=depth.K.tolist(),
        R_rect_left=depth.R1.tolist(),calibration_hash=resized.calibration.digest,
        online_wall_s=time.perf_counter()-online_start)


def trajectory_metrics(times,estimated,gt,valid,config=CONFIG,gt_reference=None):
    times=np.asarray(times);estimated=np.asarray(estimated);gt=np.asarray(gt);valid=np.asarray(valid)
    selected_times=times[valid];ep=estimated[valid];gp=gt[valid]
    if len(ep)<2:
        return dict(status='INSUFFICIENT_GT',associated_poses=int(valid.sum()))
    first=gp[0]@np.linalg.inv(ep[0])
    first_errors=np.linalg.norm((first@ep)[:,:3,3]-gp[:,:3,3],axis=1)
    a,b=ep[:,:3,3],gp[:,:3,3]
    u,s,vh=np.linalg.svd((a-a.mean(0)).T@(b-b.mean(0)))
    R=vh.T@np.diag([1,1,np.linalg.det(vh.T@u.T)])@u.T
    aligned_errors=np.linalg.norm(a@R.T+b.mean(0)-R@a.mean(0)-b,axis=1)
    # Sparse selected images need their own interpolation gap, not relaxed GT gaps.
    e_end,e_valid=interpolate(times,estimated,times+config['rpe_delta_s'],
        max_gap=config['max_estimated_gap_s'])
    if gt_reference is None:
        g_end,g_valid=interpolate(times[valid],gt[valid],times+config['rpe_delta_s'],
            max_gap=config['max_gt_gap_s'])
    else:
        g_end,g_valid=interpolate(gt_reference[0],gt_reference[1],times+config['rpe_delta_s'],
            max_gap=config['max_gt_gap_s'])
    rpe_t=[];rpe_r=[]
    for i in range(len(times)):
        if not(valid[i] and e_valid[i] and g_valid[i]):continue
        relative_est=np.linalg.inv(estimated[i])@e_end[i]
        relative_gt=np.linalg.inv(gt[i])@g_end[i]
        error=np.linalg.inv(relative_gt)@relative_est
        rpe_t.append(float(np.linalg.norm(error[:3,3])))
        rpe_r.append(float(np.linalg.norm(rotation_vector(error[:3,:3]))*180/np.pi))
    return dict(status='MEASURED',associated_poses=len(ep),
        first_pose_alignment_ate_rmse_m=float(np.sqrt(np.mean(first_errors**2))),
        se3_alignment_ate_rmse_m=float(np.sqrt(np.mean(aligned_errors**2))),
        alignment_singular_values=s.tolist(),scale_fit=False,rpe_pairs=len(rpe_t),
        rpe_translation_rmse_m=float(np.sqrt(np.mean(np.square(rpe_t)))) if rpe_t else None,
        rpe_rotation_rmse_deg=float(np.sqrt(np.mean(np.square(rpe_r)))) if rpe_r else None)


def synthetic_check(config=CONFIG):
    c=dict(config,size=[192,128])
    original=SyntheticSource(frames=20,seed=7)
    class NoPose:
        calibration=original.calibration
        def __iter__(self):
            for f in original:yield replace(f,pose=None,imu=())
    rows,meta=run_vo(NoPose(),c)
    truth=np.repeat(np.eye(4)[None],len(rows),axis=0)
    truth[:,0,3]=np.arange(len(rows))*.003
    estimates=np.array([r['T_origin_rect'] for r in rows])
    metrics=trajectory_metrics([r['timestamp_s'] for r in rows],estimates,truth,
        np.ones(len(rows),bool),c)
    return dict(rows=rows,summary=metrics,segments=1+max(r['segment'] for r in rows),
        expected_end_translation_m=.057,estimated_end_translation_m=estimates[-1,:3,3].tolist(),
        backend=meta['backend'],fixture='Existing known2m translating optical plane; pose stripped before VO')


def offline_evaluation(recording,input_root,rows,meta,config=CONFIG):
    # This function is called only after all VO updates and trajectory serialization.
    manifest=json.loads((recording/'manifest.json').read_text())
    extraction=json.loads((input_root/'result.json').read_text())
    raw=json.loads((input_root/'raw-input.json').read_text())
    gt_path=input_root/'groundtruth.json'
    if digest_file(gt_path)!=extraction['artifacts']['groundtruth']:
        raise ValueError('Independent GT integrity mismatch')
    truth=json.loads(gt_path.read_text())
    if any(r['header']['frame']!='gt_map' or r['child']!='base_link' for r in truth):
        raise ValueError('Expected OptiTrack gt_map to base_link')
    calibration=json.loads((input_root/'calibration.json').read_text())
    transforms={r['child']:transform(r) for r in calibration['/tf_static']}
    if not any(r['child']=='t265_fisheye1' and r['header']['frame']=='base_link'
               for r in calibration['/tf_static']):
        raise ValueError('Direct body-camera calibration required')
    base_left=transforms['t265_fisheye1']
    left_rect=np.eye(4);left_rect[:3,:3]=np.asarray(meta['R_rect_left']).T
    gt_times=[(r['header']['stamp_ns']-raw['raw_origin_ns'])*1e-9 for r in truth]
    gt_base=np.array([transform(r) for r in truth])
    gt_rect=gt_base@base_left@left_rect
    stamps=np.array([r['timestamp_s'] for r in rows])
    gt,valid=interpolate(gt_times,gt_rect,stamps,max_gap=config['max_gt_gap_s'])
    estimates=np.array([r['T_origin_rect'] for r in rows])
    c=Calibration(**manifest['calibration'])
    firmware=np.array([np.asarray(e['pose']['T_world_pose'])@c.T_pose_left@left_rect
        for e in manifest['frames']])
    firmware_stamps=np.array([e['pose']['timestamp_s'] for e in manifest['frames']])
    firmware_gt,firmware_valid=interpolate(gt_times,gt_rect,firmware_stamps,
        max_gap=config['max_gt_gap_s'])
    firmware_metrics=trajectory_metrics(firmware_stamps,firmware,firmware_gt,firmware_valid,config,(gt_times,gt_rect))
    align=firmware_gt[0]@np.linalg.inv(firmware[0])
    firmware_error=np.linalg.norm((align@firmware)[:,:3,3]-firmware_gt[:,:3,3],axis=1)
    witness=[];edge_gt_translation_errors=[];edge_firmware_translation_errors=[]
    local_error_labels=[];local_witness_labels=[]
    for i in range(1,len(rows)):
        if rows[i]['motion']['status']!='TRACKED':
            witness.append(dict(index=i,status='UNAVAILABLE',reason=rows[i]['motion']['status']))
            continue
        vo_relative=np.linalg.inv(estimates[i-1])@estimates[i]
        fw_relative=np.linalg.inv(firmware[i-1])@firmware[i]
        discrepancy=np.linalg.inv(vo_relative)@fw_relative
        translation=float(np.linalg.norm(discrepancy[:3,3]))
        rotation=float(np.linalg.norm(rotation_vector(discrepancy[:3,:3]))*180/np.pi)
        alarm=translation>config['witness_translation_m'] or rotation>config['witness_rotation_deg']
        item=dict(index=i,status='AVAILABLE',translation_disagreement_m=translation,
            rotation_disagreement_deg=rotation,descriptive_alarm=bool(alarm))
        if valid[i] and valid[i-1]:
            relative_truth=np.linalg.inv(gt[i-1])@gt[i]
            ve=np.linalg.inv(relative_truth)@vo_relative
            fe=np.linalg.inv(relative_truth)@fw_relative
            verror=float(np.linalg.norm(ve[:3,3]));ferror=float(np.linalg.norm(fe[:3,3]))
            item.update(vo_relative_gt_translation_error_m=verror,
                firmware_relative_gt_translation_error_m=ferror)
            edge_gt_translation_errors.append(verror);edge_firmware_translation_errors.append(ferror)
            local_error_labels.append(ferror>config['position_label_m']);local_witness_labels.append(alarm)
        if firmware_valid[i]:
            item['offline_firmware_global_bad_label']=bool(firmware_error[i]>config['position_label_m'])
        witness.append(item)
    segments=[]
    for segment in sorted({r['segment'] for r in rows}):
        indices=np.array([i for i,r in enumerate(rows) if r['segment']==segment])
        seg=dict(segment=segment,pairs=len(indices),span_s=float(stamps[indices[-1]]-stamps[indices[0]]))
        if len(indices)>=2:
            seg.update(trajectory_metrics(stamps[indices],estimates[indices],gt[indices],valid[indices],config,(gt_times,gt_rect)))
        else:seg['status']='SINGLE_ORIGIN_ONLY'
        segments.append(seg)
    available=[w for w in witness if w['status']=='AVAILABLE']
    bad_available=[w for w in available if w.get('offline_firmware_global_bad_label') is True]
    alarms=[w for w in available if w['descriptive_alarm']]
    def rms(x):return float(np.sqrt(np.mean(np.square(x)))) if x else None
    return dict(sequence=extraction['sequence'],pairs=len(rows),span_s=float(stamps[-1]-stamps[0]),
        tracked_edges=len(available),failed_edges=len(witness)-len(available),
        failure_reasons=dict(Counter(w['reason'] for w in witness if w['status']=='UNAVAILABLE')),
        gt_available=int(valid.sum()),gt_unavailable=int((~valid).sum()),
        continuity_segments=segments,
        whole_trajectory_metrics=(segments[0] if len(segments)==1 else dict(status='INVALID_DISCONNECTED')),
        firmware_rectified_camera_metrics=firmware_metrics,
        global_position_bad_labels=int(np.sum((firmware_error>config['position_label_m'])&firmware_valid)),
        global_bad_labels_with_available_witness=len(bad_available),
        global_bad_labels_with_descriptive_alarm=sum(w['descriptive_alarm'] for w in bad_available),
        descriptive_alarm_count=len(alarms),
        witness_disagreement_translation_rmse_m=rms([w['translation_disagreement_m'] for w in available]),
        witness_disagreement_rotation_rmse_deg=rms([w['rotation_disagreement_deg'] for w in available]),
        vo_step_gt_translation_rmse_m=rms(edge_gt_translation_errors),
        firmware_step_gt_translation_rmse_m=rms(edge_firmware_translation_errors),
        local_gt_bad_steps=int(sum(local_error_labels)),
        local_gt_bad_steps_alarm=int(sum(b and a for b,a in zip(local_error_labels,local_witness_labels))),
        max_pose_image_age_s=float(np.max(np.abs(firmware_stamps-stamps))),
        source_gt_sha256=digest_file(gt_path),source_calibration_sha256=digest_file(input_root/'calibration.json'),
        raw_input_bag_sha256=raw['bag_sha256'],witness_rows=witness)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recording',type=Path)
    parser.add_argument('--input',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--synthetic-only',action='store_true')
    args=parser.parse_args()
    args.output=args.output.resolve();args.output.relative_to(ROOT/'private')
    args.output.mkdir(parents=True,mode=0o700,exist_ok=False)
    cv2.setNumThreads(CONFIG['thread_count'])
    start=time.monotonic()
    report=dict(status='IN_PROGRESS',config=CONFIG,config_sha256=digest_file(ROOT/'experiments/research_integrity_config.json'),
        new_download_bytes=0,camera_initialized=False,firmware_initialized=False)
    def save():
        report.update(runtime_s=time.monotonic()-start,max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        (args.output/'result.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    save()
    try:
        if args.synthetic_only:
            result=synthetic_check()
            (args.output/'synthetic-trajectory.json').write_text(json.dumps(result.pop('rows'))+'\n')
            report.update(synthetic=result,status='MEASURED_SYNTHETIC_FIXED_BASELINE')
        else:
            if args.recording is None or args.input is None:raise ValueError('Real input and recording required')
            source=ImageOnlySource(args.recording)
            conversion=json.loads((args.recording/'conversion-result.json').read_text())
            if (conversion['status']!='PASS_NEUTRAL_RECORDING' or conversion['firmware_case']!='raw-1'
                or conversion['record_manifest_sha256']!=digest_file(args.recording/'manifest.json')
                or conversion['groundtruth_read_by_converter'] or conversion['wheel_pose_read_by_converter']):
                raise ValueError('Verified new raw-only firmware recording contract required')
            if (len(source.entries)<120 or
                source.entries[-1]['timestamp_s']-source.entries[0]['timestamp_s']<CONFIG['minimum_real_span_s']):
                raise ValueError('Long real sequence required')
            report['record_manifest_sha256']=digest_file(args.recording/'manifest.json')
            rows,meta=run_vo(source,deadline=start+CONFIG['work_deadline_seconds'])
            trajectory=args.output/'vo-trajectory.json'
            trajectory.write_text(json.dumps(rows,allow_nan=False)+'\n')
            report.update(online_metadata=meta,trajectory_sha256=digest_file(trajectory))
            save()
            offline=offline_evaluation(args.recording,args.input,rows,meta)
            witness=offline.pop('witness_rows')
            (args.output/'offline-witness.json').write_text(json.dumps(witness,allow_nan=False)+'\n')
            report.update(offline=offline,status='MEASURED_EXPLORATORY_WITNESS',
                depth_valid_fraction_mean=float(np.mean([r['depth_valid_fraction'] for r in rows])),
                depth_median_ms=float(np.median([r['depth_ms'] for r in rows])),
                depth_plus_vo_median_ms=float(np.median([r['vo_step_ms'] for r in rows])),
                processing_scope='Image SHA/decode included online wall; median excludes decode/export/GT and reports resize separately',
                online_inputs='Owned stereo uint8 images, calibrated rectified K/depth, timestamp; pose=None, imu=()',
                gt_read_only_after_vo_serialized=True)
        source_hashes={}
        for module in ['t265_reborn.depth','t265_reborn.geometry','t265_reborn.model','t265_reborn.sources']:
            path=Path(importlib.import_module(module).__file__)
            source_hashes[module]=dict(path=str(path),sha256=digest_file(path))
        report['actual_imported_source']=source_hashes
        report['experiment_sha256']=digest_file(Path(__file__))
        report['versions']=dict(python=sys.version.split()[0],opencv=cv2.__version__,numpy=np.__version__)
        size=sum(p.stat().st_size for p in args.output.rglob('*') if p.is_file())
        if size>CONFIG['output_bytes']:raise RuntimeError('New evidence budget exceeded')
        report['output_bytes_before_final']=size
    except BaseException as exc:
        report.update(status='FAIL',error_type=type(exc).__name__,error=str(exc))
        raise
    finally:save()
    print(json.dumps(dict(status=report['status'],runtime_s=report['runtime_s'],
        offline=report.get('offline'),synthetic=report.get('synthetic'))),flush=True)


if __name__=='__main__':main()
