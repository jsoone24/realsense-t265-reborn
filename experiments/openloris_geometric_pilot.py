#!/usr/bin/env python3
"""Bounded recorded real-scene policy pilot with explicitly synthetic pose faults.

Algorithms receive only the public StereoFrame contract. Independent mocap is
used offline for labels, never for pose correction, depth or policy decisions.
No SDK, wheel input, device reset or camera collection is performed.
"""
import argparse
import csv
from dataclasses import replace
import json
from pathlib import Path
import resource
import sys
import time

import cv2
import numpy as np
from t265_reborn.pipeline import run
from t265_reborn.recording import RecordingSource, digest_file
from t265_reborn.sources import ResizedSource
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from openloris_sdk_bag import transform
from wheel_fusion_metrics import interpolate


class FaultedRecording:
    """Pose-only fault wrapper; no ground truth or error labels in this API."""
    def __init__(self, path, offsets):
        self.source = RecordingSource(path)
        self.calibration = self.source.calibration
        self.offsets = offsets

    def __iter__(self):
        for frame in self.source:
            t = frame.pose.T_world_pose.copy()
            t[0, 3] += self.offsets[frame.sequence]
            yield replace(frame, pose=replace(frame.pose, T_world_pose=t))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--recording', type=Path, required=True)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--firmware-result', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    for path in (args.recording, args.input, args.firmware_result, args.output):
        path.resolve().relative_to(root / 'private')
    cv2.setNumThreads(1)
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    start = time.monotonic()
    deadline = start + 110
    config = json.loads((root / 'experiments/pilot_config.json').read_text())
    frames = list(RecordingSource(args.recording))
    if not 30 <= len(frames) <= 48:raise ValueError('Pilot requires30..48 previously recorded real pairs')
    main_report = json.loads(args.firmware_result.read_text())
    extraction = json.loads((args.input / 'result.json').read_text())
    if digest_file(args.input / 'groundtruth.json') != extraction['artifacts']['groundtruth']:
        raise ValueError('Independent GT artifact integrity mismatch')
    origin = json.loads((args.input / 'raw-input.json').read_text())['raw_origin_ns']
    truth = json.loads((args.input / 'groundtruth.json').read_text())
    if any(row['header']['frame'] != 'gt_map' or row['child'] != 'base_link' for row in truth):
        raise ValueError('Independent mocap base_link GT required')
    gt_times = [(row['header']['stamp_ns'] - origin) * 1e-9 for row in truth]
    gt_matrices = [transform(row) @ np.asarray(main_report['T_base_pose']) for row in truth]
    query = [frame.pose.timestamp_s for frame in frames]
    associated_gt, valid = interpolate(gt_times, gt_matrices, query)
    if not np.all(valid):raise ValueError('All pilot poses need independent GT association')
    # One alignment fixed from the first CLEAN pose; never refit to corrupted
    # trajectories or change algorithm input poses using this transform.
    align = associated_gt[0] @ np.linalg.inv(frames[0].pose.T_world_pose)
    sequences = [frame.sequence for frame in frames]
    scenarios = {'clean': dict.fromkeys(sequences, 0.),
                 'synthetic_jumps': {seq: config['jump_m'] if index in config['jump_frames'] else 0.
                                     for index, seq in enumerate(sequences)},
                 'synthetic_drift': {seq: index * .02 for index, seq in enumerate(sequences)}}
    protocol = {'recorded_pairs': len(frames), 'resize': [424, 400], 'profile': 'edge',
                'policy_settings': {'residual_px': 2., 'fixed_period': 4, 'fixed_phase': 2,
                                    'rule_motion_m': .08, 'rule_confidence_max': 1,
                                    'fixed_rule_check_cap': len(frames) // 4},
                'settings_provenance': 'Unchanged earlier synthetic-validation defaults and phase; no real-scene tuning',
                'pose_error_label_m': .1, 'gt_alignment': 'One first-clean-pose SE3 alignment; no scale/refitting',
                'faults': scenarios, 'fault_origin': 'Explicit host-only synthetic pose perturbations, not native T265 failures',
                'limits': {'seconds': 120, 'memory_bytes': 1073741824, 'new_disk_bytes': 536870912},
                'record_manifest_sha256': digest_file(args.recording / 'manifest.json'),
                'source_config_sha256': digest_file(root / 'experiments/pilot_config.json'),
                'firmware_result_sha256': digest_file(args.firmware_result),
                'groundtruth_sha256': extraction['artifacts']['groundtruth']}
    (args.output / 'protocol.json').write_text(json.dumps(protocol, indent=2) + '\n')
    results = []
    for scenario, offsets in scenarios.items():
        errors = {}
        for frame, gt in zip(frames, associated_gt):
            t = frame.pose.T_world_pose.copy();t[0, 3] += offsets[frame.sequence]
            errors[frame.sequence] = float(np.linalg.norm((align @ t)[:3, 3] - gt[:3, 3]))
        bad = {seq for seq, error in errors.items() if error > .1}
        good = set(sequences) - bad
        for policy in ('none', 'fixed', 'rule', 'always'):
            if time.monotonic() >= deadline:raise TimeoutError('Recorded pilot110s work budget exhausted')
            source = ResizedSource(FaultedRecording(args.recording, offsets), 424, 400)
            output = args.output / (scenario + '-' + policy)
            begin = time.monotonic()
            summary = run(source, output, profile='edge', policy=policy, max_frames=len(frames),
                          max_checks=10000 if policy == 'always' else len(frames) // 4, fixed_phase=2)
            with (output / 'metrics.csv').open() as stream:rows = list(csv.DictReader(stream))
            accepted = {int(row['sequence']) for row in rows if row['integrated'] == 'True'}
            item = {**summary, 'scenario': scenario, 'wall_s': time.monotonic() - begin,
                    'bad_observations': len(bad), 'bad_integrated': len(bad & accepted),
                    'good_observations': len(good), 'good_integrated': len(good & accepted),
                    'rejected_checks': sum(row['decision'] == 'REJECT' for row in rows),
                    'unavailable_checks': sum(row['decision'] == 'UNAVAILABLE' for row in rows),
                    'check_total_ms': sum(float(row['check_ms']) for row in rows),
                    'processing_total_ms': sum(float(row['total_ms']) for row in rows),
                    'observed_gt_error_max_m': max(errors.values()),
                    'labels_used_by_algorithm': False}
            results.append(item)
            print(json.dumps({'scenario': scenario, 'policy': policy,
                'bad': [item['bad_integrated'], len(bad)], 'good': [item['good_integrated'], len(good)],
                'checks': item['checks'], 'unavailable': item['unavailable_checks']}), flush=True)
            if sum(file.stat().st_size for file in args.output.rglob('*') if file.is_file()) > 512 * 1024**2:
                raise RuntimeError('Recorded pilot512MiB new disk budget exceeded')
    report = {'status': 'MEASURED_RECORDED_PILOT', 'protocol': protocol, 'results': results,
              'runtime_s': time.monotonic() - start,
              'max_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
              'backend': 'opencv-sgbm-cpu / opencv-lk-cpu / numpy-reprojection-cpu / octomap-cpu',
              'limitations': ['One6s real scene; injected faults are synthetic, not measured native failure modes',
                              'No depth or occupied-map ground truth; pose-error labels do not measure map correctness',
                              'Check count caps and measured costs are not equal wall-time budgets',
                              'Offline processing; camera/firmware timing, power and generalization not measured']}
    (args.output / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'status': report['status'], 'runtime_s': report['runtime_s'], 'max_rss_kib': report['max_rss_kib']}))


if __name__ == '__main__':main()
