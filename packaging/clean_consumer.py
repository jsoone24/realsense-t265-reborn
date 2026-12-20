"""Isolated consumer: -I -S deliberately ignores editable .pth files."""
from pathlib import Path
import argparse
import json
import sys

parser=argparse.ArgumentParser()
parser.add_argument("--runtime", required=True)
parser.add_argument("--dependency-site", required=True)
args=parser.parse_args()
runtime=Path(args.runtime).resolve()
dependency=Path(args.dependency_site).resolve()
sys.path[:0]=[str(runtime),str(dependency)]
import numpy as np
import cv2
cv2.setNumThreads(1)
import t265_reborn
from t265_reborn import _native
from t265_reborn.sources import SyntheticSource
from t265_reborn.depth import StereoDepth
from t265_reborn.mapping import OctomapMapper
from t265_reborn.recording import Recorder, RecordingSource

modules=[t265_reborn,_native,sys.modules[StereoDepth.__module__],sys.modules[OctomapMapper.__module__]]
paths={module.__name__:str(Path(module.__file__).resolve()) for module in modules}
assert all(Path(path).is_relative_to(runtime) for path in paths.values()), paths
assert "pyrealsense2" not in sys.modules
source=SyntheticSource(frames=3)
depth=StereoDepth(source.calibration)
mapper=OctomapMapper(max_points=128, max_nodes=20000)
record=Path.cwd()/"recorded"
medians=[]
with Recorder(record,source.calibration) as writer:
    for frame in source:
        output=depth.compute(frame)
        medians.append(float(np.nanmedian(output.depth)))
        assert abs(medians[-1]-2.) < .03
        result=mapper.integrate(frame,output,source.calibration)
        assert result["integrated"], result
        writer.append(frame)
replayed=list(RecordingSource(record))
assert len(replayed)==3
occupied=len(mapper.occupied())
assert occupied > 0
maps=Path("/proc/self/maps").read_text()
assert "librealsense" not in maps and "pyrealsense2" not in maps
assert not any("build/native" in x or "/src/t265_reborn/" in x for x in paths.values())
result={"status":"PASS_ISOLATED_CONSUMER","module_paths":paths,
        "python":sys.version.split()[0],"numpy":np.__version__,"opencv":cv2.__version__,
        "native_version":_native.__version__,"depth_backend":output.backend,
        "mapping_backend":mapper.backend,"frames":len(replayed),"depth_medians_m":medians,
        "occupied_cells":occupied,"sdk_module_loaded":False,"sdk_library_mapped":False,
        "pth_files_processed":False,"sensor_opened":False}
print(json.dumps(result,indent=2))
