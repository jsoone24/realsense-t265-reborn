#!/usr/bin/env python3
"""Capture bounded neutral records from T265 or import a SDK .bag using the same API."""
import argparse
from pathlib import Path
from t265_reborn.sdk import SDKSource
from t265_reborn.recording import Recorder
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bag');p.add_argument('--output',required=True)
p.add_argument('--frames',type=int,default=60);a=p.parse_args()
if not 1<=a.frames<=1000:p.error('frames must be 1..1000')
if not Path(a.output).resolve().is_relative_to(Path('private').resolve()):p.error('Use private/ for recordings')
with SDKSource(a.bag) as source:
 with Recorder(a.output,source.calibration) as recorder:
  for i,frame in enumerate(source):
   recorder.append(frame)
   if i+1>=a.frames:break
 print({'recorded_frames':len(recorder.entries),'dropped':source.dropped,'callback_max_ms':source.callback_max_ms})
