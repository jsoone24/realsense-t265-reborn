# ADR015 — Explicit forward fisheye view and independent depth reference

Date:2026-10-03. Decision: retain public StereoDepth/native stereo reuse and
calibrated rectification rotations; choose a centered, declared forward FOV for
KB4 rather than boundary-derived automatic projection.

A bounded long Office D435 reference experiment found212×200 had no projected
reference support and424×400 about0.27%. The automatic projection moved the
optical axis out of the small image. Boundary inversions crossed the forward
hemisphere. Frozen source/measurements and a before-fail/after-pass synthetic
ray regression establish this geometry defect.

The default is90° vertical, derived from the pinned Intel stereo example, with
an explicit fisheye_fov_degrees argument constrained to30–120°. Focal length
scales with image height, and center follows pixel-center resizing. Stereo
R1/R2 and metric translation remain calibrated; pinhole behavior is unchanged.
Unsupported translation fails rather than inventing an axis. Maps still mark
out-of-source pixels invalid. This is a declared view choice and changes
historical KB4 depth output; it is not quality-neutral downsampling or a fitted
accuracy gain. No angle sweep or wheel score retuning was performed.

The independent reference uses original D435 units/calibration/rig transforms
and timestamped OptiTrack only at evaluation time. A source Header alias defect
requires an explicit exact publisher-code proof; raw Headers/pixels are not
rewritten. Default parsing rejects conflicting frames. Actual dataset publisher
commit/full object hash are not verified. Rasterization is a public nearest-Z
buffer with NaN holes, usable without SDK/ROS/GUI; it does not invent surfaces.

Long Office1-5/7 now have about52% reference support. Sensor differences remain
large, so absolute accuracy remains NOT_ESTABLISHED. Reports preserve both
pre/post measurements, all extraction failures and descriptive distance bins.
Current80 WSL/35 actual Nano CPU tests pass, including calibrated rays, known
metric depth, resize and z-buffer boundaries. No camera/OS/firmware changes.
See [measurements](../reports/openloris-depth-reference.md) and
[API](api.md). Wheel SCENE-DEPENDENT is unchanged.
