# ADR-003: small processing modules and bounded reuse

2026-10-02. Sensor-neutral execution on WSL and actual Nano verified; live T265 remains blocked.

Reuse OpenCV 4.10 StereoSGBM, fisheye rectification, Shi-Tomasi and pyramidal LK;
OctoMap 1.9.7 probability/ray integration; Plotly 5.24.1 offline HTML rendering.
This meets the first record/replay/depth/map use case without a new SLAM engine
or a heavyweight GUI dependency. OctoMap consumes externally supplied poses:
it does not optimize trajectories or implement loop closure corrections.

C++ geometry headers are independently usable and exposed through a small
pybind11 module. Python owns orchestration, time/calibration contracts and
recordings. Arrays copied from SDK callbacks have an explicit owner. The live
pose channel and finite stereo queues are independent of depth/GUI processing.
Playback uses bounded backpressure. A bounded 64-item pairing FIFO handles
per-stream SDK arrival order; a single latest-frame slot lost 4 of 12 pairs in
an actual regression, so it was replaced. Replay is checked for all 12 pairs.

Depth is rectified left-camera Z in metres. Invalid/occluded/range-exceeded
pixels are NaN with a separate validity mask. Calibration SHA, timestamp clock,
sequence, pose epoch and transform directions survive the neutral recording.
Pose confidence stays categorical. Missing/stale poses skip mapping; resets
create a new map. Unsignalled firmware pose jumps cannot reliably be identified
from SDK confidence alone and remain a live integration limitation.

Maps cap incoming points at 4096 and reset if an insertion exceeds the configured
node count. This bounds retained state but permits one insertion's transient
allocation. Reset is explicit in metrics, not a claim of continuous full-room
mapping. The default edge profile retains32 disparities and reduces map samples/capacity
and voxel detail. A16-disparity candidate failed close-range quality and remains
explicitly experimental; these costs are separated from implementation efficiency.

HTML is a local snapshot with interactive rotation/zoom and timing/decision
hover labels. The pose trail, last image/depth/mask and occupied cells are
exported without a server or CDN. Rendering and file size are measured outside
core processing. This is not a real-time remote GUI or a restored Viewer display.

Actual review found a discontinuity recovery defect: always-check could keep
comparing against an old pose epoch and reject every new observation. The
pipeline now clears that reference on an explicit epoch/domain change and the
mapper starts a new local map. Missing-pose startup does not establish a bad
reference. The recovery regression verifies both transitions. Neutral stereo
records preserve their attached metadata, but are not a lossless high-rate
pose/IMU event recorder; the retained SDK bag path serves that purpose.

An optional CUDA Driver API converter implements only the same public Z-depth
equation. Real Nano/RTX comparisons include transfers and preserve invalid masks.
It is slower at the small default resolution, so CPU remains the default.
