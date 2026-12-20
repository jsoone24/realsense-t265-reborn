#!/usr/bin/env python3
"""Actual live firmware event -> local neutral recording -> CPU processing.

Frames remain on the collector host. This verifies metadata and map resets,
not pose/depth accuracy or sustained simultaneous processing.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import shutil
import time

import cv2
from t265_reborn.sdk import SDKSource
from t265_reborn.sources import ResizedSource
from t265_reborn.recording import Recorder, RecordingSource, digest_file
from t265_reborn.pipeline import run


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    output=args.output.resolve()
    output.relative_to(Path('private').resolve())
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    if shutil.disk_usage(output).free<256*1024*1024:
        raise RuntimeError('At least256MiB free private scratch is required')
    cv2.setNumThreads(1)
    result={'status':'RUNNING','input':'actual-live-t265','scope':'Epoch metadata/map reset; no accuracy claim'}
    frames=[]
    clean_shutdown=False
    try:
        with SDKSource(wait_s=10,queue_size=8,tracking_options={'enable_map_preservation':True}) as source:
            resized=ResizedSource(source,212,200)
            begin=time.monotonic()
            for frame in resized:
                if frame.pose is not None:
                    frames.append(frame)
                if len(frames)>=90 or time.monotonic()-begin>=10:
                    break
            result['capture']={'owned_pairs':len(frames),'observation_seconds':time.monotonic()-begin,
                               'received_counts':dict(source.received_counts),'source_dropped':source.dropped,
                               'discontinuities':list(source.discontinuities),
                               'owned_image_bytes':sum(f.left.nbytes+f.right.nbytes for f in frames)}
        clean_shutdown=True
        epochs=dict(Counter(f.pose.epoch for f in frames))
        record=output/'recording'
        with Recorder(record,resized.calibration) as writer:
            for frame in frames:writer.append(frame)
        del frames
        replay=RecordingSource(record)
        replay_epochs=dict(Counter(f.pose.epoch for f in replay))
        summary=run(RecordingSource(record),output/'processed',profile='edge',max_frames=90)
        with (output/'processed/metrics.csv').open() as stream:
            rows=list(csv.DictReader(stream))
        with (output/'processed/trajectory.csv').open() as stream:
            trajectory=list(csv.DictReader(stream))
        exported_epochs=dict(Counter(int(row['pose_epoch']) for row in trajectory))
        reset_rows=[int(row['sequence']) for row in rows if row['epoch_reset']=='True']
        notifications=[d for d in result['capture']['discontinuities']
                       if d['reason']=='SDK pose relocalization notification']
        result.update(recorded_epochs=epochs,replayed_epochs=replay_epochs,
                      trajectory_export_epochs=exported_epochs,map_reset_sequences=reset_rows,
                      actual_relocalization_notifications=len(notifications),processing=summary,
                      record_manifest_sha256=digest_file(record/'manifest.json'),
                      record_bytes=sum(f.stat().st_size for f in record.iterdir()))
        metadata_equal=epochs==replay_epochs==exported_epochs
        result['checks']={
            'actual_event':'PASS' if notifications else 'NOT_TESTED',
            'metadata_roundtrip':'PASS' if metadata_equal else 'FAIL',
            'record_replay_export_epochs':('PASS' if len(epochs)>=2 and metadata_equal else
                                           'NOT_TESTED' if len(epochs)==1 and metadata_equal else 'FAIL'),
            'map_reset':('PASS' if reset_rows and summary['map_epoch']==max(epochs) else
                         'NOT_TESTED' if len(epochs)==1 and not notifications else 'FAIL'),
            'bounded_capture':'PASS' if result['capture']['owned_pairs']==90 and result['capture']['owned_image_bytes']<=16*1024*1024 else 'FAIL',
            'depth_and_map':'PASS' if summary['mean_valid_fraction']>0 and summary['occupied_cells_exported']>0 else 'FAIL',
        }
        values=result['checks'].values()
        result['status']=('PASS' if all(value=='PASS' for value in values) else
                          'FAIL' if 'FAIL' in values else 'NOT_TESTED')
    except Exception as error:
        result.update(status='FAIL',error=str(error))
    finally:
        result['clean_shutdown']=clean_shutdown
        (output/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
        print('NANO_EPOCH_PIPELINE_RESULT='+json.dumps(result,allow_nan=False),flush=True)
    return 0 if result['status']=='PASS' and clean_shutdown else 2


if __name__=='__main__':raise SystemExit(main())
