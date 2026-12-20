#!/usr/bin/env python3
"""Current public depth/map/recording path on cached raw with new firmware pose.

No physical sensor, wheel input, calibration write, firmware reset or GT read.
Reuse the strict raw replay gate and the public Recorder/RecordingSource/run API.
"""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import resource
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
from openloris_raw_depth_replay import capture, digest_file
from t265_reborn.model import Calibration, Pose
from t265_reborn.pipeline import run
from t265_reborn.recording import Recorder, RecordingSource
from t265_reborn.sources import ResizedSource


def benchmark(source, metadata, output, recording=None, manifest_sha256=None):
    if not output.resolve().is_relative_to(ROOT / 'private'):
        raise ValueError('A fresh private result directory is required')
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = {'status': 'EXECUTING', 'physical_camera_opened': False,
              'wheel_or_gt_input': False, 'firmware_reset': False,
              'profiles': {}, 'repeats': 3, 'map_policy': 'none',
              'rss_scope': 'Whole Python process high-water; includes the selected input mode, retained frames and both profiles, not per-profile savings'}
    start = time.monotonic()
    try:
        data = json.loads(metadata.read_text())
        if (data['schema'] != 1 or data['pose_origin'] != 'new-physical-firmware-raw-only'
                or data['firmware_pose_clocks_strict'] is not True):
            raise ValueError('Verified independent raw-only firmware pose metadata required')
        cal = Calibration(**data['calibration'])
        if recording is None:
            _, frames, proof = capture(source, data['selection'])
            if proof['bag_sha256'] != data['bag_sha256']:
                raise ValueError('Cached public bag differs from qualified firmware input')
            result['input_mode'] = 'strict-raw-SDK-capture'
        else:
            if manifest_sha256 is None or digest_file(recording/'manifest.json') != manifest_sha256:
                raise ValueError('Predeclared neutral manifest digest required')
            source_recording = RecordingSource(recording)
            if source_recording.calibration.digest != cal.digest:
                raise ValueError('Neutral input calibration differs from firmware snapshot')
            frames = list(source_recording)
            expected = {row['left']['frame_number']:row for row in data['selection']['samples']}
            if len(frames) != data['associated_frames']:
                raise ValueError('Neutral input pair count differs')
            for frame in frames:
                row = expected[frame.sequence]
                for eye, pixels in (('left',frame.left),('right',frame.right)):
                    if hashlib.sha256(pixels.tobytes()).hexdigest() != row[eye]['sha256']:
                        raise ValueError('Neutral source image differs: '+eye)
            proof = {'input_manifest_sha256':manifest_sha256, 'selected_pairs':len(frames),
                     'selected_pixels_verified':True, 'raw_source_bag_sha256':data['bag_sha256'],
                     'sdk_opened_in_this_execution':False}
            result['input_mode'] = 'hash-verified-neutral-recording'
        frames_by_sequence = {frame.sequence: frame for frame in frames}
        selected = []
        ages = []
        for row in data['associations']:
            frame = frames_by_sequence[row['sequence']]
            if abs(frame.timestamp_s - row['timestamp_s']) > 1e-9 or frame.timestamp_s < .75:
                raise ValueError('Association/image relative clock differs')
            pose = Pose(**row['pose'])
            if recording is not None and (frame.pose is None or frame.pose.as_dict() != pose.as_dict()):
                raise ValueError('Neutral firmware pose differs')
            age = abs(pose.timestamp_s - frame.timestamp_s)
            if age > .015 or pose.confidence < 2:
                raise ValueError('Predeclared confident15ms association gate failed')
            selected.append(replace(frame, clock=pose.clock, calibration_hash=cal.digest,
                                    pose=pose, provenance='Cached OpenLORIS raw and prior new raw-only physical firmware pose; no GT'))
            ages.append(age)
        if len(selected) < 30 or len(selected) != data['associated_frames']:
            raise ValueError('At least30 predeclared associated pairs required')
        input_digest = hashlib.sha256()
        for frame in selected:
            input_digest.update(frame.left.tobytes()); input_digest.update(frame.right.tobytes())
            input_digest.update(json.dumps({'sequence':frame.sequence,'time':frame.timestamp_s,
                                             'pose':frame.pose.as_dict()}, sort_keys=True).encode())
        record = output / 'neutral-input'
        with Recorder(record, cal) as writer:
            for frame in selected:
                writer.append(frame)
        replayed = list(RecordingSource(record))
        if len(replayed) != len(selected):
            raise ValueError('Neutral replay count differs')
        for before, after in zip(selected, replayed):
            if (before.sequence != after.sequence or before.timestamp_s != after.timestamp_s
                    or not np.array_equal(before.left, after.left)
                    or not np.array_equal(before.right, after.right)
                    or before.pose.as_dict() != after.pose.as_dict()):
                raise ValueError('Neutral owned image/pose replay differs')
        result.update(capture=proof, frames=len(selected), calibration_hash=cal.digest,
                      metadata_sha256=digest_file(metadata), input_sha256=input_digest.hexdigest(),
                      record_manifest_sha256=digest_file(record/'manifest.json'),
                      firmware_case_sha256=data['firmware_case_sha256'],
                      pose_association_max_age_s=max(ages), neutral_replay_exact=True)
        for width, height in ((212, 200), (424, 400)):
            rows = []
            for repetition in range(3):
                target = output / (str(width)+'x'+str(height)+'-'+str(repetition))
                summary = run(ResizedSource(RecordingSource(record), width, height), target,
                              profile='edge', policy='none', max_frames=len(selected), html=False)
                if summary['frames'] != len(selected) or summary['integrated_frames'] < 1:
                    raise ValueError('Current public pipeline did not integrate the required recording')
                depth = np.load(target/'last-depth.npz')
                if not np.isclose(depth['K'][0, 0], height/2, atol=1e-9, rtol=0):
                    raise ValueError('Current centered90degree forward view was not used')
                occupied = np.loadtxt(target/'occupied.xyz').reshape(-1, 3)
                occupied = occupied[np.lexsort((occupied[:,2], occupied[:,1], occupied[:,0]))]
                rows.append({**summary, 'last_depth_sha256':hashlib.sha256(depth['depth'].tobytes()).hexdigest(),
                             'last_valid_sha256':hashlib.sha256(depth['valid'].tobytes()).hexdigest(),
                             'sorted_exported_map_sha256':hashlib.sha256(occupied.astype('<f8').tobytes()).hexdigest(),
                             'trajectory_sha256':digest_file(target/'trajectory.csv'),
                             'whole_process_high_water_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
            result['profiles'][str(width)+'x'+str(height)] = rows
        result.update(status='PASS_CURRENT_RECORDED_PIPELINE', numpy=np.__version__, opencv=cv2.__version__,
                      elapsed_s=time.monotonic()-start,
                      whole_process_high_water_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      source_sha256={str(p.relative_to(ROOT)):digest_file(p) for p in
                                     [ROOT/'experiments/openloris_pipeline_replay.py', ROOT/'experiments/openloris_raw_depth_replay.py',
                                      ROOT/'experiments/openloris_depth_reference.py', *sorted((ROOT/'src/t265_reborn').glob('*.py'))]})
        size=sum(p.stat().st_size for p in output.rglob('*') if p.is_file())
        result['output_bytes_before_terminal_result']=size
        if size > 64*1024*1024:
            raise ValueError('64MiB private output limit exceeded')
    except Exception as error:
        result.update(status='FAIL_CURRENT_RECORDED_PIPELINE', error=repr(error),
                      elapsed_s=time.monotonic()-start)
    (output/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    inputs = p.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--input',type=Path)
    inputs.add_argument('--recording',type=Path)
    p.add_argument('--record-manifest-sha256')
    p.add_argument('--metadata',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    cv2.setNumThreads(1)
    result=benchmark(a.input,a.metadata,a.output,a.recording,a.record_manifest_sha256)
    print(json.dumps(result))
    return 0 if result['status']=='PASS_CURRENT_RECORDED_PIPELINE' else 1


if __name__=='__main__':
    raise SystemExit(main())
