> Historical report. For current terms, see the [license scope](../THIRD_PARTY_NOTICES.md).

# OpenLORIS public-data wheel firmware pilot

Evidence UTC date:2026-10-02; report KST date:2026-10-03. The original Nano/T265
is the physical firmware target; WSL Ubuntu24.04 is the development/conversion
host. The public-data experiment **ran end to end**, including actual encoder
USB input, newly generated firmware pose, independent mocap ATE/RPE, calibration
restoration and live recovery. The predeclared repeat gate did **not establish
a reliable wheel effect**. This is an inconclusive effect result, not API-only
validation or a physical encoder hardware pass. [Aggregate evidence](openloris-wheel-pilot.json).

| Required input | Actual Office1-1 first6s inspection |
|---|---|
| T265 native fisheye |180 Y8 frames per eye,848×800; exposure metadata preserved |
| Raw gyro / accel |1,197 /375 samples; source timestamps strictly monotonic and original sequence gaps0 |
| Wheel velocity / timestamps |120 encoder-derived `/odom.twist.linear` measurements in `base_link`; lateral components0; maximum absolute forward velocity0.339861m/s |
| Camera / IMU calibration |Both camera_info and imu_info records, plus left/right/IMU/base static transforms extracted |
| Independent ground truth |1,440 OptiTrack `gt_map -> base_link` transforms |
| Recorded T265 pose as input |Excluded; SDK bag has exactly four raw profiles and no pose |

The actual gyro mean/max interval is5.011176/5.034208ms; accel is
16.039421/16.063929ms. IMU source header sequence gaps are0. Image header.seq
contains exposure and is not interpreted as sequence continuity. The selected
window contains real negative and positive body-forward velocities. The
corrected body-frame release is verified from the values, rather than assumed
from historical download filenames. All-zero wheel covariance is unknown.

Only333 relevant compressed chunks were fetched:141,223,677B in125.817s under
a192MiB network limit and1GiB extraction scratch limit. The9,267,230,720B Office
tar was not downloaded. Every received range and extracted artifact is locally
hashed; the full upstream LFS object hash has **not** been verified.

Host conversion/replay PASS: four raw profiles, exact counts and per-stream
SHA256, original relative timestamps, hardware clock domain and exposure.
The resulting bag is245,891,052B, SHA256
`017054d07f40ff685e593d93465cbe7839c125a51e9aebcd6c470dae475b83a7`.
This establishes input integrity; it does not establish firmware fusion.

WSL SDK/Viewer and ARM64 builds with patches0009/0010 PASS. The initial build
failed on a misspelled private sensor-state member; its logs remain preserved,
and the corrected second builds passed. CTest5/5, latest WSL Python61/skip0 PASS. A later sandbox CTest run hit libusb_init
restrictions (3/5); unchanged binaries passed5/5 under normal WSL access. The
synthetic boundary tests cover malformed ROS data, exact HTTP ranges,
encoder/pose separation, rigid wheel transforms, finite measurements and
independent trajectory metrics without scale fitting. A separate synthetic
four-trajectory comparison confirms that an observed pose effect can coexist
with worse GT accuracy.

Actual Nano corrected-SDK verification PASS: C++ three-cycle synthetic replay,
Python raw/pose replay and object lifetime, packet codec and physical T265
enumeration. Public input preparation/read-only physical calibration PASS.
The public transfer archive is247,060,480B, SHA256
`b0ed30b13ecaaae7ea172fb785c2e0bba5b92cebb573b2f1d2fc318f0ee62590`.
Only public source data were transferred; no current-camera image was uploaded.
The first preparation stopped before capture when a bounded SSH session
expired; a newly authenticated session then passed board identity and locks.

## Physical firmware comparison

Human approval covered volatile camera/IMU/extrinsic writes, restoration, and
four normal runtime resets per isolated four-arm trial: three between arms and
one at the end. Each arm used the same verified raw input and calibration.
The original calibration/options were restored before each reset; fresh device
identity/original-calibration checks preceded reapplication. No EEPROM, flash,
OS, root or BSP settings were changed. Nano ran Python3.12 in isolated Noble
userspace on the original stock4.9.337/L4T32.7.6 kernel. Remote120s/1GiB bounds
and shared camera ownership locks were maintained.

Every successful arm returned exactly180/180 images,1,197 gyro and375 accel,
with all four payload SHA256 hashes equal to the pose-free source bag. Firmware
generated1,098–1,103 new pose frames per arm. Each wheel arm sent all120 actual
encoder velocity measurements. Mapping, preservation, relocalization, pose
jumping and dynamic calibration were disabled identically. Host option changes
now follow their parent/dependent ordering; unavailable dependent readbacks
after disabling mapping are reported explicitly.

The comparison excludes the first0.75s, uses categorical confidence>=2 and
263 common50Hz associated poses over5.24s. Confidence is not covariance.
Independent OptiTrack GT is transformed consistently into the chosen pose
gauge. ATE fits SE(3) translation/rotation **without scale fitting**; RPE uses
213 one-second pairs and a maximum25ms association gap.

| Trial / declared wheel variance | Raw ATE RMSE, two repeats (mm) | Encoder ATE RMSE, two repeats (mm) | Raw / encoder median1s translation RPE RMSE (mm) | Predeclared effect gate |
|---|---|---|---|---|
|4 /0.004445126050420168 |17.778 /17.779 |17.631 /17.769 |14.540 /14.521 |NOT_ESTABLISHED |
|5 /0.00004445126050420168 |16.848 /17.712 |15.258 /14.670 |14.274 /13.149 |NOT_ESTABLISHED |

Both weights come from SDK documentation/examples; neither is a calibrated
dataset covariance. Trial5's median ATE decreased by2.316mm, but two repeats in
one short scene do not establish a general benefit. Its rotational RPE medians
were0.338° raw and0.355° encoder. Translation improvement alone is not an
overall accuracy improvement.

For trial4, first-pose-aligned raw/encoder differences were3.998/1.990mm;
within-arm differences were1.917mm raw and3.883mm encoder. The predeclared
threshold was11.650mm. Trial5 differences were7.354/5.558mm, with3.088/7.317mm
within-arm differences and21.950mm threshold. Each pair must exceed
`max(1mm, 3 * maximum within-arm repeat difference)`. This conservative pilot
heuristic was preserved after seeing results; it is not a significance test.

The SDK gives wheel packets a firmware receipt timestamp. Original dataset
timestamps determine host pacing, but exact internal fusion timing is not
observable. Maximum host USB-completion lateness was2.729ms in trial4 and
below20ms in all successful arms. Transport/configuration success alone cannot
prove firmware acceptance or fusion.

## Input quality and diagnostic controls

An independent offline audit compares existing encoder velocities with mocap
position derivatives rotated into `base_link`. It does **not** construct a
replacement wheel input. With a25ms differentiation half-window,119 associated
measurements gave forward correlation0.9787 and velocity-vector residual
RMSE0.03513m/s. This residual includes mocap, differentiation, clock,
calibration and encoder error; it is not pure wheel covariance.

A separately labelled **synthetic zero-velocity control** kept the real120
encoder timestamps but replaced velocity with zero. It is neither an actual
encoder comparison nor evidence of physical wheel accuracy. Completed trial9
produced raw/zero trajectory differences0.339/0.254m, compared with0.00219m raw
repeat difference. This large change is consistent with a response to wheel
packets, while the zero-arm repeat difference0.0921m makes the same predeclared
threshold0.2764m fail for one pair. Its GT ATE worsened to0.216/0.166m. No
`PASS_REPEAT_PILOT` or real wheel fusion benefit is claimed from this control.

## All attempts and recovery

| Attempt | Result / interpretation |
|---|---|
|Prepare1 |SSH session expired before camera access; preserved as BLOCKED |
|Prepare2 |Public input transfer and read-only physical calibration PASS |
|Trial1 |Source calibration readback PASS, then tracking option dependency error before capture; main cleanup reported an option error, independent original calibration/live recovery PASS |
|Trial2 |Dependent getter unavailable after mapping disabled; no capture; calibration/options restoration and independent recovery PASS |
|Trial3 |Four complete captures/GT metrics without inter-arm resets; raw-after-wheel changed strongly, so carryover/history remained confounded |
|Trial4 |Four isolated actual encoder captures, GT metrics and recovery PASS; effect gate NOT_ESTABLISHED |
|Trial5 initial transport |SSH master expired before camera access; authenticated execution preserved separately |
|Trial5 authenticated |Four isolated captures at the stronger example weight and recovery PASS; effect gate NOT_ESTABLISHED |
|Trial6 |Extreme weight stress failed a gyro counter/time gate early; no ATE/RPE assigned; restoration/recovery PASS |
|Trial7 |Synthetic zero control failed a gyro gate partway through; no ATE/RPE assigned; restoration/recovery PASS |
|Trial8 |Counter/time diagnostics and private SDK log added; three full captures, then inner timeout/SIGKILL137 before final main report; no GT scores assigned; independent calibration readback and5s live recovery PASS |
|Trial9 |Stage progress and a12s stalled-call stack watchdog added; four complete synthetic control captures/metrics, four resets and recovery PASS |

The last run had no raw anomalies, no native allocation-drop log and no stalled
stack. Maximum stage duration was8.210s. This does not prove that callback
locking fixed the earlier intermittent gyro failures or explain trial8's
timeout. Earlier generic errors could not distinguish counter loss from time
reversal. Future failures now retain expected/observed counters, source/returned
time deltas and bounded SDK diagnostics without turning cascading errors into
independent missing frames. Weight tuning and camera retries ended here.

Completed isolated trials restored calibration/options with no cleanup errors,
then passed independent factory-calibration readback. Final trial9 live recovery
returned148 images per eye,997 gyro,320 accel and892 pose, with zero observed
gaps, reordering, nonfinite values and clean close. Trial8's killed main cleanup
remains unconfirmed despite successful independent recovery; it is not relabelled.

Raw evidence remains in `private/public-datasets/openloris/`,
`private/runtime-calibration-audit/`, `private/nano-sdk/20261002T125019Z/` and
`private/nano-wheel/office-first6-prepare-{1,2}/`, all `office-first6-experiment-*`
and `office-first6-zero-*` folders, and `artifact-retrieval-{1,2,3}/`.
The first artifact retrieval hit a1MiB stdout cap; the second used a bounded12MiB
cap to recover7,562,976B of saved public-derived poses/logs. No camera image was
retrieved. Derived data and physical device identifiers are excluded from Git.

## Provenance and license

- [Official dataset description](https://lifelong-robotic-vision.github.io/dataset/scene.html), accessed2026-10-02: sensor topics, raw IMU, timestamps, calibration and Office OptiTrack ground truth.
- [Official download/release notes](https://github.com/lifelong-robotic-vision/OpenLORIS-Scene/blob/d1e81a915a6e19c8ad079a6fb9be54ada7bfefa5/download.md), commit `d1e81a915a6e19c8ad079a6fb9be54ada7bfefa5`: body-frame wheel correction and current author mirror after Drive links expired.
- [Author Hugging Face mirror](https://huggingface.co/datasets/shixuesong/openloris-scene/tree/cbc03108723d08322b23d0338680bffa9404cce9), revision `cbc03108723d08322b23d0338680bffa9404cce9`.
- [Official processing/evaluation tools](https://github.com/lifelong-robotic-vision/openloris-scene-tools/tree/ce6a4839f618bf036d3f3dbae14561bfc7413641), commit `ce6a4839f618bf036d3f3dbae14561bfc7413641`; original TUM-style metrics informed the independent implementation.
- [Original paper](https://arxiv.org/abs/1911.05603), ICRA2020; no accuracy claims are inferred from its published benchmark for this new experiment.

OpenLORIS data are CC BY-ND4.0. Source images, derived bags/calibration and
trajectories remain private and are not redistributed. This repository's own
license remains undecided; the experiment does not relicense upstream data.
