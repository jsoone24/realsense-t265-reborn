# T265 feature preservation matrix

Evidence UTC dates:2026-10-02–03; updated KST2026-10-04. SDK baseline v2.50.0, Python 3.12 bindings rebuilt
with pybind11 2.13.6. Current upstream v2.58.4 is built separately. Source/API
presence, synthetic execution and hardware execution have different meanings.

Defined v0.1 M0–M5/R0–R3/H0 gates are complete for the supported bounded paths.
Unqualified all-scene/all-kernel parity and general accuracy remain unestablished;
the NOT_TESTED/INVALID rows below are retained. Completed negative research and
the SCENE-DEPENDENT actual-encoder firmware experiment are not universal success.
[Clause audit](../reports/v01-required-audit.md).

| Feature | Baseline implementation / API | Verification |
|---|---|---|
| Enumeration / runtime firmware initialization | Native TM2 backend, official 0.2.0.951 image | Build/boot upload PASS; runtime WSL attachment PASS via existing WinUSB raw transport; automatic cold-boot/re-enumeration path NOT_TESTED |
| Pose translation, rotation, velocity, acceleration, angular fields, confidence | rs2_pose, pose_frame | Synthetic roundtrip and Windows reference PASS; WSL live3cycles PASS, finite/ordering checks |
| Left/right fisheye Y8 | Fisheye stream indices 1/2 | WSL live3cycles each150frames per eye/5seconds, gaps0; Viewer human confirmation PASS |
| Gyro / accel | motion_frame, motion_stream_profile | WSL live3cycles gyro1000–1003/accel321 per5seconds, gaps/reordering0 |
| Calibration / distortion / extrinsics | video/motion stream profiles, get_extrinsics_to; patch0009 restores IMU setter and firmware readback | Recorded processing and actual Nano source camera/IMU/extrinsic volatile apply/readback/restore PASS in completed public-data trials; independent factory readback and live recovery PASS. EEPROM writes NOT_TESTED. Killed trial8 main cleanup unconfirmed despite independent recovery |
| Timestamps, domains, frame counters | frame timestamps and sequence | Synthetic GLOBAL_TIME roundtrip PASS; Windows actual rate/ordering PASS; buffered observation gaps0; SDK-bag pose/IMU gaps measured |
| Repeated start/stop/reconnect | sensor and device APIs | WSL live3cycles start/stop PASS and virtual reattach observed; WSL bag3cycles PASS after reopen fix; physical cable reconnect NOT_TESTED |
| Existing RealSense Viewer | Original upstream Viewer, isolated settings path | User confirmed recorded and live images/pose; live image interruption fixed and udev false warning corrected using actual node access |
| SDK recording / playback | rs2::recorder, rs2::playback | WSL directly recorded204,524,590B real bag with no observed gaps;2.50.0 and patched2.58.4 replay three times with exact live callback counts. Original2.58.4 repeat bug retained as FAIL evidence |
| Map export/import | pose_sensor::export_localization_map / import_localization_map | WSL exported12,117B; explicit same-camera file/hash import returned true; map localization quality not established |
| Relocalization / mapping / pose jumps / map preservation | RS2_OPTION_ENABLE_* and notifications | Actual Nano live map-preservation/restart PASS:10s/20s each1firmware notification, epoch0→1 and post-event stereo-aligned poses. Option restored to0 on close. Earlier WSL import and Nano motion-only trials had no notification; natural loop-closure robustness/accuracy and WSL event delivery remain unverified. [Evidence](../reports/nano-relocalization.md) |
| Static nodes | pose_sensor::set/get/remove_static_node | User-assisted motion reached confidence3; set/get/remove all true; position readback max difference1.53e-6m, API agreement only |
| Wheel odometry | wheel_odometer config / send; patch0010 checks transport | Public Office6s actual encoder→physical firmware A/B capture and independent mocap ATE/RPE PASS; predeclared repeat-effect gate FAIL/NOT_ESTABLISHED at two example weights. Explicit synthetic zero control gives a large but variable pose response, not real encoder accuracy. Physical encoder hardware NOT_TESTED; three long Office runs executed: Office1-7 repeated stable pose influence and ATE/RPE improvement PASS under the frozen gate; Office1-5 effect NOT_ESTABLISHED, Office1-6 comparison INVALID. Overall SCENE-DEPENDENT; original and failed replacement retained. General fusion/parity PASS not claimed. [Long series](../reports/openloris-wheel-series.md). [Evidence](../reports/openloris-wheel-pilot.md) |
| Firmware loopback | tm2::enable_loopback / disable_loopback; patch0008 restores raw forwarding and shared device timeline | Actual Nano same-camera bag PASS: left/right148 each/image hashes, gyro997/accel320 and new pose891. Public pose-free source PASS in completed comparisons:180/180/1197/375 raw counts/hashes and1098–1103 new poses. Intermittent gyro-gate failures and timeouts preserved. First-forward clock and loopback-only lossless pacing/backpressure repairs built on x86/ARM; all12original long arms raw count/hash/time and restoration/live gates PASS; Office1-6 pose timestamp duplicate makes its comparison invalid. Replacement failed137 at native device destruction after reset; independent live/factory recovery PASS. Post-cohort pending-frame/GIL mechanism controlled-repaired with independent5s live/readback; the historical failed arm stays invalid. Long teardown reliability NOT_ESTABLISHED. WSL physical loopback NOT_TESTED. [Same-camera](../reports/nano-firmware-loopback.md), [public input](../reports/openloris-wheel-pilot.md) |
| C++ API | Public upstream headers and library | Live five-stream capture, recording and exact replay PASS |
| Python API | Public pyrealsense2 extension, isolated launcher | Python3.12 live10s:302pairs,1917pose,2015gyro,647accel; drop0, neutral150pair recording/processing PASS |
| ROS2 Jazzy | Optional neutral-contract adapter | Actual localhost two-process pose/depth/clock/metadata replay and calibrated Image/CameraInfo3frames PASS; live clock/TF/Nano ROS NOT_TESTED |
| Other RealSense cameras | Legacy API retained; separate current upstream build | Build only; no other hardware validation |
| Native Ubuntu / ARM64 / original Nano | Distinct target environments | Native desktop NOT_TESTED; Nano C++5stream3cycles and Python60-pair local recording/depth/map PASS; fixed checks returned insufficient tracks; Noble userspace on stock BSP |
| Neutral recording / reusable depth-map-check API | Recorder, RecordingSource and same public pipeline contracts | Public real images + new physical firmware pose converted39pairs; exact manifest preserved after metadata-preflight fix. WSL72 tests/skip0 and actual Nano30 CPU tests/skip0 plus synthetic SDK regression PASS. Recorded four-policy pilot catches injected jumps but misses drift; no natural-fault/depth/map accuracy claim. [Recorded evidence](../reports/openloris-geometric-pilot.md); optional-budget51+15 runs and reference-expiry repair retain low-resolution/drift failures. [Budget evidence](../reports/openloris-compute-budget.md) |

Short Office mocap metrics do not establish general position accuracy or measured
covariance. Upstream confidence remains a categorical vendor estimate. The compatibility backend
does not add these sensor features to unmodified v2.58.4 discovery.

Native Python notification clearing/replacement: controlled active-callback fixture and actual Nano synthetic SDK regression PASS; earlier schedule-dependent failures retained. [ADR013](adr-013-native-notification-release.md).

Explicit native owner release: physical pending-frame/device-GIL control PASS; native replay/notification/alias regressions PASS on WSL and actual Nano,73unit tests/skip0. Frozen wheel cohort unchanged. [ADR014](adr-014-native-owned-handle-release.md).


2026-10-03 independent depth follow-up:64 native D435 references across long
Office1-5/7 were extracted by indexed ranges (additional19.87MB). Source Header
conflict and inadequate automatic-view results remain preserved. Default KB4
StereoDepth now declares a centered90° forward view; WSL80/actual Nano35 CPU
tests pass. Sensor reference agreement is MEASURED, absolute depth/map accuracy
NOT_ESTABLISHED (median differences210–260mm). This does not change original
firmware wheel SCENE-DEPENDENT or establish full feature parity.
[Protocol and limits](../reports/openloris-depth-reference.md).

After the view repair, actual Nano and WSL processed the same32 long public
raw pairs at both profiles three times. Entire depth/validity hashes match;
CPU processing consistency PASS, absolute accuracy NOT_ESTABLISHED and wheel
SCENE-DEPENDENT unchanged. [Current comparison](../reports/forward-view-desktop-nano.md).


2026-10-03 long natural R2/R3 follow-up:221/169 public-image/new raw-only
firmware-pose pairs across43.998/33.599s.40 common inclusive online processing
budget comparisons; all1,770 checks PASS without detecting the offline10cm
position labels. One measured overrun arm remains invalid; GT gaps3 unlabelled,
no input/threshold tuning. No repeatable selection benefit/RL entry evidence.
WSL84 tests/skip0 PASS. Wheel SCENE-DEPENDENT unchanged.
[Negative long result](../reports/openloris-long-compute-budget.md).

2026-10-03 Lead-reviewed parallel follow-up: CMake complete Python/native opt-in
installation and extracted-prefix C++/Python consumers PASS. Two fresh paths
on the same WSL host/dependencies/epoch give identical deb/native/21payload
hashes. No system install, bare-metal camera or live ROS clock/TF claim.
Image-only VO on two long cached runs MEASURED; fixed3mm synthetic endpoint FAIL,
local gate misses global labels, cumulative diagnostic post-result only.
Integrity NOT_ESTABLISHED, no monitor/RL adoption. Workers touched no hardware/
core; Research20min budget overrun to reported approximately22min retained.
Frozen wheel SCENE-DEPENDENT/full parity unchanged.
[Lead validation](../reports/parallel-integration.md).

Lead follow-up:SDKSource stale/nested entry rejected; actual SDK software
fresh12-frame sessions PASS, no new live/Nano claim. Optional rectified
Image/CameraInfo geometry/CDR PASS; new DDS/live clock/TF NOT_TESTED.
Synthetic3mm FAIL unchanged; fractional-render/LK candidate this fixture,
oracle components not operational performance. Integrated90tests/0skips
PASS2GiB Lead AS; original1GiB allocation failure retained. Updated package
extraction PASS; older two-build qualification snapshot separate.
Wheel SCENE-DEPENDENT/parity unchanged. [Evidence](../reports/parallel-followup.md).

Final Lead closeout: actual Nano37software tests/0skips and current SDKSource
fresh12/12/12session ownership checks PASS. No new camera/reset/calibration or
RAM improvement claim. Calibrated same-host DDS fourtopics×3messages PASS;
live clock/TF/LAN not qualified. Platform task335s/300s OVERRUN is distinct from
its1.4395s functional PASS. M2 full parity NOT_ESTABLISHED, wheel SCENE-DEPENDENT,
initial R0–R3 completed negative/conditional studies; generality is not a new
required gate. [Current audit](../reports/v01-required-audit.md).

Current fixed-private-revision-52 package qualification (2026-10-04 KST): Lead and Platform
independently fresh-build/stage/extract identical20 measured sources, epoch and
dependencies. Both CTest/Python/C++ consumers PASS; all21 payload, native and
123,732B deb hashes match. Earlier literal byte mismatch with private-revision-57 provenance
remains preserved and is DIFFERENT_PROVENANCE_INPUT. This qualifies same-host
packaging of the pinned source, not system install, cross-host/ARM packages or
native Ubuntu camera support. No core/hardware changes or repeated wheel trials.
M2 full parity NOT_ESTABLISHED and wheel SCENE-DEPENDENT remain unchanged.
[Build inputs and limits](../reports/platform-current-repro.md).


Current full corrected-forward pipeline: same32 public pairs and prior new
raw-only firmware poses, two profiles×3repeats,118matching comparisons on WSL
and original Nano. Fresh neutral record/replay, depth/validity, trajectory and
sorted-map export agree; Nano whole neutral-process peakRSS210,144KiB.
No current-camera/wheel/GT/reset/accuracy claim; old cached-SDK preflight FAIL,
all worker budget overruns and original invalid trials remain unchanged.
[Current full comparison](../reports/current-pipeline-desktop-nano.md).
The earlier broad M2 full-parity residual is not a named missing required API;
defined-gate completion and stronger unqualified parity are separate judgments.

2026-10-04 visual-only replay: existing Office1-7 actual 169 fisheye pairs +
new physical T265 raw-1 firmware pose, 424×400 corrected 90° desktop pipeline.
Actual offline Edge GUI: four heatmaps and two live 3D scenes PASS; mean validity
76.3204%, 163 integrated frames / 7,395 cells. Six capacity resets mean the final
map retains only the last 10 frames. All 169 same-epoch poses, final actual L/R,
depth/validity and 31,629-point cloud render. No product source change, download,
hardware, host SLAM or new accuracy claim.
[Replay, scope and local open commands](../reports/openloris-visual-replay.md).

## v0.2 additions (2026-10-04 KST; v0.1 rows above unchanged)

Live 3D mapper on the WSL desktop with the real T265: pose/fisheye → rectified depth →
point cloud → OctoMap → ROS2 (TF, pose, Path, depth+CameraInfo, PointCloud2, map cloud,
status) → local RViz2. Automatic checker and user visual confirmation PASS; first
hand-held run's capacity-reset FAIL retained. ROS2 live TF/clock qualified on one host
(global_time identity; up to −5.8 ms ahead of host receive over 1 h). Reliability on WSL:
start/stop 10/10, SDK reset/re-enumeration 3/3, automatic cold-boot RAM upload, physical
reconnect recovery (second attempt; first FAIL retained), live reset detection ~2 s with
recovery (second attempt; first timeout FAIL retained); 1 h soak #1 FINISHED with a pose
latency tail defect (fixed), soak #2 FAIL under host load (ADR-017), soak #3 pending.
The WSL USB/IP bridge degrades under heavy host CPU load. Native Ubuntu bare metal:
BLOCKED (no host). Nano: BLOCKED (access withheld). RTX 3070: device-resident CUDA stereo
hot path optional (~4–5× end-to-end at 424 edge, all timings CONTENDED); CPU remains
default. Stable research artifacts: docs/research-interface.md. Platform/research split:
docs/research-boundary.md. [Live mapper](../reports/v02-live-mapper.md),
[reliability](../reports/v02-reliability.md), [GPU](../reports/gpu-acceleration.md).
