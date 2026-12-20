# Real-image recorded geometric-check pilot

Recorded experiment UTC2026-10-02; current-recorder and actual Nano regression
UTC2026-10-03. **PASS means the bounded experiment executed.** It does not mean
natural T265 faults, accurate depth/maps, wheel fusion or general policy benefit
were established. [Machine-readable aggregates](openloris-geometric-pilot.json).

The public Office1-1 six-second window used in the
[physical wheel experiment](openloris-wheel-pilot.md) supplies real848×800 Y8
images. Its raw-only trial4 supplies newly generated physical firmware poses;
the input SDK bag contains no recorded pose. The converter keeps39 stereo pairs,
every fourth source pair after0.75s warmup, with confidence>=2 and a15ms maximum
pose association age. Measured maximum age was2.505ms. Confidence is not a
calibrated covariance. Ground truth and recorded odometry poses are not converter
inputs. Calibration, normalized relative timestamps, attached raw IMU metadata
and owned images use the existing public `Calibration`, `Pose`, `StereoFrame`
and `Recorder` contracts. No additional USB/device experiment was performed.

Each policy receives identical424×400 resized images, pose/calibration and
edge depth/map settings:32 disparities,512 maximum points,0.12m voxels and20,000
map nodes. OpenCV SGBM/LK, native/NumPy reprojection and OctoMap run on WSL CPU.
The fixed period4/phase2,2px residual threshold and rule motion0.08m/confidence<=1
settings are unchanged from the earlier synthetic-validation defaults. Fixed
and rule admit at most9 checks; always is uncapped. There was no real-scene tuning.

Independent Office OptiTrack poses supply **offline labels only**: interpolation
must associate each pose within25ms, one SE3 alignment is fixed from the first
clean pose, and position error>0.1m labels an unsuitable input pose. Alignment is
not refitted after perturbation and never corrects algorithm input. The two
fault scenarios explicitly change host pose world-x translation:0.18m jumps at
sample indices10/19/28/37 and0.02m accumulated drift per sample. Pixels, confidence
and depth remain unchanged. These are synthetic faults on real imagery, not
observations of native T265 tracking failures.

| Scenario | Policy | Bad poses integrated / labelled | Good integrated / labelled | Checks | Geometric rejections | Check cost(ms) | Processing median(ms) |
|---|---|---|---|---|---|---|---|
| Clean | None |0/0|38/39|0|0|0.00|36.89|
| Clean | Fixed |0/0|38/39|9|0|29.03|39.78|
| Clean | Rule |0/0|38/39|0|0|0.00|36.23|
| Clean | Always |0/0|38/39|38|0|109.15|38.59|
| Synthetic jumps | None |4/4|34/35|0|0|0.00|35.70|
| Synthetic jumps | Fixed |3/4|34/35|9|1|25.46|36.35|
| Synthetic jumps | Rule |0/4|34/35|5|4|15.39|36.50|
| Synthetic jumps | Always |0/4|34/35|38|4|115.18|39.69|
| Synthetic drift | None |33/34|5/5|0|0|0.00|36.96|
| Synthetic drift | Fixed |33/34|5/5|9|0|26.67|37.16|
| Synthetic drift | Rule |33/34|5/5|0|0|0.00|36.09|
| Synthetic drift | Always |33/34|5/5|38|0|116.17|39.20|

Every run has one map-capacity reset that prevents that frame's insertion.
**This is a resource exclusion, not a detected pose error.** All34 drift-labelled
poses escaped geometric rejection;33 were integrated and one was capacity
excluded. No check returned UNAVAILABLE. The mean valid-depth fraction0.46851
is coverage, not depth accuracy. Accepted poses and voxel exports do not provide
occupied-map correctness without independent geometry truth.

The12 policy/scenario combinations took21.867s with process high-water
RSS142,720KiB. Per-run wall time includes decoding/output; the table's processing
median excludes decoding and resize. Detailed aggregates also include resize,
total processing and check costs. One run per combination gives descriptive
timings, not significance or equal total compute. The120s/1GiB/512MiB-new-output
pilot stayed within its bounds; no training ran.

H1 has limited support for the four injected jumps on this scene. H2 remains
insufficient because invocation caps are not matched whole-pipeline budgets.
H3 is scene-specific: sparse rule checks caught jumps but cumulative drift
escaped even always-check. H4/RL remains unjustified. The next research gate is
diverse independently labelled natural failure cases and matched total-resource
depth/check trials, not further tuning on this window.

The conversion also exposed a recording defect: a NumPy integer pose sequence
caused JSON serialization to fail after payload/state mutation, and closing the
record failed again. [ADR010](../docs/adr-010-recording-metadata-preflight.md)
records the reproduction and fix. Metadata is now preflighted before writes;
unsupported metadata preserves a recoverable valid prefix and can be corrected
without an orphan payload. The converter explicitly normalizes pose indices to
Python integers. Current-recorder conversion produced39 pairs and an identical
manifest SHA256 `943009cf958830697e8a7d033c705aef098aebd8d1e4174201a084fc9453639e`
in3.493s, so the saved pilot input remains byte-equivalent.

WSL project regression64 tests/skip0 and actual Nano CPU regression28 tests/skip0
passed. Nano also passed three C++ synthetic five-stream cycles, Python12 samples
per stream and native lifetime checks. This is neither a new live camera test
nor Nano policy performance. Raw evidence stays under
`private/openloris-geometric/` and `private/nano-final/20261003T013258Z/`.
The first failed conversion remains preserved. The latest SSH session was closed
and socket absence checked; an attempted peer notification was not delivered
because the app tool required approval under a `never` policy.

Dataset attribution: Shi et al., OpenLORIS-Scene, ICRA2020, CC BY-ND4.0.
[Official format](https://lifelong-robotic-vision.github.io/dataset/scene.html),
[pinned source](https://huggingface.co/datasets/shixuesong/openloris-scene/tree/cbc03108723d08322b23d0338680bffa9404cce9),
accessed UTC2026-10-02. This repository contains code and aggregate measurements;
source/derived images, calibration and trajectories remain private. It does not
redistribute this derived recording or claim general pose/depth/map accuracy.
