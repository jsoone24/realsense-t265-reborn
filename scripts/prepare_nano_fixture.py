#!/usr/bin/env python3
"""Export the SAME neutral synthetic recording to bounded PGM for the stock Nano C++ ABI."""
import hashlib
import json
from pathlib import Path
import cv2
from t265_reborn.recording import RecordingSource,digest_file
source=RecordingSource('private/synthetic-pilot')
path=Path('private/nano-fixture');path.mkdir(exist_ok=False,mode=0o700)
files=[]
for index,frame in enumerate(source):
 for side in ('left','right'):
  p=path/f'{index:06d}-{side}.pgm'
  if not cv2.imwrite(str(p),getattr(frame,side)):raise RuntimeError('PGM write failed')
  files.append({'path':p.name,'sha256':digest_file(p),'pixel_sha256':hashlib.sha256(getattr(frame,side).tobytes()).hexdigest()})
 if index>=29:break
manifest={'schema':1,'source_manifest_sha256':digest_file('private/synthetic-pilot/manifest.json'),
 'calibration_hash':source.calibration.digest,'frames':index+1,'files':files,'provenance':'synthetic-plane-v1:seed=7'}
(path/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print({'frames':index+1,'bytes':sum(p.stat().st_size for p in path.iterdir()),'manifest_sha256':digest_file(path/'manifest.json')})
