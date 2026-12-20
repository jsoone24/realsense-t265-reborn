# Optional ROS2/Jazzy adapter

Core modules run without ROS. `t265_reborn.ros` converts an explicitly timestamped
pose into PoseStamped, and rectified Z-depth into a little-endian32FC1 Image.
Pose confidence is reported as metadata, never converted into a zero covariance.
Calibration SHA and the original sensor clock/time remain in replay metadata.

`examples/ros_replay.py RECORDING --frames 30` is bounded and publishes a relative
simulation clock, pose, depth and metadata. Consumers must use simulation time;
this does not synchronize a live hardware clock to ROS wall time. Images use
`left_rectified_optical`, +X right/+Y down/+Z forward. Pose uses the declared
world frame. A production TF/calibration publisher is still needed for consumers
requiring a full robot TF tree.

The process selects Fast DDS, domain66 (override T265_REBORN_ROS_DOMAIN_ID),
LOCALHOST automatic discovery and no static peers. It removes inherited FastDDS
profile/discovery-server overrides for this process only. It opens no external
service intentionally. Network behavior still requires runtime verification.

Verified: ROS-independent pose/quaternion/stamp tests including rotations near pi
and timestamp carry, followed by actual two-process Jazzy replay. The local
subscriber received30 pose, depth, metadata and clock messages, verified32FC1
layout, NaNs,2m median depth, frames and original-clock metadata. The initial
pilot messages were sent before discovery completed. A later repeat received zero
messages, exposing a startup race. The bounded --wait-subscribers option now
waits for all topics and the regression requires30/30 each. This is not a ROS bag implementation.
Raw result: private/diagnostics/ros-roundtrip.json. Robot TF and live
hardware-clock synchronization remain outside this tested adapter.

The96 ROS packages (8.92MB) and four missing Ubuntu runtime libraries (0.35MB)
were hash-checked and extracted under .deps/ros/prefix. No apt/dpkg installation
occurred. The initial packages.ros.org TLS hostname check failed; it was not
disabled. The official repo.ros2.org HTTPS endpoint worked, and its InRelease
signature plus Packages SHA were verified. Exact versions/hashes are pinned in
dependencies-ros.lock.json. scripts/python_ros.sh selects that prefix and the
existing host PyYAML package. This is a tested local runtime, not a complete ROS
development installation or native robot deployment.

Sources accessed2026-10-02: ROS Jazzy documentation host denied automated access;
read the official repository sources instead:
[discovery](https://raw.githubusercontent.com/ros2/ros2_documentation/jazzy/source/Tutorials/Advanced/Improved-Dynamic-Discovery.rst),
[PoseStamped](https://raw.githubusercontent.com/ros2/common_interfaces/jazzy/geometry_msgs/msg/PoseStamped.msg),
[Image](https://raw.githubusercontent.com/ros2/common_interfaces/jazzy/sensor_msgs/msg/Image.msg).


A separate optional calibrated replay now publishes rectified32FC1 depth paired
with CameraInfo. Actual same-host DDS testing received3depth/CameraInfo/metadata/
clock messages each, including all98,304bytes per depth frame, NaNs, equal stamps,
rectified K/D/R/P and sensor-clock metadata. Its sender/context cleanup passes.
This complements the earlier30-message pose replay; it does not claim live-clock
synchronization, robot TF, LAN or Nano ROS. FastDDS shared-memory transport may
serve same-host messages. The complete worker335s/300s task overrun remains
distinct from its1.4395s functional PASS.
[Calibrated DDS evidence](../reports/ros-calibrated-dds.md).
