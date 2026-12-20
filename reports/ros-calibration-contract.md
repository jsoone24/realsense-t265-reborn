# Rectified depth CameraInfo contract

2026-10-03. Optional ROS2 Jazzy adapter, synthetic/recorded input only.
PASS_RECTIFIED_CAMERAINFO_CDR_CONTRACT:4new tests/skip0 and88 full tests/skip0
(0.996s), plus3-frame recorded example check-only
(0.293s,exit0). Each capped at120s/1GiB,1thread.

The prior adapter emitted depth Image without matching CameraInfo. The new
pure fields helper and optional real-message helpers describe an already-
rectified virtual left camera: K=DepthResult.K, P=[K|0], D=five zero plumb_bob
coefficients and R=identity in left_rectified_optical. Image and CameraInfo use
the same explicitly mapped stamp/frame/size. No raw KB4 coefficients or raw
rectification rotation is applied again. No stereo right-camera baseline is
inserted in the left-camera P translation.

Tests use actual corrected90degree KB4 StereoDepth metadata at212x200
(focal100,cx105.5,cy99.5) with a non-identity original rectification rotation,
plus a known2m synthetic pinhole depth. Forward-ray projection, raw versus
virtual-camera distinction, invalid geometry/time/frame and actual Jazzy
Image/CameraInfo CDR roundtrip preserve K/P, dimensions, NaN pixels, ROI,
encoding and stamp carry. No node/rclpy.init/DDS/network/device was initialized.

The new optional example emits Image/CameraInfo/metadata/relative simulation
Clock in its publishing branch; that new DDS path is NOT_TESTED. Its
--check-only path was executed on3 neutral Recorder frames, validating real
message serialization with no DDS. It retains original sensor clock/time,
source calibration hash and original raw-to-rectified rotation separately
from the rectified projection hash. Source clocks/stamps must remain one
domain and strictly increasing. Robot TF and live clock synchronization
are not guessed or implemented. Existing ROS replay transport PASS remains
earlier separate evidence and was not repeated.

ROS adapter SHA256 740e3e905b22a922ef3f031d5e75e0482266409ce7ad294e02ec7f77d0236f43.
CameraInfo.msg SHA256 1fced83678f5f2708aff8540987594692452de9f0b43905ce3bfba689226f3aa.
Fixture manifest SHA256 059575c4d6588e4980d3d30b3a574ab9e6a23f15f9b5c9e70f85d2e2539611c9.
Exact commands, input/source/result hashes and first uncapped runner evidence
are in the JSON report/private directory. Packaging files and snapshots,
core/depth/geometry/TM2/SDK/hardware/main state remained untouched.
No tracking/depth-accuracy improvement, native Ubuntu/Nano or hardware support
is inferred. Documentation:docs/ros-calibration-contract.md.
