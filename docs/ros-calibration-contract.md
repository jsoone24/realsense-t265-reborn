# Optional rectified depth CameraInfo

depth_camera_info_fields(result,ros_timestamp_s,frame_id) is ROS-independent.
to_depth_camera_info and to_calibrated_depth construct optional Jazzy real
messages; importing the core or field helper does not need ROS. The latter
returns (Image,CameraInfo) with identical explicit stamp/frame/size.

This CameraInfo describes a derived virtual left pinhole camera whose image
is already rectified. Its K is the returned DepthResult.K, P=[K|0], distortion
is five zero plumb_bob coefficients and R is identity in the rectified optical
frame. A consumer must not treat it as raw T265 fisheye calibration or rectify
the depth again. Original KB4 D and R_rect_left belong to the source calibration
and raw-to-rectified relationship, not this virtual camera's distortion/R.

Coordinates are +X right/+Y down/+Z forward. 32FC1 values are rectified left
Z-depth in metres; invalid values stay NaN. P's last column is zero because
this is the left camera. The right stereo baseline belongs to stereo matching,
not the left depth projection. ROI defaults to full image; no sensor crop or
binning is claimed. Resized/fisheye projection changes come directly from
DepthResult.K and output dimensions, never raw intrinsics copied by assumption.

```python
depth_result = stereo.compute(frame)
image, camera_info = to_calibrated_depth(
    depth_result, explicit_ros_timestamp_s, "left_rectified_optical")
```

Clock mapping remains the caller's responsibility. No helper substitutes ROS
wall time or initializes live hardware. A world/robot consumer also needs a
valid transform tree; CameraInfo does not provide that. If composing calibrated
source transforms, T_pose_rectified = T_pose_left @ blockdiag(R_rect_left.T,1).
The adapter does not invent/broadcast robot TF.

examples/ros_calibrated_replay.py provides a bounded recorded-only path with
a frame cap of1..300. It publishes depth, camera_info,
metadata and relative /clock in a separate localhost ROS domain67 by default.
The original sensor timestamp/clock and source calibration hash remain in
metadata. R_rectified_raw_left and a separate rectified projection SHA are
declared; the source calibration SHA does not pretend to identify a resized
or changed-FOV projection. Clock domains and strictly increasing image stamps
are checked. The example never selects a device or SDK source.

```sh
bash scripts/python_ros.sh examples/ros_calibrated_replay.py \
  private/synthetic-pilot --frames 3 --check-only
```

--check-only serializes/deserializes actual Image/CameraInfo and checks content
without node/rclpy.init/DDS. The new publisher transport branch is unverified;
an existing uncalibrated ROS replay roundtrip is separate evidence. For a worker
worktree, use an explicit Python path selecting its src before importing; the
Lead's private runner shows the exact tested command.

Tests use corrected forward StereoDepth K/R metadata and a known2m fixture.
Four new tests and88 full regressions passed with real extracted Jazzy messages.
They establish message semantics, not depth accuracy, ROS robot deployment,
native Ubuntu support, live clock synchronization or physical TF validity.
CameraInfo semantics were checked against the pinned extracted sensor_msgs
CameraInfo.msg; its content hash and tested dependencies are in the report.
Official interface: https://github.com/ros2/common_interfaces/blob/jazzy/sensor_msgs/msg/CameraInfo.msg

No OS package/install/SDK/hardware/Nano access or download occurred. Packaging
snapshots are unchanged. See reports/ros-calibration-contract.md and JSON for
scope, private evidence, source hashes and exact test/example commands.
