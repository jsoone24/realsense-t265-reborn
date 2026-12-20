"""Profile tradeoffs on the same pixels at several known plane distances."""
import json
from pathlib import Path
import cv2,numpy as np
from t265_reborn.sources import SyntheticSource
from t265_reborn.depth import StereoDepth
cv2.setNumThreads(1);rows=[]
for z in (.8,1.,2.,4.):
 source=SyntheticSource(frames=10,depth_m=z,seed=31)
 frames=list(source)
 for n in (16,32):
  stereo=StereoDepth(source.calibration,disparities=n)
  results=[stereo.compute(f) for f in frames]
  errors=np.concatenate([np.abs(d.depth[d.valid]-z) for d in results])
  rows.append({'plane_m':z,'disparities':n,'valid_fraction':float(np.mean([d.valid.mean() for d in results])),
    'error_median_m':float(np.median(errors)) if len(errors) else None,
    'error_p95_m':float(np.percentile(errors,95)) if len(errors) else None,
    'processing_median_ms':float(np.median([sum(d.timing_ms.values()) for d in results])),
    'backend':results[0].backend})
Path('private/diagnostics/profile-quality.json').write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps(rows,indent=2))
