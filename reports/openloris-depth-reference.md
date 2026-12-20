# Independent D435 reference and fisheye view repair

On2026-10-03,32 samples from each existing long Office1-5/7 input were compared
through the public StereoDepth API with independently measured D435 depth.
This established a software geometry defect and a bounded sensor comparison.
Absolute depth/map accuracy is NOT_ESTABLISHED. Wheel remains
SCENE-DEPENDENT; its frozen firmware arms, scores and thresholds are unchanged.

## Data and fixed protocol

Additional indexed HTTP206 ranges total19,871,674B, under the32MiB allowance.
The9,267,230,720B Office archive was not downloaded in full; its complete object
hash is unverified. Inputs use the existing pinned mirror revision
cbc03108723d08322b23d0338680bffa9404cce9. Sample selection spans44.015s and33.482s,
without selecting by errors. Native848×480 uint16 D435 values use0.001m units
specified by the [official dataset](https://lifelong-robotic-vision.github.io/dataset/scene.html).
Each native reference is paired within20ms; OptiTrack interpolation needs a
bracket no longer than25ms. No chosen sample was excluded.

The first extraction stopped because raw depth Header names d400_color while
CameraInfo names d400_depth. All received bytes and failure state were kept.
The pinned [publisher code](https://github.com/lifelong-robotic-vision/openloris-scene-tools/blob/ce6a4839f618bf036d3f3dbae14561bfc7413641/dataprocess/final_merge.py)
shares the native Header with aligned depth, then changes its frame label.
The explicit proof option checks Git blob023b3ca0f893974fa40fe9ddcd0d78a877c7c56c.
It interprets native pixels in d400_depth while retaining the original Header
and bytes. The default decoder still rejects a frame conflict. The exact commit
used to generate the dataset is not verified; this is a documented source-based
interpretation, not proof of absolute calibration truth. Failed Office1-5 ranges
were rehashed/reused with zero duplicate download. Raw/derived media stay private.

Profiles retain212×200/424×400,32 disparities, block5, LR check and8m maximum Z.
OptiTrack compensates only reference-to-camera motion during offline evaluation;
no GT, firmware pose or recorded pose enters stereo. The nearest-point z-buffer
keeps occlusions and NaN holes; no surface filling, error-based masks or metric
threshold fitting. Static and motion-corrected results are both retained.

## Confirmed defect and changed view

OpenCV4.10 automatic fisheye projection used boundary inversions outside the
forward hemisphere. At212×200 the resulting principal point was outside the
image vertically: y≈−107.2. Actual calibrated D435 points projected entirely
above it.424×400 covered about0.27% with a different angular view. These original
exit0 executions remain preserved, with inadequate reference support.

The repair keeps calibrated stereo rotations and horizontal metric baseline,
and replaces the inferred projection with a centered90° vertical forward view.
This follows the declared view in Intel's
[v2.50.0 stereo example](https://github.com/IntelRealSense/librealsense/blob/v2.50.0/wrappers/python/examples/t265_stereo.py).
The [OpenCV source](https://github.com/opencv/opencv/blob/4.10.0/modules/calib3d/src/fisheye.cpp)
shows the boundary heuristic; no OpenCV/SDK dependency was replaced.
One synthetic superwide forward-ray regression fails on the preserved old code
and passes after repair. Additional tests check common epipolar rows, known
metric Z, direct calibrated remap rays, resize invariance and z-buffer boundaries.

This changes the default KB4 output view. Earlier real-image depth/compute reports
are historical measurements of the former view and cannot reproduce the new
profile byte-for-byte. It is not a claimed speed optimization or a retuned wheel
protocol. The pinhole path, matcher settings and firmware are unchanged.

## Actual results

All pixel errors below use the unmasked common finite support and the
motion-corrected independent reference. More finite pixels mean coverage, not
accuracy. Processing includes resizing; reference decoding/projection/export are
outside that processing timer.

| Run | Profile | Predicted valid | Reference coverage | Common pixels across32 samples | Median abs(mm) | RMSE(mm) | Median signed(mm) | Processing median(ms) |
|---|---|---|---|---|---|---|---|---|
| office1-5 | 212x200 | 68.57% | 52.37% | 529,700 | 236.88 | 767.26 | +160.90 | 8.08 |
| office1-5 | 424x400 | 70.04% | 51.50% | 2,220,682 | 210.05 | 802.92 | +142.23 | 31.92 |
| office1-7 | 212x200 | 68.98% | 52.07% | 541,123 | 259.61 | 801.54 | +200.47 | 7.70 |
| office1-7 | 424x400 | 76.31% | 51.33% | 2,411,008 | 222.47 | 767.57 | +181.25 | 31.62 |

Median absolute sensor differences are210–260mm. Positive median signed error
is142–200mm. Only36.7–43.9% of common pixels lie within10% of reference depth.
The fixed descriptive distance bins also show substantial far-surface errors;
their full counts are in the JSON. Timing compensation changes the aggregate
little. These results do not support an accurate general room-scanning claim,
and do not isolate matcher, sensor, occlusion or calibration error.

Two complete evaluator executions took10.98/11.10s with peakRSS208,236/238,136KiB,
inside120s/1GiB. Before-fix measurements and wrapper JSON suffix failures are
kept separately; repairing wrapper metadata did not rerun or alter arrays.
Current WSL80 tests/skip0 PASS; actual Nano35 processing/budget tests/skip0
PASS_REAL_HW, plus existing C++ synthetic5stream3cycle and Python12 samples per
stream/native lifetime checks. Nano received code only, with no new camera,
calibration/reset, OS/root/BSP changes. Its scoped SSH master was closed.

Private evidence: depth-reference/{extraction-1,extraction-2-header-alias,
evaluation-1,evaluation-2-forward-view,pre-rectification-repair,
projection-audit-1.json,boundary-audit-1.json,rectification-regression-1,
error-strata-1,nano-session-close.json}; nano-final/20261003T100910Z/.
Public aggregates/hashes: [JSON](openloris-depth-reference.json).
Remaining research constraints are natural pose failure labels, diverse scenes,
absolute surface/map truth and fair total compute comparison. This evidence
does not provide an RL entry criterion.
