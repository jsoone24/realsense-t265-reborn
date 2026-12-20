# ADR-002: isolated compatibility backend on a modern host

2026-10-02. Accepted for v0.1, hardware qualification incomplete.

The old 2.50.0 API provides T265 features removed from current upstream. The
2.58.4 source changes internal `device_info` from `create(ctx, notifications)` /
`get_device_data()` to `create_device()` / `get_address()` / `is_same_as()`.
Its `device` constructor now takes a `device_info`, not the old context/backend
group. TM2 also depends on tracking-specific options, extensions, firmware
initialization and callbacks. A source copy is therefore not a forward port.

We choose a maintained, patched compatibility backend, compiled on Ubuntu 24.04
with GCC13, and rebuilt Python3.12 bindings with pybind11 2.13.6. The current
2.58.4 SDK is separately built for comparison/coexistence. Its original binary is
preserved locally; the maintained build now applies the shared playback fix below. This does NOT
make 2.58.4 enumerate T265, nor establish upstream acceptance of these patches.
A complete forward port remains future work, not a version-number claim.

`python_legacy.sh` and `run_legacy.sh` select an explicit prefix. Never import two
pyrealsense2 variants or load both librealsense libraries into one process: they
share public symbol names and ABI assumptions. Use separate applications and
sensor-neutral NPZ/JSON recordings to cross that boundary. Geometry, OctoMap,
verification and rendering do not import pyrealsense2. No universal plugin or
per-module process infrastructure is required.

Original C++ and Python SDK APIs remain available, including localization maps,
static nodes, relocalization options and wheel odometry. Their presence is not
hardware parity; see feature-matrix.md. The new `SDKSource` converts device or
SDK recordings into the same `StereoFrame` contract used by `RecordingSource`
and `SyntheticSource`. It refuses missing calibration rather than inventing
camera-to-pose transforms. ROS2 is an optional consumer of that contract.

Evidence: isolated SDK/Viewer builds, current upstream build, C++ synthetic bag
payload roundtrip, Python3.12 import and 12 stereo/pose pairs through the adapter.
Raw logs: private/diagnostics/python-sdk-roundtrip-final.json and
sdk-regressions-extrinsics.txt. Modern enumeration is a separate CLI check;
other camera hardware and native Ubuntu remain unqualified. WSL live T265 now
passes bounded five-stream and original Viewer checks through ADR-005's transport.

During integration, the SDK software device registered video extrinsics but
not motion/pose extrinsics before delivery. The recorder consequently omitted
pose transforms. Patch 0005 registers those streams identically to video;
synthetic bag replay now exercises the actual extrinsic lookup. No fallback
identity transform hides the defect.

The real WSL five-second bag exposed the same reader defect in unmodified2.58.4:
three opens yielded1x/2x/3x callbacks with reordered timestamps. Legacy patch0006
also applies to2.58.4; `build_modern.sh` applies it idempotently rather than keeping
a second implementation. After rebuilding, all three opens yield exactly the
live counts (149/149 fisheye,997 gyro,320 accel,898 pose). The original binary,
failed observations and fixed-library hash are retained. See
reports/wsl-live-recording.json. This repairs recording input, not T265 discovery.
