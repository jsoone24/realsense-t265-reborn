#!/usr/bin/env python3
"""Recorded real-image optional depth/check allocation; no camera or training.

Costs use the first eight clean pairs only. GT labels stay outside algorithms.
Host pose perturbations are synthetic; coverage is not depth/map accuracy.
"""
import argparse
from collections import Counter
import csv
from dataclasses import replace
import json
from pathlib import Path
import resource
import sys
import time

import cv2
import numpy as np
from t265_reborn.depth import StereoDepth
from t265_reborn.mapping import OctomapMapper
from t265_reborn.recording import RecordingSource, digest_file
from t265_reborn.sources import ResizedSource
from t265_reborn.verification import ExtraComputeBudget, GeometricVerifier, InspectionPolicy, update_verification_reference
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from openloris_sdk_bag import transform
from wheel_fusion_metrics import interpolate


class Frames:
    def __init__(self, calibration, frames):
        self.calibration, self.frames = calibration, frames

    def __iter__(self):
        yield from self.frames


def coarse(frame, calibration):
    resized = ResizedSource(Frames(calibration, [frame]), 212, 200)
    return next(iter(resized)), resized.calibration


def pricing(frames, calibration):
    small_cal = coarse(frames[0], calibration)[1]
    low, high = StereoDepth(small_cal, disparities=32), StereoDepth(calibration, disparities=32)
    verifier = GeometricVerifier(threshold_px=2.)
    values = {'depth': [], 'check': []}
    previous = prior_depth = None
    for frame in frames[:8]:
        small, _ = coarse(frame, calibration)
        depth = low.compute(small)
        begin = time.perf_counter(); high.compute(frame)
        values['depth'].append((time.perf_counter() - begin) * 1000)
        if previous is not None:
            begin = time.perf_counter(); verifier.check(previous, prior_depth, small, depth, small_cal)
            values['check'].append((time.perf_counter() - begin) * 1000)
        previous, prior_depth = small, depth
    return values, {key: float(np.percentile(value, 95)) * 1.5 for key, value in values.items()}


def evaluate(frames, calibration, prices, limit, policy, deadline):
    small_cal = coarse(frames[0], calibration)[1]
    low, high = StereoDepth(small_cal, disparities=32), StereoDepth(calibration, disparities=32)
    verifier = GeometricVerifier(threshold_px=2.)
    selector = InspectionPolicy('none' if policy == 'base' else policy, period=4, phase=2,
                                motion_m=.08, confidence=1)
    budget = ExtraComputeBudget(limit, prices)
    mapper = OctomapMapper(resolution=.12, max_points=512, max_nodes=20000)
    previous = prior_depth = None
    rows = []
    for index, frame in enumerate(frames):
        if time.monotonic() > deadline:raise TimeoutError('Recorded110s work budget exhausted')
        begin = time.perf_counter()
        small, _ = coarse(frame, calibration)
        base_depth = low.compute(small)
        policy_begin = time.perf_counter()
        wants_check, why = selector.choose(index, previous, small)
        if policy != 'base':budget.account((time.perf_counter() - policy_begin) * 1000)
        depth, used_frame, used_cal = base_depth, small, small_cal
        action, check = 'none', None
        if wants_check:
            work = budget.run('check', lambda: verifier.check(previous, prior_depth, small, base_depth, small_cal))
            if work.executed:action, check = 'check', work.value
            else:why = work.reason
        elif policy != 'base':
            work = budget.run('depth', lambda: high.compute(frame))
            if work.executed:action, depth, used_frame, used_cal = 'depth', work.value, frame, calibration
            else:why = work.reason
        accepted = check is None or check.status == 'PASS'
        mapping = mapper.integrate(used_frame, depth, used_cal, accepted)
        rows.append({'sequence': frame.sequence, 'action': action,
                     'decision': check.status if check else 'UNCHECKED',
                     'reason': check.reason if check else why,
                     'integrated': bool(mapping['integrated']), 'map_reason': mapping['reason'],
                     'valid_fraction': float(depth.valid.mean()), 'optional_spent_ms': budget.spent_ms,
                     'total_ms': (time.perf_counter() - begin) * 1000})
        # Every policy keeps the same coarse reference; no GT/pose correction.
        previous, prior_depth, rows[-1]['reference_reseeded'] = update_verification_reference(previous, prior_depth, small, base_depth, check)
    return {'policy': policy, 'frames': len(rows), 'optional_limit_ms': limit,
            'optional_spent_ms': budget.spent_ms, 'optional_overrun_ms': max(0., budget.spent_ms - limit),
            'overrun_actions': budget.overrun_actions, 'executed': budget.executed, 'denied': budget.denied,
            'reference_reseeds': sum(row['reference_reseeded'] for row in rows),
            'processing_total_ms': sum(row['total_ms'] for row in rows),
            'mean_valid_fraction': float(np.mean([row['valid_fraction'] for row in rows])),
            'map_exclusions': dict(Counter(row['map_reason'] for row in rows if not row['integrated'])),
            'geometric_rejections': sum(row['decision'] == 'REJECT' for row in rows),
            'unavailable_checks': sum(row['decision'] == 'UNAVAILABLE' for row in rows), 'rows': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('recording', 'input', 'firmware-result', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--audit-pricing', type=Path, help='Frozen prior clean-validation prices; three scenarios/one repeat/low ceiling only')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    for path in (args.recording, args.input, args.firmware_result, args.output):
        path.resolve().relative_to(root / 'private')
    cv2.setNumThreads(1)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    begin = time.monotonic(); deadline = begin + 110
    source = ResizedSource(RecordingSource(args.recording), 424, 400)
    frames = list(source)
    if len(frames) != 39:raise ValueError('This bounded pilot requires the verified39-pair public window')
    firmware = json.loads(args.firmware_result.read_text())
    conversion = json.loads((args.recording / 'conversion-result.json').read_text())
    expected = json.loads((args.input / 'raw-input.json').read_text())
    if (firmware['status'] != 'CAPTURED_COMPARISON' or firmware['recorded_pose_forwarded']
            or firmware['bag_sha256'] != expected['bag_sha256']
            or conversion['record_manifest_sha256'] != digest_file(args.recording / 'manifest.json')):
        raise ValueError('Verified public input and new physical firmware pose required')
    extraction = json.loads((args.input / 'result.json').read_text())
    if digest_file(args.input / 'groundtruth.json') != extraction['artifacts']['groundtruth']:
        raise ValueError('GT integrity mismatch')
    truth = json.loads((args.input / 'groundtruth.json').read_text())
    if any(row['header']['frame'] != 'gt_map' or row['child'] != 'base_link' for row in truth):
        raise ValueError('Independent Office mocap required')
    origin = expected['raw_origin_ns']
    gt_times = [(row['header']['stamp_ns'] - origin) * 1e-9 for row in truth]
    gt_matrices = [transform(row) @ np.asarray(firmware['T_base_pose']) for row in truth]
    gt, valid = interpolate(gt_times, gt_matrices, [frame.pose.timestamp_s for frame in frames])
    if not np.all(valid):raise ValueError('All recorded poses require GT association')
    align = gt[0] @ np.linalg.inv(frames[0].pose.T_world_pose)
    if args.audit_pricing:
        args.audit_pricing.resolve().relative_to(root / 'private')
        audit = json.loads(args.audit_pricing.read_text())
        if audit['status'] != 'PASS_EXPERIMENT_EXECUTED' or audit['protocol']['record_manifest_sha256'] != conversion['record_manifest_sha256']:
            raise ValueError('Frozen pricing requires a completed comparison on identical input')
        costs, prices = audit['cost_samples_ms'], audit['estimated_action_ms']
    else:costs, prices = pricing(frames[:8], source.calibration)
    test = frames[8:]
    fractions = [.25] if args.audit_pricing else [.25, .75]
    repeats = 1 if args.audit_pricing else 2
    limits = [len(test) * max(prices.values()) * fraction for fraction in fractions]
    protocol = {'pricing_pairs': 8, 'test_pairs': len(test), 'base_size': [212,200],
                'extra_depth_size': [424,400], 'base_extra_disparities': [32,32],
                'cost_estimate': 'First8 clean pairs only; p95 times1.5; no outcome tuning',
                'budget_fractions': fractions, 'optional_limit_ms': limits,
                'policy_settings': {'fixed_period': 4, 'fixed_phase': 2, 'rule_motion_m': .08,
                                    'confidence_max': 1, 'residual_threshold_px': 2.},
                'map_settings': {'resolution_m': .12, 'max_points': 512, 'max_nodes': 20000},
                'repeats': repeats, 'pose_label_m': .1,
                'frozen_pricing_evidence_sha256': digest_file(args.audit_pricing) if args.audit_pricing else None,
                'gt_alignment': 'First-clean-pose SE3 fixed once before perturbation; no scale/refit',
                'faults': 'Host-only synthetic .18m jumps at original indices10/19/28/37; drift .02m per test index',
                'setup_including_decode_gt_pricing_s': time.monotonic() - begin,
                'record_manifest_sha256': digest_file(args.recording / 'manifest.json'),
                'groundtruth_sha256': extraction['artifacts']['groundtruth'],
                'limits': {'seconds': 120, 'memory_bytes': 1073741824, 'new_disk_bytes': 536870912}}
    report = {'status': 'RUNNING', 'protocol': protocol, 'cost_samples_ms': costs,
              'estimated_action_ms': prices, 'results': []}
    (args.output / 'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n')
    for scenario_index, scenario in enumerate(('clean','synthetic_jumps','synthetic_drift')):
        perturbed, bad = [], set()
        for index, (frame, truth_pose) in enumerate(zip(test,gt[8:])):
            offset = (.18 if index+8 in (10,19,28,37) else 0.) if scenario == 'synthetic_jumps' else (.02*index if scenario == 'synthetic_drift' else 0.)
            matrix = frame.pose.T_world_pose.copy(); matrix[0,3] += offset
            perturbed.append(replace(frame,pose=replace(frame.pose,T_world_pose=matrix)))
            if np.linalg.norm((align @ matrix)[:3,3] - truth_pose[:3,3]) > .1:bad.add(frame.sequence)
        good = {frame.sequence for frame in test} - bad
        jobs = [(0,0.,'base')]
        for repeat in range(repeats):
            for limit in limits:
                order = np.roll(['none','fixed','rule','always'],repeat+scenario_index).tolist()
                jobs.extend((repeat,limit,policy) for policy in order)
        for job, (repeat,limit,policy) in enumerate(jobs):
            result = evaluate(perturbed,source.calibration,prices,limit,policy,deadline)
            rows = result.pop('rows')
            accepted = {row['sequence'] for row in rows if row['integrated']}
            result.update(scenario=scenario,repeat=repeat,bad_integrated=len(bad&accepted),bad_total=len(bad),
                          good_integrated=len(good&accepted),good_total=len(good),labels_used_by_algorithm=False)
            with (args.output / f'{scenario}-{job}-{policy}.csv').open('w',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
            report['results'].append(result)
        print(json.dumps({'scenario':scenario,'completed_runs':len(jobs)}),flush=True)
    report.update(status='PASS_EXPERIMENT_EXECUTED',runtime_s=time.monotonic()-begin,
                  max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  backend='opencv-SGBM/LK-cpu, native/NumPy-depth-cpu, OctoMap-cpu',
                  scope='Common optional admission ceilings; measured spending/overruns; not equal whole-pipeline latency',
                  source_sha256={path:digest_file(root/path) for path in [
                      'experiments/openloris_compute_budget.py','src/t265_reborn/verification.py',
                      'src/t265_reborn/depth.py','src/t265_reborn/mapping.py']})
    disk=sum(path.stat().st_size for path in args.output.rglob('*') if path.is_file())
    if disk > 512*1024**2:raise RuntimeError('Recorded output budget exceeded')
    report['output_bytes_before_results'] = disk
    (args.output / 'results.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps({key:report[key] for key in ('status','runtime_s','max_rss_kib')}))


if __name__ == '__main__':main()
