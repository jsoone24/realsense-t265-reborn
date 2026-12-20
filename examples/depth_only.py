"""Depth is independently usable without mapping, GUI, ROS or a camera."""
import cv2
import numpy as np
from t265_reborn.sources import SyntheticSource
from t265_reborn.depth import StereoDepth
cv2.setNumThreads(1)
source=SyntheticSource(frames=1)
result=StereoDepth(source.calibration).compute(next(iter(source)))
assert abs(np.nanmedian(result.depth)-2)<.03
print({'backend':result.backend,'median_z_m':float(np.nanmedian(result.depth)),
       'valid_fraction':float(result.valid.mean()),'points':len(result.cloud(stride=4))})
