"""Numerical and transfer-inclusive pilot; CUDA only converts existing disparity."""
import argparse,json,time
from pathlib import Path
import cv2,numpy as np
import _native
from t265_reborn.cuda_depth import CudaDepth
from t265_reborn.depth import StereoDepth
from t265_reborn.recording import RecordingSource
from t265_reborn.pipeline import run
p=argparse.ArgumentParser(description=__doc__);p.add_argument('cubin');p.add_argument('recording');p.add_argument('output');a=p.parse_args()
cv2.setNumThreads(1)
results=[]
with CudaDepth(a.cubin) as gpu:
 for shape in [(128,192),(800,848)]:
  d=np.random.default_rng(2026).uniform(-2,64,shape).astype(np.float32)
  d.flat[:6]=[np.nan,np.inf,-np.inf,0,2,4]
  cpu=[];cuda=[];stages=[];maximum=0.
  for repeat in range(35):
   begin=time.perf_counter();reference=_native.depth_from_disparity(d,160.,.1,2.,8.)
   elapsed=(time.perf_counter()-begin)*1000
   actual=gpu(d,160.,.1,2.,8.)
   np.testing.assert_array_equal(np.isnan(reference),np.isnan(actual))
   np.testing.assert_allclose(actual,reference,rtol=2e-6,atol=1e-6,equal_nan=True)
   maximum=max(maximum,float(np.nanmax(np.abs(reference-actual))))
   if repeat>=5:cpu.append(elapsed);cuda.append(gpu.last_timing_ms['total']);stages.append(gpu.last_timing_ms.copy())
  results.append({'shape':shape,'measured_repeats':30,'cpu_median_ms':float(np.median(cpu)),
    'gpu_copy_inclusive_median_ms':float(np.median(cuda)),'gpu_p95_ms':float(np.percentile(cuda,95)),
    'stage_medians_ms':{k:float(np.median([x[k] for x in stages])) for k in stages[0]},'max_abs_z_error_m':maximum})
 source=RecordingSource(a.recording)
 summary=run(source,a.output,profile='edge',max_frames=30,depth_backend=StereoDepth(source.calibration,depth_converter=gpu))
 report={'status':'PASS_GPU_GEOMETRY_ONLY','runtime':gpu.info,'cases':results,'pipeline':summary,
         'limits':'Stereo, validation masks and OctoMap stay on CPU. No CUDA runtime upgrade or power saving claim.'}
 Path(a.output,'cuda-results.json').write_text(json.dumps(report,indent=2)+'\n')
 print('CUDA_DEPTH_RESULT='+json.dumps(report),flush=True)
print('REBORN_NANO_GPU_GEOMETRY_PASS',flush=True)
