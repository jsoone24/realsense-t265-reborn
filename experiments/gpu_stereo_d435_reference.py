#!/usr/bin/env python3
"""Run the unchanged D435 sensor-agreement evaluation with the CUDA census/SGM backend.

The evaluation code, samples, profiles and metrics are exactly those of
experiments/openloris_depth_reference.py; only the depth backend constructor is
replaced by CudaStereo (cuda remap + census/SGM + cuda mask/depth). This is a
different matcher from OpenCV SGBM and is reported as such; no parameter was
tuned against this reference. Sensor agreement only, not absolute accuracy.
"""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'experiments'))
import openloris_depth_reference as reference_eval
from t265_reborn.cuda_stereo import CudaStereo


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--cubin',type=Path,required=True)
    p.add_argument('--paths',type=int,default=8,choices=(4,8))
    a=p.parse_args()
    created=[]
    def factory(calibration,disparities=32,block_size=5,max_depth=8.,lr_check=True):
        stereo=CudaStereo(calibration,a.cubin,'cuda','cuda-sgm','cuda',disparities=disparities,block_size=block_size,
                          max_depth=max_depth,lr_check=lr_check,paths=a.paths)
        stereo.fisheye_fov_degrees=stereo.reference.fisheye_fov_degrees
        created.append(stereo);return stereo
    reference_eval.StereoDepth=factory
    try:
        report=reference_eval.evaluate(a.reference,a.output)
    finally:
        for stereo in created:stereo.close()
    report['backend']=created[0].backend if created else None
    report['device']={k:v for k,v in created[0].info.items() if k!='backend'} if created else None
    report['scope']='CUDA census/SGM backend through the unchanged D435 sensor-agreement evaluation; no absolute truth'
    (a.output/'result.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:report['profiles'][k]['motion_corrected'] for k in report['profiles']}))


if __name__=='__main__':
    main()
