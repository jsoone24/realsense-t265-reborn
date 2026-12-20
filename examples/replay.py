#!/usr/bin/env python3
"""Examples: synthetic or a sensor-neutral recording; no camera/SDK/ROS required."""
import argparse
import json
from pathlib import Path
import cv2
from t265_reborn.pipeline import run
from t265_reborn.sources import SyntheticSource, ResizedSource
from t265_reborn.recording import Recorder,RecordingSource
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--recording');p.add_argument('--write-recording')
p.add_argument('--output',required=True);p.add_argument('--frames',type=int,default=30)
p.add_argument('--profile',choices=['desktop','edge','edge-narrow'],default='desktop')
p.add_argument('--policy',choices=['none','fixed','rule','always'],default='none')
p.add_argument('--resize',nargs=2,type=int,metavar=('WIDTH','HEIGHT'),help='Explicit area downsampling; reduces image detail')
p.add_argument('--html',action='store_true');a=p.parse_args()
if not 1<=a.frames<=1000:p.error('frames must be 1..1000')
for value in (a.output,a.write_recording):
 if value and not Path(value).resolve().is_relative_to(Path('private').resolve()):p.error('Output must be under private/')
cv2.setNumThreads(1)
source=RecordingSource(a.recording) if a.recording else SyntheticSource(frames=a.frames)
if a.resize:source=ResizedSource(source,*a.resize)
if a.write_recording:
 with Recorder(a.write_recording,source.calibration) as recorder:
  for i,frame in enumerate(source):
   recorder.append(frame)
   if i+1>=a.frames:break
 source=RecordingSource(a.write_recording)
print(json.dumps(run(source,a.output,a.profile,a.policy,a.frames,a.html),indent=2))
