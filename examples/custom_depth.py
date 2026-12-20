"""Replace a module through the SAME public compute(frame)->DepthResult API."""
import cv2
from t265_reborn.sources import SyntheticSource
from t265_reborn.depth import StereoDepth
from t265_reborn.pipeline import run
cv2.setNumThreads(1)
source=SyntheticSource(frames=5)
# Changed matcher settings, same contract: no changes to mapping, verification or GUI.
backend=StereoDepth(source.calibration,block_size=7,disparities=32,max_depth=4)
print(run(source,'private/custom-depth-example',max_frames=5,depth_backend=backend))
