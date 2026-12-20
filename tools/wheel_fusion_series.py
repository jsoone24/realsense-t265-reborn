#!/usr/bin/env python3
"""Evaluate four saved physical firmware arms with the frozen pilot criteria.

All paths and outputs stay private. This cannot turn host playback or USB API
success into wheel fusion success, and it never changes the effect threshold.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from t265_wheel_loopback import evaluate_cases


def combine(root, manifest, output):
    source = Path(manifest['input']).resolve(); source.relative_to(root / 'private/public-datasets')
    expected = json.loads((source / 'raw-input.json').read_text())
    assert expected['status'] == 'PASS_HOST_RAW_CONVERSION' and expected['recorded_pose_profiles'] == 0
    result = {'status': 'NOT_ESTABLISHED', 'scope': 'Saved newly generated physical firmware poses; actual encoder comparison',
              'bag_sha256': expected['bag_sha256'], 'cases': [], 'trial_evidence': [], 'invalid_trials': manifest.get('invalid_trials', [])}
    native = output / 'native'; native.mkdir(mode=0o700)
    common = None
    seen = set()
    for item in manifest['trials']:
        evidence_path, artifact = Path(item['evidence']).resolve(), Path(item['artifacts']).resolve()
        for path in (evidence_path, artifact): path.relative_to(root / 'private/nano-wheel')
        evidence = json.loads(evidence_path.read_text()); data = json.loads((artifact / 'result.json').read_text())
        if evidence['status'] != 'CAPTURED_ARM_REAL_FW' or data['status'] != 'CAPTURED_ARM':
            raise ValueError('Invalid arm; preserve it but do not score it')
        if not (data['calibration_restored'] and data['tracking_options_restored'] and not data['cleanup_errors']
                and data['normal_runtime_reset_count'] == 1 and evidence['measurements'][1]['independent_restoration_readback']):
            raise ValueError('Cleanup/recovery gate failed')
        if data['comparison_kind'] != 'actual_encoder' or data['recorded_pose_forwarded']:
            raise ValueError('Actual encoder and new firmware poses required')
        keys = ('bag_sha256', 'camera_identity_sha256', 'wheel_config_sha256', 'wheel_variance', 'T_base_pose', 'tracking_options_during_capture')
        identity = {key: data[key] for key in keys}
        identity['sdk_archive_sha256'] = evidence['sdk_archive_sha256']
        identity['source_sha256'] = evidence['source_sha256']
        if identity['bag_sha256'] != expected['bag_sha256']: raise ValueError('Different source input')
        if common is None: common = identity
        elif common != identity: raise ValueError('Arms used different hardware/input/calibration/configuration/code')
        if len(data['cases']) != 1: raise ValueError('One isolated arm expected')
        case = data['cases'][0]; label = case['label']
        if label not in ('raw-1', 'wheel-1', 'raw-2', 'wheel-2') or label in seen: raise ValueError('Four distinct fixed arm labels required')
        seen.add(label)
        if case['status'] != 'PASS_CAPTURE' or not case['raw_echo_matches'] or case['errors']:
            raise ValueError('Physical raw count/hash/time/transport gate failed')
        shutil.copyfile(artifact / (label + '.json'), native / (label + '.json'))
        result['cases'].append(case)
        result['trial_evidence'].append(str(evidence_path.relative_to(root)))
    if seen != {'raw-1', 'wheel-1', 'raw-2', 'wheel-2'}: raise ValueError('Two repeats per arm required')
    truth = json.loads((source / 'groundtruth.json').read_text())
    events = json.loads((source / 'events.json').read_text())
    raw_end = max((event['timestamp_ns'] - expected['raw_origin_ns']) * 1e-9 for event in events)
    if raw_end < 30: raise ValueError('Long-series raw span must be at least30s')
    evaluation = evaluate_cases(native, result, truth, expected['raw_origin_ns'], common['T_base_pose'], raw_end)
    result.update(status='EVALUATED_VALID_COMPARISON', evaluation=evaluation, raw_span_s=raw_end,
                  wheel_variance=common['wheel_variance'], effect_gate_unchanged=True,
                  classification='PASS' if evaluation['firmware_wheel_effect'] == 'PASS_REPEAT_PILOT' else 'NOT_ESTABLISHED')
    # Even a passed influence gate is distinct from repeated GT improvement.
    scores = evaluation['gt_metrics']
    result['paired_ate_improvement'] = [scores['wheel-'+str(i)]['ate_rmse_m'] < scores['raw-'+str(i)]['ate_rmse_m'] for i in (1, 2)]
    result['paired_rpe_translation_improvement'] = [scores['wheel-'+str(i)]['rpe_translation_rmse_m'] < scores['raw-'+str(i)]['rpe_translation_rmse_m'] for i in (1, 2)]
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest', type=Path, required=True); p.add_argument('--output', type=Path, required=True)
    args = p.parse_args(); root = Path(__file__).resolve().parents[1]
    for path in (args.manifest, args.output): path.resolve().relative_to(root / 'private/nano-wheel')
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    try: result = combine(root, json.loads(args.manifest.read_text()), args.output)
    except (ValueError, KeyError, AssertionError, OSError) as error:
        result = {'status': 'INVALID_COMPARISON', 'classification': 'NOT_ESTABLISHED', 'reason': str(error)}
    (args.output / 'result.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps({key: result[key] for key in ('status', 'classification') if key in result}), flush=True)
    return 0 if result['status'] == 'EVALUATED_VALID_COMPARISON' else 2


if __name__ == '__main__': raise SystemExit(main())
