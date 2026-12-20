#!/usr/bin/env python3
"""Bounded R1/R2 pilot; metadata-only policies, held-out textures and a drift challenge."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import time
import cv2
import numpy as np
from t265_reborn.sources import SyntheticSource
from t265_reborn.recording import Recorder,RecordingSource,digest_file
from t265_reborn.pipeline import run

p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);a=p.parse_args()
root=Path(a.output)
if not root.resolve().is_relative_to(Path('private').resolve()):p.error('Use private/')
root.mkdir(parents=True,exist_ok=False,mode=0o700)
config=json.loads(Path('experiments/pilot_config.json').read_text());cv2.setNumThreads(1)
results=[];start=time.monotonic()
for split,seed,kind in [('validation',11,'jumps')]+[('test',s,'jumps') for s in config['test_seeds']]+[('challenge',31,'drift')]:
 n=config['frames']
 errors={i:config['jump_m'] for i in config['jump_frames']} if kind=='jumps' else {i:i*.02 for i in range(n)}
 source=SyntheticSource(frames=n,seed=seed,pose_errors=errors,low_confidence=())
 recording=root/f'{split}-{seed}-recording'
 with Recorder(recording,source.calibration) as recorder:
  for frame in source:recorder.append(frame)
 datahash=digest_file(recording/'manifest.json')
 for mode in ('none','fixed','rule','always'):
  if time.monotonic()-start>110:raise TimeoutError('Pilot 110s budget exhausted')
  output=root/f'{split}-{seed}-{mode}'
  summary=run(RecordingSource(recording),output,policy=mode,max_frames=n,
              max_checks=10000 if mode=='always' else config['inspection_cap'])
  rows=list(csv.DictReader((output/'metrics.csv').open()))
  bad={i for i,error in errors.items() if abs(error)>.1}
  accepted={int(r['sequence']) for r in rows if r['integrated']=='True'}
  good=set(range(n))-bad
  result={**summary,'split':split,'seed':seed,'scenario':kind,'data_hash':datahash,
    'bad_observations':len(bad),'bad_integrated':len(bad&accepted),
    'good_observations':len(good),'good_integrated':len(good&accepted),
    'good_coverage':len(good&accepted)/len(good),
    'check_total_ms':sum(float(r['check_ms']) for r in rows),
    'processing_total_ms':sum(float(r['total_ms']) for r in rows)}
  results.append(result)
report={'config':config,'config_sha256':digest_file('experiments/pilot_config.json'),
 'runtime_s':time.monotonic()-start,'results':results,
 'scope':'Synthetic injection screening; bad_integrated is NOT measured real map or T265 pose accuracy. Inspection caps are not equal wall-time budgets.'}
(root/'results.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
for row in results:print(row['split'],row['seed'],row['policy'],f"bad={row['bad_integrated']}/{row['bad_observations']} good={row['good_integrated']}/{row['good_observations']} checks={row['checks']} median_ms={row['processing_median_ms']:.3f}")
