#!/usr/bin/env python3
"""Bounded synthetic depth/verification allocation using public module APIs."""
import argparse
import csv
import json
from pathlib import Path
import resource
import time

import cv2
import numpy as np
from t265_reborn.depth import StereoDepth
from t265_reborn.mapping import OctomapMapper
from t265_reborn.recording import RecordingSource,digest_file
from t265_reborn.sources import ResizedSource
from t265_reborn.verification import ExtraComputeBudget,GeometricVerifier,InspectionPolicy,update_verification_reference


def evaluate(record,config,prices,limit_ms,policy,deadline,scenario):
    source=RecordingSource(record)
    small=ResizedSource(source,*config['base_size'])
    low=StereoDepth(small.calibration,disparities=config['base_disparities'])
    high=StereoDepth(source.calibration,disparities=config['refinement_disparities'])
    verifier=GeometricVerifier(threshold_px=config['residual_threshold_px'])
    selector=InspectionPolicy('none' if policy=='base' else policy,
        period=config['fixed_period'],phase=config['fixed_phase'],
        motion_m=config['rule_motion_m'],confidence=config['rule_confidence_max'])
    budget=ExtraComputeBudget(limit_ms,prices)
    mapper=OctomapMapper(resolution=.12,max_points=512,max_nodes=20000)
    previous=prior_depth=None
    rows=[]
    # One recorded iterator supplies both resolutions; never regenerate test pixels.
    for index,frame in enumerate(source):
        if time.monotonic()>deadline:raise TimeoutError('Fixed experiment deadline exhausted')
        begin=time.perf_counter()
        class OneFrame:
            calibration=source.calibration
            def __iter__(self):yield frame
        scaled=ResizedSource(OneFrame(),*config['base_size'])
        base_frame=next(iter(scaled))
        base_depth=low.compute(base_frame)
        policy_start=time.perf_counter()
        wants_check,why=selector.choose(index,previous,base_frame)
        if policy!='base':budget.account((time.perf_counter()-policy_start)*1000)
        check=None
        depth,used_frame,calibration=base_depth,base_frame,small.calibration
        action='none'
        if wants_check:
            work=budget.run('check',lambda:verifier.check(previous,prior_depth,base_frame,base_depth,small.calibration))
            if work.executed:check=work.value;action='check'
            else:why=work.reason
        elif policy!='base':
            work=budget.run('depth',lambda:high.compute(frame))
            if work.executed:
                depth,used_frame,calibration=work.value,frame,source.calibration
                action='depth'
            else:why=work.reason
        accepted=check is None or check.status=='PASS'
        mapped=mapper.integrate(used_frame,depth,calibration,accepted)
        error=np.abs(depth.depth[depth.valid]-config['known_plane_depth_m'])
        rows.append({'sequence':frame.sequence,'action':action,'decision':check.status if check else 'UNCHECKED',
            'reason':check.reason if check else why,'integrated':bool(mapped['integrated']),
            'valid_fraction':float(depth.valid.mean()),'depth_mae_m':float(error.mean()) if error.size else None,
            'check_ms':check.elapsed_ms if check else 0.,'optional_spent_ms':budget.spent_ms,
            'total_ms':(time.perf_counter()-begin)*1000})
        # Verification always uses the same coarse observation quality for every policy.
        previous,prior_depth,rows[-1]['reference_reseeded']=update_verification_reference(previous,prior_depth,base_frame,base_depth,check)
        if index+1>=config['frames']:break
    bad=set(config['jump_frames']) if scenario=='jumps' else set(range(config['challenge_bad_from_frame'],config['frames']))
    integrated={row['sequence'] for row in rows if row['integrated']}
    good=set(range(config['frames']))-bad
    return {'policy':policy,'optional_limit_ms':limit_ms,'optional_spent_ms':budget.spent_ms,
        'optional_overrun_ms':max(0.,budget.spent_ms-limit_ms),'overrun_actions':budget.overrun_actions,
        'executed':budget.executed,'denied':budget.denied,'bad_integrated':len(bad&integrated),'bad_total':len(bad),
        'good_integrated':len(good&integrated),'good_total':len(good),
        'mean_valid_fraction':float(np.mean([r['valid_fraction'] for r in rows])),
        'mean_depth_mae_m':float(np.mean([r['depth_mae_m'] for r in rows if r['depth_mae_m'] is not None])),
        'processing_total_ms':sum(r['total_ms'] for r in rows),
        'occupied_cells':len(mapper.occupied()),'rows':rows}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record-root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    out=args.output.resolve();out.relative_to(root/'private')
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    config=json.loads((root/'experiments/budget_config.json').read_text())
    cv2.setNumThreads(1)
    start=time.monotonic();deadline=start+config['deadline_seconds']
    validation=args.record_root/f"validation-{config['validation_seed']}-recording"
    source=RecordingSource(validation);small=ResizedSource(source,*config['base_size'])
    low=StereoDepth(small.calibration,disparities=config['base_disparities'])
    high=StereoDepth(source.calibration,disparities=config['refinement_disparities'])
    checker=GeometricVerifier(threshold_px=config['residual_threshold_px'])
    measurements={'check':[],'depth':[]};previous=prior_depth=None
    for index,frame in enumerate(source):
        class OneFrame:
            calibration=source.calibration
            def __iter__(self):yield frame
        small_frame=next(iter(ResizedSource(OneFrame(),*config['base_size'])))
        depth=low.compute(small_frame)
        begin=time.perf_counter();high.compute(frame)
        measurements['depth'].append((time.perf_counter()-begin)*1000)
        if previous is not None:
            begin=time.perf_counter();checker.check(previous,prior_depth,small_frame,depth,small.calibration)
            measurements['check'].append((time.perf_counter()-begin)*1000)
        previous,prior_depth=small_frame,depth
        if index+1>=config['pricing_frames']:break
    prices={k:float(np.percentile(v,95))*1.5 for k,v in measurements.items()}
    limits=[config['frames']*max(prices.values())*fraction for fraction in config['budget_fractions']]
    report={'schema':1,'config':config,'config_sha256':digest_file(root/'experiments/budget_config.json'),
        'source_sha256':{str(p.relative_to(root)):digest_file(p) for p in
            [Path(__file__).resolve(),root/'src/t265_reborn/verification.py']},
        'validation_data_sha256':digest_file(validation/'manifest.json'),
        'cost_samples_ms':measurements,'estimated_action_ms':prices,'optional_limits_ms':limits,
        'backend':'opencv-sgbm-cpu/native-depth-cpu/opencv-lk-cpu/numpy-reprojection-cpu/octomap-cpu',
        'results':[]}
    # Rotate execution order between seeds/repetitions to reduce order bias.
    modes=['none','fixed','rule','always']
    for repeat in range(config['repeats']):
        for split,seed,scenario in [('test',s,'jumps') for s in config['test_seeds']]+[('challenge',config['challenge_seed'],'drift')]:
            record=args.record_root/f'{split}-{seed}-recording'
            for limit in [0.]+limits:
                order=['base'] if limit==0 else np.roll(modes,(repeat+seed)%len(modes)).tolist()
                for policy in order:
                    result=evaluate(record,config,prices,limit,policy,deadline,scenario)
                    result.update(repeat=repeat,seed=seed,scenario=scenario,data_sha256=digest_file(record/'manifest.json'))
                    rows=result.pop('rows')
                    label=f'{repeat}-{seed}-{limits.index(limit) if limit else "base"}-{policy}'
                    with (out/(label+'.csv')).open('w',newline='') as file:
                        writer=csv.DictWriter(file,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
                    report['results'].append(result)
    report.update(runtime_s=time.monotonic()-start,max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  scope=config['scope'],status='PASS_EXPERIMENT_EXECUTED')
    (out/'results.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'status':report['status'],'runtime_s':report['runtime_s'],'max_rss_kib':report['max_rss_kib'],
        'limits_ms':limits,'prices_ms':prices,'runs':len(report['results'])}))


if __name__=='__main__':main()
