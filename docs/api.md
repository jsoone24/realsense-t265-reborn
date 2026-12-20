# Public API and execution contracts

The Python package is `t265_reborn`; the C++17 header is `include/t265_reborn/geometry.hpp`. Importing data models or recordings does not initialize USB, ROS or CUDA. The optional SDK module loads pyrealsense2 only when entering `SDKSource`.

Use `SDKSource` as a context manager. Its native `device`, `context` and `playback`
handles are released at close; owned stereo arrays, calibration and counters remain
usable afterward. Native callbacks use weak ownership to avoid retaining the source
until interpreter shutdown. [Lifetime regression](adr-006-sdk-callback-lifetime.md).

Each SDKSource instance owns one session/entry attempt. After entry or close,
including failed entry, create a new instance for the next session. Re-entering
raises before another SDK import/native context. Close is idempotent and retains
owned values/counters. Native SDK sensor start/stop remains available.
[Session regression](adr-016-sdk-source-session-entry.md).

`SDKSource(tracking_options={'enable_map_preservation': True})` configures live
T265 tracking before opening the sensor. Allowed names are `enable_mapping`,
`enable_relocalization`, `enable_pose_jumping`, `enable_map_preservation` and
`enable_dynamic_calibration`; values must be Boolean. Playback rejects these
settings. Unsupported/read-only settings fail before streaming, and partial
configuration rolls back during cleanup. Close restores the original host option
values after stopping/closing sensors. Map preservation intentionally retains the
firmware's learned map across stop/start; restoring the host flag does not undo
that learned map. This API performs no map import, persistent calibration write
or firmware update.

`sdk.configure_tracking_options(rs, sensor, values, rollback)` and
`restore_tracking_options(rollback)` expose this same dependency ordering for
advanced closed-sensor workflows. Enabling mapping comes first and disabling
it comes last. Unchanged flags cause no native write; rollback is registered
before each setter and runs in reverse order. A dependent getter can become
unavailable after mapping is disabled; report that state without inventing a
readback value.

## Minimal independent use

```python
from t265_reborn.sources import SyntheticSource
from t265_reborn.depth import StereoDepth
from t265_reborn.mapping import OctomapMapper

source = SyntheticSource(frames=3)
stereo = StereoDepth(source.calibration)
mapper = OctomapMapper(max_points=512)
for frame in source:
    depth = stereo.compute(frame)
    points = depth.cloud(stride=4)
    result = mapper.integrate(frame, depth, source.calibration)
```

`examples/depth_only.py` uses depth without mapping/GUI; `examples/custom_depth.py` supplies a replacement backend to the same `pipeline.run` used by experiments. `examples/geometry.cpp` exercises the installed C++ header independently. No ROS daemon or camera is needed.

## Data and geometry

`Calibration` contains image size, intrinsics, four KB4 distortion coefficients (or `none`), `T_right_left` and `T_pose_left`. Canonical JSON has a SHA-256 identity. Image/calibration arrays are copied and read-only. Metadata containers are ordinary Python values; this is an ownership convention, not a tamper-proof object.

The calibration hash identifies exact serialized values, not semantic equivalence:
SDK ARM/x86 calculations produced signed-zero differences with numerically equal
intrinsics/extrinsics. Both passed explicit transform assertions. Neutral records
preserve their original serialized calibration and hash across hosts.

`T_destination_source` is row-major and maps column vectors. Public quaternions use xyzw. Left/rectified optical axes are +X right, +Y down, +Z forward. The SDK stores rotations column-major; its adapter converts explicitly. `T_world_rect = T_world_pose @ T_pose_left @ inverse(R_rect_left)`. Z-depth is metres in the rectified camera, not radial range. The corrected disparity is `x_left - x_right - (cx_left - cx_right)` using rectified projection matrices. Invalid depth is NaN plus a Boolean mask. The mapper does not estimate or correct poses.

`Pose` retains sensor time, clock domain, epoch, vendor categorical confidence and original velocity/angular fields. Confidence is not covariance. `StereoFrame` carries owned uint8 images, calibration hash, sensor sequence/time, host monotonic receive time, optional aligned pose and IMU metadata. Receive time is never silently substituted for sensor time.

## Input and shutdown

- `PoseChannel` is bounded and chooses nearest sensor time in the same clock (default 15ms maximum age). An epoch/domain change discards old poses.
- `SDKSource` uses independent pose callbacks, bounded per-eye pairing and a latest-first live video queue. Replay uses bounded backpressure. Depth, mapping and GUI never execute in live callbacks. Callback/drop metrics are available. Windows reference rates are measured separately from WSL live USB.
- SDK reset/domain changes and pose-relocalization notifications start a new epoch and discard buffered old data. Actual Nano live map-preservation/restart delivered firmware notifications and epoch0→1 transitions; buffer invalidation also has synthetic regression tests. `mark_discontinuity()` is public. Mapping clears its local map on the next accepted new-epoch pose. This does not prove localization accuracy or natural loop-closure robustness. [Live event evidence](../reports/nano-relocalization.md).
- `trajectory.csv` retains `sensor_s,x_m,y_m,z_m` and appends `pose_epoch`. Pipeline summaries expose `map_epoch` and `trajectory_epoch_counts`. The offline GUI shows only the trajectory belonging to the displayed map epoch; it does not align separate worlds. `viewer.build_figure(..., trajectory_epochs=..., map_epoch=...)` returns the same reusable Plotly figure used by `render()`. A known map epoch with missing trajectory metadata hides the path. [Coordinate-boundary verification](adr-008-trajectory-epochs.md).
- `Recorder` writes a new private directory, per-frame hashes, calibration, IMU/pose metadata, a journal and an atomic final manifest. It preflights finite JSON-compatible metadata before payload/state mutation; rejected metadata leaves the prior valid prefix recoverable and may be corrected before continuing. `RecordingSource(..., allow_partial=True)` explicitly recovers complete journal entries after interruption. It does not promise fsync/power-loss durability or recovery from every disk failure. A clock reset requires a new recording segment. [Failure and regression](adr-010-recording-metadata-preflight.md).
- Neutral `StereoFrame` records contain stereo-aligned poses and attached IMU metadata. They are not a lossless high-rate pose/IMU event archive; samples arriving after the final stereo pair can remain in the input channel. The SDK bag recorder retains independent stream types, but the measured Windows/WSL-file path dropped pose/IMU samples. Do not assume losslessness; inspect sequence gaps. The bounded Windows RAM diagnostic retains all captured raw events separately.
- Live Python/C++ tools share `private/t265-collector.lock` when launched from this repository. External SDK programs cannot be forced to honor that lock; run one collector at a time.

## Limits and replacement

`pipeline.run(source, output, profile='edge', max_frames=30, depth_backend=...)` accepts any backend with `compute(frame) -> DepthResult`. The optional `StereoDepth(..., depth_converter=CudaDepth(cubin))` only changes Z conversion; the result backend names both CPU SGBM and CUDA geometry. CUDA errors raise rather than silently falling back. The CUDA context is owned by its creating thread and must be closed.

Profiles use 32 disparities by default. `desktop` uses 2048 mapping points, 8cm voxels and 100000 retained nodes; `edge` uses 512 points, 12cm voxels and 20000 nodes. The experimental `edge-narrow` uses 16 disparities and failed close-range tests. These are explicit quality/resource tradeoffs. A node-budget overflow clears the local map and reports the reset; a single OctoMap insertion may transiently exceed the retained-node cap. This is not global SLAM or loop closure.

Processing time excludes input decoding, export and offline GUI generation. GUI cost is reported separately. Sensor-to-output latency is unmeasured without synchronized clocks. See the reproduction guide and measured reports before choosing a profile.

`ResizedSource(source, width, height)` uses area downsampling and pixel-center-correct intrinsics `(c+0.5)*scale-0.5`. Distortion and metric extrinsics are retained. It changes image detail; it is not quality-neutral. The pipeline reports resize cost separately and a processing-plus-resize median. `examples/replay.py --resize 424 400` selects it explicitly. `examples/import_buffered.py` converts the private Windows diagnostic through the same public `Recorder`/`StereoFrame` contracts.

`verification.ExtraComputeBudget(limit_ms, estimated_ms)` admits optional actions
using separately calibrated costs. `run('check', callback)` returns a
`BudgetAction` with `executed`, `value`, `elapsed_ms` and a denial reason. Actual
elapsed time, including failed calls, spends the budget; `account()` includes
other measured decision costs. Executed/denied counts and overruns are public.
It cannot preempt a native call and does not guarantee a hard deadline. Our
[depth/check allocation experiment](../reports/compute-budget-pilot.md) uses this
same API and reports both optional and full processing cost.

## Timestamped wheel experiment inputs

`t265_reborn.wheel.WheelSample` validates finite body-frame velocity, timestamp,
sensor ID and sequence before USB use. `encoder_samples()` uses only measured
odometry twist, never recorded pose. `WheelCalibration` serializes the original
T265 axis-angle extrinsic format with an explicitly declared positive variance.
These APIs do not select or initialize a device. Physical pacing/calibration,
raw-only versus wheel capture and independent GT metrics are demonstrated by
`tools/t265_wheel_loopback.py`. See [ADR009](adr-009-public-wheel-firmware-experiment.md)
for timing, calibration, approval and interpretation constraints.

`tools/wheel_input_audit.py` compares measured encoder velocity with independent
mocap derivatives in the body frame. It is an offline diagnostic and never
substitutes ground truth or recorded pose for wheel input. Its combined residual
must not be presented as calibrated wheel covariance.

## Geometric reference lifetime

`verification.update_verification_reference(previous, prior_depth, current,
depth, verification)` returns the next reference/depth and a reseed Boolean.
An expired same-clock/epoch reference can be replaced after an actual forward
UNAVAILABLE/invalid-time-gap; that observation remains excluded from mapping.
A checked comparison needs PASS for acceptance. The inspection policy still controls whether later observations are checked; this helper does not force another check. Pipeline CSV exposes
`reference_reseeded` and summaries expose `reference_reseeds`. This prevents a
permanently expired reference, not all insufficient-track failures, erroneous
seeds or absolute pose drift. [Design and actual regression](adr-011-verification-reference-recovery.md).


## Forward fisheye view and independent projection

StereoDepth(..., fisheye_fov_degrees=90.) uses a centered forward pinhole view
for KB4, with vertical FOV30–120°. Calibrated stereo rotations/baseline are
retained. This fixes automatic boundary-derived projections that could move the
optical center outside a resized image. Pinhole calibration keeps its existing
path. The KB4 default view changed; historical depth/compute reports retain
their prior code hashes. No depth accuracy or quality-neutral change is implied.
[Decision and regressions](adr-015-forward-fisheye-depth-reference.md).

geometry.rasterize_depth(points_camera, K, (height, width), max_depth=50.)
returns the nearest finite forward Z at the nearest pixel; missing/out-of-view
measurements are NaN. Points must already use the target optical frame. It
validates intrinsics/shape/range, keeps occlusions, and performs no hole fill or
registration fitting. It is usable without SDK/ROS/GUI. The independent
[D435 comparison](../reports/openloris-depth-reference.md) uses this same helper;
OptiTrack is restricted to offline reference motion compensation.


experiments/openloris_raw_depth_replay.py reads a verified pose-free raw SDK bag
with an explicit published calibration and feeds the same public
StereoFrame/ResizedSource/StereoDepth API. It does not infer missing pose
extrinsics or relax SDKSource. It checks selected source pixels/time/exposure,
records CPU outputs/costs and never initializes a physical device. The current
[actual Nano comparison](../reports/forward-view-desktop-nano.md) matches entire
arrays across three repeats; that is distinct from firmware wheel tracking.
