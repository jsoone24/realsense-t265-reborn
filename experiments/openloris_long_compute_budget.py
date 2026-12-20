#!/usr/bin/env python3
"""Bounded long real-image comparison with complete online processing budgets.

Actual new raw-only firmware poses are immutable inputs. OptiTrack is read
only for offline labels, never passed to depth, policy, verifier or mapper.
This measures algorithm work, not sensor latency or absolute map accuracy.
"""
import argparse
from collections import Counter
import csv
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
from t265_reborn.verification import GeometricVerifier, InspectionPolicy, update_verification_reference

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from openloris_neutral_record import verified_capture
from openloris_sdk_bag import transform
from wheel_fusion_metrics import interpolate


class Frames:
    def __init__(self, calibration, frames):
        self.calibration, self.frames = calibration, frames

    def __iter__(self):
        yield from self.frames


def resized(frame, calibration, size):
    source = ResizedSource(Frames(calibration, [frame]), *size)
    return next(iter(source))


def components(calibration, config, policy='none'):
    low_cal = ResizedSource(Frames(calibration, []), *config['base_size']).calibration
    high_cal = ResizedSource(Frames(calibration, []), *config['extra_depth_size']).calibration
    return (low_cal, high_cal, StereoDepth(low_cal, disparities=config['disparities']),
            StereoDepth(high_cal, disparities=config['disparities']),
            GeometricVerifier(threshold_px=config['residual_threshold_px']),
            InspectionPolicy(policy, period=config['fixed_period'], phase=config['fixed_phase'],
                motion_m=config['rule_motion_m'], confidence=config['rule_confidence_max']),
            OctomapMapper(resolution=config['map_resolution_m'],
                max_points=config['map_max_points'], max_nodes=config['map_max_nodes']))


def pricing(frames, calibration, config):
    low_cal, _, low, high, verifier, selector, mapper = components(calibration, config)
    values = {'complete_base': [], 'extra_depth': [], 'check': []}
    previous = prior_depth = None
    for index, frame in enumerate(frames):
        start = time.perf_counter()
        small = resized(frame, calibration, config['base_size'])
        depth = low.compute(small)
        selector.choose(index, previous, small)
        mapper.integrate(small, depth, low_cal)
        old, old_depth = previous, prior_depth
        previous, prior_depth, _ = update_verification_reference(previous, prior_depth, small, depth, None)
        values['complete_base'].append((time.perf_counter() - start) * 1000)
        start = time.perf_counter()
        high.compute(resized(frame, calibration, config['extra_depth_size']))
        values['extra_depth'].append((time.perf_counter() - start) * 1000)
        if old is not None:
            start = time.perf_counter()
            verifier.check(old, old_depth, small, depth, low_cal)
            values['check'].append((time.perf_counter() - start) * 1000)
    prices = {key: float(np.percentile(samples, config['pricing_percentile'])) * config['pricing_margin']
              for key, samples in values.items()}
    return values, prices


def evaluate(frames, calibration, config, prices, limit_ms, policy, deadline):
    low_cal, high_cal, low, high, verifier, selector, mapper = components(
        calibration, config, 'none' if policy == 'base' else policy)
    rows, spent, previous, prior_depth = [], 0., None, None
    calls, denied = Counter(), Counter()
    stopped = None
    for index, frame in enumerate(frames):
        if time.monotonic() > deadline:
            raise TimeoutError('Frozen long experiment work deadline exhausted')
        # No future mandatory work is assumed free. Stop the suffix once even
        # an estimated complete base observation cannot fit.
        if spent + prices['complete_base'] > limit_ms:
            stopped = 'estimated-complete-base-exceeds-remaining-budget'
            break
        start = time.perf_counter()
        try:
            small = resized(frame, calibration, config['base_size'])
            base_depth = low.compute(small)
            wants_check, why = selector.choose(index, previous, small)
            depth, used_frame, used_cal = base_depth, small, low_cal
            action, check = 'base', None
            requested = 'check' if wants_check else ('extra_depth' if policy != 'base' else None)
            if requested:
                elapsed_so_far = (time.perf_counter() - start) * 1000
                # Reserve a conservative complete-base price for the tail
                # (mapping/reference), charge only actual work once below.
                fits = spent + elapsed_so_far + prices[requested] + prices['complete_base'] <= limit_ms
                if fits:
                    calls[requested] += 1
                    if requested == 'check':
                        check = verifier.check(previous, prior_depth, small, base_depth, low_cal)
                        action = 'check'
                    else:
                        used_frame = resized(frame, calibration, config['extra_depth_size'])
                        depth, used_cal = high.compute(used_frame), high_cal
                        action = 'extra_depth'
                else:
                    denied[requested] += 1
                    why = 'estimated-action-and-tail-exceed-remaining-budget'
            accepted = check is None or check.status == 'PASS'
            mapping = mapper.integrate(used_frame, depth, used_cal, accepted)
            previous, prior_depth, reseeded = update_verification_reference(
                previous, prior_depth, small, base_depth, check)
        finally:
            # Includes resize, base depth, decisions/admission, native optional
            # action, mapping and reference update. Failed work is not free.
            elapsed = (time.perf_counter() - start) * 1000
            spent += elapsed
        rows.append(dict(sequence=frame.sequence, timestamp_s=frame.timestamp_s, action=action,
            decision=check.status if check else 'UNCHECKED', reason=check.reason if check else why,
            integrated=bool(mapping['integrated']), map_reason=mapping['reason'],
            residual_median_px=check.median_px if check else None,
            tracks=check.tracks if check else None, reference_reseeded=reseeded,
            valid_fraction=float(depth.valid.mean()), total_processing_ms=elapsed,
            cumulative_processing_ms=spent))
        if spent > limit_ms:
            stopped = 'measured-native-work-overran-budget'
            break
    return dict(policy=policy, possible_frames=len(frames), processed_frames=len(rows),
        budget_dropped_frames=len(frames)-len(rows), stop_reason=stopped,
        processing_limit_ms=limit_ms, processing_spent_ms=spent,
        measured_overrun_ms=max(0., spent-limit_ms), budget_valid=spent<=limit_ms,
        executed=dict(calls), denied=dict(denied), reference_reseeds=sum(r['reference_reseeded'] for r in rows),
        decisions=dict(Counter(r['decision'] for r in rows)),
        map_exclusions=dict(Counter(r['map_reason'] for r in rows if not r['integrated'])),
        mean_valid_fraction=float(np.mean([r['valid_fraction'] for r in rows])) if rows else None,
        occupied_cells=len(mapper.occupied()), rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('recording', 'input', 'firmware-result', 'output'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    for path in (args.recording, args.input, args.firmware_result, args.output):
        path.resolve().relative_to(root / 'private')
    config_path = root / 'experiments/openloris_long_budget_config.json'
    config = json.loads(config_path.read_text())
    cv2.setNumThreads(1)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    start = time.monotonic()
    deadline = start + config['work_deadline_seconds']
    report = dict(status='IN_PROGRESS', config=config, config_sha256=digest_file(config_path), results=[])
    def checkpoint():
        (args.output/'results.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    checkpoint()
    try:
        main_report, expected, _, case_path = verified_capture(args.input, args.firmware_result, 'raw-1')
        conversion = json.loads((args.recording/'conversion-result.json').read_text())
        if (conversion['status'] != 'PASS_NEUTRAL_RECORDING' or conversion['firmware_case'] != 'raw-1'
                or conversion['frame_step'] != config['frame_step']
                or conversion['firmware_result_sha256'] != digest_file(args.firmware_result)
                or conversion['firmware_case_sha256'] != digest_file(case_path)
                or conversion['record_manifest_sha256'] != digest_file(args.recording/'manifest.json')
                or conversion['raw_input_bag_sha256'] != expected['bag_sha256']
                or conversion['groundtruth_read_by_converter'] or conversion['wheel_pose_read_by_converter']):
            raise ValueError('Exact independently verified public input/new raw-only firmware recording required')
        source = RecordingSource(args.recording)
        frames = list(source)
        if (len(frames) < 120 or frames[-1].timestamp_s-frames[0].timestamp_s < config['minimum_span_s']
                or len(frames) != conversion['pairs']
                or any(f.pose is None for f in frames)
                or any(b.timestamp_s<=a.timestamp_s for a,b in zip(frames,frames[1:]))):
            raise ValueError('Strict confident long natural recording required')
        extraction = json.loads((args.input/'result.json').read_text())
        gt_path = args.input/'groundtruth.json'
        if digest_file(gt_path) != extraction['artifacts']['groundtruth']:
            raise ValueError('Independent GT integrity mismatch')
        truth = json.loads(gt_path.read_text())
        if any(row['header']['frame']!='gt_map' or row['child']!='base_link' for row in truth):
            raise ValueError('Independent Office OptiTrack base_link required')
        gt_times = [(row['header']['stamp_ns']-expected['raw_origin_ns'])*1e-9 for row in truth]
        gt_matrices = [transform(row) @ np.asarray(main_report['T_base_pose']) for row in truth]
        gt, valid = interpolate(gt_times, gt_matrices, [f.pose.timestamp_s for f in frames],
                                max_gap=config['max_gt_gap_s'])
        if not valid[0]:
            raise ValueError('First-clean-pose alignment requires a valid independent GT bracket')
        align = gt[0] @ np.linalg.inv(frames[0].pose.T_world_pose)
        errors = {f.sequence:(float(np.linalg.norm((align@f.pose.T_world_pose)[:3,3]-g[:3,3])) if v else None)
                  for f,g,v in zip(frames,gt,valid)}
        validation_count = config['validation_pairs']
        values, prices = pricing(frames[:validation_count], source.calibration, config)
        test = frames[validation_count:]
        labelled = {f.sequence for f in test if errors[f.sequence] is not None}
        bad = {f.sequence for f in test if f.sequence in labelled and errors[f.sequence]>config['pose_error_label_m']}
        good = labelled-bad
        unlabelled = {f.sequence for f in test}-labelled
        ceilings = [len(test)*prices['complete_base']*factor for factor in config['budget_base_multipliers']]
        report.update(sequence=extraction['sequence'],recorded_pairs=len(frames),
            selected_span_s=frames[-1].timestamp_s-frames[0].timestamp_s,
            validation_pairs=validation_count,test_pairs=len(test),
            test_span_s=test[-1].timestamp_s-test[0].timestamp_s,
            bad_position_labels=len(bad),good_position_labels=len(good),
            unavailable_position_labels=len(unlabelled),all_association_valid=int(valid.sum()),
            gt_missing_label='Preserve all algorithm observations; invalid GT bracket means no offline label, not good/bad',
            cost_samples_ms=values,estimated_action_ms=prices,processing_ceilings_ms=ceilings,
            gt_alignment='First CLEAN pose SE3 fixed once; no scale/refit',
            label_scope='Position>0.1m only; not rotation/depth/map truth or a causal fault label',
            labels_used_by_algorithm=False,pose_perturbation=False,
            setup_hash_decode_gt_pricing_s=time.monotonic()-start,
            calibration_hash=source.calibration.digest,record_manifest_sha256=digest_file(args.recording/'manifest.json'),
            physical_capture_sha256=digest_file(args.firmware_result),firmware_case_sha256=digest_file(case_path),
            groundtruth_sha256=digest_file(gt_path),raw_input_bag_sha256=expected['bag_sha256'])
        checkpoint()
        for repeat in range(config['repeats']):
            for ceiling_index, limit in enumerate(ceilings):
                order = np.roll(['base','none','fixed','rule','always'], repeat+ceiling_index).tolist()
                for policy in order:
                    result = evaluate(test, source.calibration, config, prices, limit, policy, deadline)
                    rows = result.pop('rows')
                    accepted = {r['sequence'] for r in rows if r['integrated']}
                    processed = {r['sequence'] for r in rows}
                    result.update(repeat=repeat,ceiling_index=ceiling_index,
                        bad_integrated=len(accepted&bad),good_integrated=len(accepted&good),
                        bad_processed=len(processed&bad),good_processed=len(processed&good),
                        unlabelled_processed=len(processed&unlabelled),unlabelled_integrated=len(accepted&unlabelled),
                        unlabelled_budget_dropped=len(unlabelled-processed),
                        good_budget_dropped=len(good-processed),bad_budget_dropped=len(bad-processed),
                        first_test_stamp_s=test[0].timestamp_s,
                        last_processed_stamp_s=rows[-1]['timestamp_s'] if rows else None)
                    for row in rows:
                        row['offline_position_error_m']=errors[row['sequence']]
                        row['offline_bad_position_label']=(row['sequence'] in bad) if row['sequence'] in labelled else None
                    if rows:
                        with (args.output/f'r{repeat}-c{ceiling_index}-{policy}.csv').open('w',newline='') as stream:
                            writer=csv.DictWriter(stream,fieldnames=rows[0])
                            writer.writeheader();writer.writerows(rows)
                    report['results'].append(result)
                    checkpoint()
                    print(json.dumps(dict(repeat=repeat,ceiling=ceiling_index,policy=policy,
                        processed=result['processed_frames'],bad_good=[result['bad_integrated'],result['good_integrated']],
                        checks=result['executed'].get('check',0),overrun_ms=result['measured_overrun_ms'])),flush=True)
        disk=sum(p.stat().st_size for p in args.output.rglob('*') if p.is_file())
        if disk>config['output_bytes']:
            raise RuntimeError('Long comparison new-output budget exceeded')
        report.update(status='MEASURED_LONG_COMPLETE_PROCESSING_BUDGETS', output_bytes_before_final=disk,
            camera_initialized=False,firmware_initialized=False,new_download_bytes=0,
            backend='WSL OpenCV SGBM/LK CPU, native/NumPy geometry CPU, OctoMap CPU',
            scope='Equal inclusive online processing ceilings; preprocessing/hash/load/GT/pricing/export excluded and measured separately. Native calls nonpreemptive; any actual overrun invalidates that cost arm. Not sensor latency, power, absolute map accuracy, or equal consumed milliseconds.',
            source_sha256={p:digest_file(root/p) for p in ('experiments/openloris_long_compute_budget.py',
                'tools/openloris_neutral_record.py','src/t265_reborn/depth.py',
                'src/t265_reborn/verification.py','src/t265_reborn/mapping.py','src/t265_reborn/sources.py')})
    except BaseException as exc:
        report.update(status='FAIL',error_type=type(exc).__name__,error=str(exc))
        raise
    finally:
        report.update(runtime_s=time.monotonic()-start,max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        checkpoint()


if __name__ == '__main__':
    main()
