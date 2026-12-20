# Black-box VIO integrity redesign (v0.2 R3)

Analysis date: 2026-10-04 (UTC). **Integrity remains NOT_ESTABLISHED as a
general monitor.** This work contributes a measured detectability map with an
observability argument. Abrupt pose discontinuities, reset and
rotation-rate drift ≥2°/s are detectable on the black-box signals at 0 test false
alarms. Slow translational drift and scale drift below about 30% are not detectable
from IMU consistency, and the encoder detects them only above its own error level.
The natural drift in these runs (Office1-7 raw scale +8%, global error up to
0.34 m) went undetected at every frozen threshold. Image-quality alarms detect
synthetic blur and low texture, but their absolute threshold did not transfer
across exposure. Their effect on the firmware was not measured.
[JSON](integrity-v02.json).

The prior negative results are kept: geometric checks and image-only VO missed
gradual global drift, the synthetic 3 mm endpoint FAILs, and there is no RL entry
evidence. RL was not used.

## Pre-registered protocol

`experiments/integrity_v02_protocol.json` (SHA256
`de1c489d7885df28a15b6f31a3777c4932e8a4abb7fc07e5daaddcfbe956d3ab`) was hashed
at 2026-10-04T02:36:03Z, before any test-run evaluation. Split: **calibration =
Office1-5 raw-1**. It fits the IMU-to-pose rotation, gyro bias, gravity direction,
accel bias and all thresholds. **Test = Office1-7 raw-1 and Office1-6 raw-1.** Their
captures are valid raw-only arms; the Office1-6 INVALID label applies to its
wheel comparison only. Threshold rule: 1.5 × the 99.5th percentile of the nominal
calibration statistic (upper tail). For images: 0.5th percentile / 1.5. Faults
are synthetic injections into the saved firmware pose stream (or images). Each
fault starts every 2.5 s on a fresh copy and has a 5 s detection horizon. Drift
onsets use a 1 s smoothstep, so acceleration stays bounded.

One implementation deviation was made before any test evaluation. With planar
robot motion, gravity and the vertical accel bias cannot be separated by least
squares (the first fit gave |g| = 2.74 m/s²). |g| was therefore fixed to 9.80665
m/s². Its direction is the mean world-frame specific force over the calibration
split. The calibration-only check and the code hash
(`03c08e27…c675453`) were recorded before the test run. Fitted values:
R_imu→pose ≈ diag(−1, 1, −1) within 0.33°; gyro bias ≤1.6 mrad/s; accel bias
(0.000, −0.042, −0.062) m/s².

## Signals (black-box T265 view)

| ID | Signal | Independence from firmware VIO |
|---|---|---|
| S1 | pose angular rate vs gyro (0.2 s) | Partial: firmware fuses the same gyro |
| S2 | pose-derived specific force vs accel | Partial: same accel |
| S3 | pose gravity direction vs 1 s low-passed accel | Partial; yaw unobservable |
| S4 | 1 s Δv(pose) vs integrated accel | Partial |
| S5 | pose-derived base velocity vs encoder (1 s) | **Independent sensor** (when present) |
| S6 | consecutive pose step rate | Self-consistency only |
| S7 | confidence <2 | Firmware self-report |
| S8/S9 | Laplacian variance / GFTT corners | **Correlated**: same images as VIO |

The saved firmware poses have no velocity/acceleration fields, so S1–S5
differentiate pose. Mapping, relocalization and pose jumping were disabled in
the captures, so no natural relocalization/epoch events exist.

## Frozen thresholds and test false alarms (MEASURED)

Thresholds: S1 0.0193 rad/s (1.10°/s), S2 0.510 m/s², S3 3.46°, S4 0.205 m/s,
S5 0.0855 m/s, S6 1.14 (normalized: 1 m/s or 1 rad/s per firmware sample),
S8 Laplacian var 290.5, S9 135.8 corners.

| Detector | Office1-7 episodes/min | Office1-6 episodes/min |
|---|---:|---:|
| S1 gyro / S3 tilt / S5 wheel / S6 step / S7 confidence | 0 | 0 |
| S4 Δv | 1.92 (1 episode) | 1.92 (1 episode) |
| **S2 accel** | **40.4** | **36.4** |
| S8 image lapvar (clean frames alarmed) | **50.2%** | 0% |
| S9 corners (clean frames alarmed) | 0% | 0% |

Each test run has only 0.52 min of valid grid. Zero alarms means an approximate
95% upper bound of 5.8 episodes/min, not proven ≤1/min. S2's calibration
threshold did not transfer: nominal p99.5 was 0.34 m/s² on Office1-5 and
0.80–0.90 m/s² on the test runs. The cause was not isolated. S8 fails on
Office1-7, whose 10 ms exposure gives a median Laplacian variance of 278, versus
661 on the 30 ms Office1-5 calibration run.

## Injected faults: detection rate (best qualifying detector, both test runs)

Rule (pre-registered): detectable if rate ≥0.9 with test FAR ≤1/min for at least
one detector. Delay is the median within 5 s. 10 onsets per class and run.

| Class / magnitude | Best detector: rate 1-7 / 1-6, delay | IMU-only channels (S1/S3/S4) | Wheel S5 | Verdict |
|---|---|---|---|---|
| Translation jump 2/5/10 cm | S6: 1.0/1.0, 0.01 s | S4: 0.1/0.0, 1.0/1.0, 1.0/1.0 (S4 FAR 1.9/min) | 0/0, 0.1/0, 0.6/0.9 | DETECTABLE (S6, pose self-consistency) |
| Rotation jump 1/3/10° | S1: 1.0/1.0, 0.01 s | S1 1.0 at all magnitudes | 0–1.0 | DETECTABLE (S1 partially independent) |
| Relocalization (10 cm + 3°) | S1/S6: 1.0/1.0, 0.01 s | S1 1.0 | 0.4/0.4 | Discontinuity DETECTABLE; **reloc-vs-fault discrimination NOT_TESTED** (no epoch/mapper data) |
| Reset (identity + conf 0) | S7/S6/S1: 1.0/1.0, 0.01 s | 1.0 | 1.0 | DETECTABLE (synthetic model) |
| Velocity drift 1/3 cm/s | none | 0 | 0/0, 0.1/0 | **NOT DETECTABLE** |
| Velocity drift 10 cm/s | S5: 1.0/0.9, ~1 s | S4 0.1/0.0 | 1.0/0.9 | DETECTABLE **only with wheel** |
| Yaw drift 0.5°/s | none | 0 | 0 | NOT DETECTABLE |
| Yaw drift 2/5°/s | S1: 1.0/1.0, 0.53/0.31 s | S1 1.0 | 0–0.4 | DETECTABLE if the gyro itself is unbiased |
| Scale drift 3/10% | none | 0 | 0.2/0, 0.7/0 | NOT DETECTABLE |
| Scale drift 30% | none qualifies | S4 0.1/0.1 | 0.7/0.6 | INSUFFICIENT (partial, wheel only) |

S2 detections (e.g. 0.8–1.0 for jumps) are not counted, because its test FAR fails
and its nominal-window alarm rate is 0.2–0.3.

## Natural drift (mocap labels; MEASURED)

Office1-7 raw-1 has local 1 s RPE >25 mm on 28.9% of start times and global
first-pose error >0.10 m on 41.6% (max 0.344 m). Office1-6 has 9.2% / 51.9%
(max 0.275 m). At frozen thresholds every qualifying detector had TPR 0 on
both labels. **POST-HOC EXPLORATORY** threshold-free AUCs: S5 wheel 0.84/0.91
for local drift. However, pose-derived speed alone gives 0.94/0.90. Once S5 is
normalized by speed (moving samples only), it gives 0.36/0.73. The S5 and S1
AUCs therefore reflect motion intensity (absolute RPE grows with speed), not
drift-specific information. No natural-drift detection is claimed.

## Images (synthetic degradation; condition detection only)

On test frames (every 5th left image), Gaussian blur σ 2/4/8 px, horizontal motion
blur 9/21/41 px and local-contrast reduction 0.3/0.1 drove the Laplacian variance
to 1.5–68. S8 alarmed on 100% of degraded frames in both runs, but it also alarmed
on 50% of clean Office1-7 frames, so it fails the FAR rule. GFTT corner count
*increased* under blur because its quality level is relative to the image
maximum. S9 alarmed 0% and is unusable as a low-texture detector. The effect of
these degradations on firmware VIO is **NOT_MEASURED**: that would need new
firmware runs with degraded images.

## Observability argument (why the negatives are structural)

- **Constant velocity error** v: S1 and S3 do not respond. S2 sees only the onset
  ramp (peak 1.5·v m/s² for a 1 s ramp: 0.015–0.15 m/s² vs 0.51 threshold, and
  test noise up to 0.9). S4 sees at most v once (vs 0.205 m/s). After onset, a
  steady velocity bias lies in the null space of every accel/gyro consistency
  check. Only an external velocity reference (wheel) observes it.
- **Scale error** s: S5 sees about s·|v|. At the observed 0.2–0.34 m/s, the 0.0855
  m/s threshold implies a minimum detectable s of about 25–43%, consistent with the
  measured 0.6–0.7 at 30%. The encoder in these runs reads 7–15% low versus mocap
  (R2 audit). An uncalibrated wheel therefore cannot certify a VIO scale smaller
  than its own scale error: Office1-7's raw +8% is smaller than the encoder's −14%.
- **Yaw drift**: S1 observes pose-vs-gyro rate mismatch above about 1.1°/s.
  Heading drift caused by gyro bias appears in both signals and cannot be
  observed by construction. Gravity (S3) carries no yaw information.
- **Visual failures** (low texture, blur, visually induced drift): image checks
  share the firmware's images, so they cannot independently confirm VIO error.
  This matches the prior negative results for stereo VO and geometric checks.
  IMU checks see visual drift only when the VIO output becomes dynamically
  inconsistent, which slow drift does not.

## Conclusion per failure class

| Failure class | Status |
|---|---|
| Abrupt jump (translation ≥2 cm, rotation ≥1°) | DETECTABLE (synthetic, 2 test runs, 0 FAR at ~0.5 min each) |
| Relocalization | Discontinuity detectable; class discrimination INSUFFICIENT_DATA |
| Reset | DETECTABLE (synthetic model incl. confidence drop) |
| Gradual drift: velocity ≤3 cm/s, scale ≤10%, yaw ≤0.5°/s | NOT DETECTABLE (structural for IMU; below wheel error) |
| Gradual drift: velocity 10 cm/s | Detectable with wheel only |
| Gradual drift: yaw ≥2°/s with unbiased gyro | DETECTABLE (S1) |
| Natural drift in Office1-6/1-7 | NOT DETECTED |
| Low texture / motion blur (condition) | Detectable per run, threshold not transferable; VIO consequence NOT_MEASURED |

## Limits and data needed

The test data are about 31 s per run, two runs, one environment and one robot,
so FAR bounds are wide. Faults are synthetic pose edits on real firmware output,
not natural firmware failures. Real relocalization/reset needs captures with
mapping enabled and epoch/mapper-confidence logging. Image-degradation
consequences need new firmware runs. These all require separate Lead/hardware
scope. Confirming the transferable thresholds needs more runs with varied
exposure and dynamics. A per-run adaptive image normalization would be a new
design, to be pre-registered before use.

## Reproduce

```sh
bash private/v02-research/run.sh 1500 experiments/integrity_v02_blackbox.py --output private/v02-research/<new>
bash private/v02-research/run.sh 300 experiments/integrity_v02_posthoc.py \
  --main-run private/v02-research/<new> --output private/v02-research/<new>-posthoc.json
```

The main run took 148 s on one CPU thread under `ulimit -v 4194304`. There were
no downloads and no device access. Raw outputs stay in worktree `private/`.
