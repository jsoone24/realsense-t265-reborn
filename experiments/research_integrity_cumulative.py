#!/usr/bin/env python3
"""Post-result exploratory cumulative disagreement; no VO rerun or GT gauge input."""
import argparse
import json
from pathlib import Path
import sys
import time
import resource
import numpy as np
from t265_reborn.model import Calibration
from t265_reborn.recording import digest_file
from t265_reborn.wheel import rotation_vector

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'experiments'))
from research_integrity_vo import CONFIG,offline_evaluation
sys.path.insert(0,str(ROOT/'tools'))
from openloris_sdk_bag import transform
from wheel_fusion_metrics import interpolate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--recording',type=Path,required=True)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--vo-result',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    args.output=args.output.resolve();args.output.relative_to(ROOT/'private')
    args.output.mkdir(mode=0o700,parents=True,exist_ok=False)
    start=time.monotonic()
    result=dict(status='IN_PROGRESS',analysis_order='POST_RESULT_EXPLORATORY',
        new_download_bytes=0,vo_reexecuted=False,online_gt_inputs=False)
    def save():
        result.update(runtime_s=time.monotonic()-start,max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        (args.output/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    try:
        captured=json.loads(args.vo_result.read_text())
        trajectory=args.vo_result.parent/'vo-trajectory.json'
        if captured['status']!='MEASURED_EXPLORATORY_WITNESS' or digest_file(trajectory)!=captured['trajectory_sha256']:
            raise ValueError('Immutable measured trajectory SHA required')
        recording=args.recording/'manifest.json'
        if digest_file(recording)!=captured['record_manifest_sha256']:
            raise ValueError('Neutral recording identity mismatch')
        rows=json.loads(trajectory.read_text())
        if len({r['segment'] for r in rows})!=1:
            raise ValueError('Whole-run cumulative disagreement unavailable across failed segment boundary')
        conversion=json.loads((args.recording/'conversion-result.json').read_text())
        raw=json.loads((args.input/'raw-input.json').read_text())
        source=json.loads((args.input/'result.json').read_text())
        if conversion['raw_input_bag_sha256']!=raw['bag_sha256']:
            raise ValueError('Neutral/source run identity mismatch')
        for name in ['groundtruth','calibration']:
            if digest_file(args.input/(name+'.json'))!=source['artifacts'][name]:
                raise ValueError('Published input metadata hash mismatch: '+name)
        manifest=json.loads(recording.read_text());c=Calibration(**manifest['calibration'])
        left_rect=np.eye(4);left_rect[:3,:3]=np.asarray(captured['online_metadata']['R_rect_left']).T
        fw=np.array([np.asarray(e['pose']['T_world_pose'])@c.T_pose_left@left_rect for e in manifest['frames']])
        vo=np.array([r['T_origin_rect'] for r in rows])
        gauge=fw[0]@np.linalg.inv(vo[0])  # No GT in either operand.
        aligned=gauge@vo
        errors=np.linalg.inv(fw)@aligned
        d_t=np.linalg.norm(errors[:,:3,3],axis=1)
        d_r=np.array([np.linalg.norm(rotation_vector(e[:3,:3]))*180/np.pi for e in errors])
        alarm=(d_t>CONFIG['witness_translation_m'])|(d_r>CONFIG['witness_rotation_deg'])
        # Only after disagreement/gauge/alarms have been computed do we load GT.
        calibration=json.loads((args.input/'calibration.json').read_text())
        base_left=next(transform(r) for r in calibration['/tf_static']
            if r['header']['frame']=='base_link' and r['child']=='t265_fisheye1')
        truth=json.loads((args.input/'groundtruth.json').read_text())
        gt_times=[(r['header']['stamp_ns']-raw['raw_origin_ns'])*1e-9 for r in truth]
        gt_rect=np.array([transform(r)@base_left@left_rect for r in truth])
        fw_stamps=[e['pose']['timestamp_s'] for e in manifest['frames']]
        gt,valid=interpolate(gt_times,gt_rect,fw_stamps,max_gap=CONFIG['max_gt_gap_s'])
        if not valid[0]:raise ValueError('First firmware GT label anchor unavailable')
        gt_gauge=gt[0]@np.linalg.inv(fw[0])
        fw_gt_error=np.linalg.norm((gt_gauge@fw)[:,:3,3]-gt[:,:3,3],axis=1)
        bad=(fw_gt_error>CONFIG['position_label_m'])&valid
        good=(~bad)&valid
        data=[dict(index=i,timestamp_s=rows[i]['timestamp_s'],translation_disagreement_m=float(d_t[i]),
            rotation_disagreement_deg=float(d_r[i]),descriptive_alarm=bool(alarm[i]),
            offline_firmware_global_bad_label=bool(bad[i]) if valid[i] else None,
            offline_firmware_position_error_m=float(fw_gt_error[i]) if valid[i] else None) for i in range(len(rows))]
        data_path=args.output/'offline-cumulative.json'
        data_path.write_text(json.dumps(data,allow_nan=False)+'\n')
        result.update(status='MEASURED_POST_RESULT_CUMULATIVE_DIAGNOSTIC',
            sequence=captured['offline']['sequence'],pairs=len(rows),gauge='First rectified-camera fw and VO poses only; fixed once; GT excluded',
            translation_threshold_m=CONFIG['witness_translation_m'],rotation_threshold_deg=CONFIG['witness_rotation_deg'],
            gt_label_m=CONFIG['position_label_m'],gt_gap_s=CONFIG['max_gt_gap_s'],
            gt_label_scope='Position >0.1m after separate first firmware pose GT alignment; descriptive not causal tracking fault',
            translation_disagreement_rmse_m=float(np.sqrt(np.mean(d_t*d_t))),
            translation_disagreement_max_m=float(d_t.max()),
            rotation_disagreement_rmse_deg=float(np.sqrt(np.mean(d_r*d_r))),
            rotation_disagreement_max_deg=float(d_r.max()),alarms=int(alarm.sum()),
            bad_labels=int(bad.sum()),good_labels=int(good.sum()),unavailable_labels=int((~valid).sum()),
            bad_label_alarm=int(np.sum(bad&alarm)),bad_label_no_alarm=int(np.sum(bad&~alarm)),
            good_label_alarm=int(np.sum(good&alarm)),good_label_no_alarm=int(np.sum(good&~alarm)),
            unavailable_label_alarm=int(np.sum((~valid)&alarm)),
            first_alarm_s=float(rows[np.flatnonzero(alarm)[0]]['timestamp_s']) if alarm.any() else None,
            first_bad_label_s=float(rows[np.flatnonzero(bad)[0]]['timestamp_s']) if bad.any() else None,
            input_vo_result_sha256=digest_file(args.vo_result),input_trajectory_sha256=digest_file(trajectory),
            input_record_manifest_sha256=digest_file(recording),output_rows_sha256=digest_file(data_path),
            config_sha256=captured['config_sha256'],analysis_sha256=digest_file(Path(__file__)),
            limitations='Analysis proposed after viewing runs. Shared images/stereo calibration, common errors, depth bias, timing offsets and first-gauge rotation remain unisolated. Not held-out validation, integrity PASS or failure attribution.')
    except BaseException as exc:
        result.update(status='FAIL',error_type=type(exc).__name__,error=str(exc));raise
    finally:save()
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
