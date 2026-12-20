# Scope

The core accepts calibrated stereo frames and optional poses. It supports replay, disparity-to-depth conversion, bounded mapping and evaluation. SDK-specific code stays behind a source adapter. Consumers can use the geometry header separately.

A CPU replay must produce inspectable output without initializing a camera, ROS or CUDA. Optional backends must identify themselves. Pose confidence is not a calibrated covariance. Evaluate tracking against an independent reference. See the [feature matrix](docs/feature-matrix.md) and [evaluation protocol](docs/research/evaluation_protocol.md).
