# ROS2 live TF tree and clock contract (v0.2)

`examples/live_mapper.py --ros` publishes through `t265_reborn.ros_live.RosLiveSink`.
View with `scripts/ros_viz.sh rviz2 -d config/rviz/t265_live.rviz` (Fixed Frame `map`).
Discovery stays LOCALHOST on domain 66 (override `T265_REBORN_ROS_DOMAIN_ID`); no LAN
service is opened.

## Frames

All transforms are `T_parent_child` (maps child coordinates into the parent).

| Parent → child | Kind | Definition |
|---|---|---|
| `map` → `t265_world` | static | REP-103 rotation: ROS x = −T265 z, ROS y = −T265 x, ROS z = T265 y; same origin |
| `t265_world` → `t265_pose` | dynamic `/tf` | firmware `T_world_pose` (SDK pose frame: +X right, +Y up, +Z backward) |
| `t265_pose` → `t265_left_rectified_optical` | static | `T_pose_left @ inverse(R_rect_left)` from the SDK extrinsic and the StereoDepth rectification |
| `t265_pose` → `base_link` | static, optional | only when the caller supplies a measured `T_pose_base`; never guessed |

`t265_world` is the firmware's gravity-aligned world of the current pose epoch. After a
relocalization/reset epoch change the path is cleared and the map restarts; separate
worlds are not stitched. The map cloud (`/t265/map_cloud`) and trajectory are expressed
in `t265_world`; depth image, CameraInfo and `/t265/points` in the rectified optical frame.

## Topics

`/tf`, `/tf_static` (transient local), `/t265/pose` (PoseStamped), `/t265/trajectory`
(Path, transient local), `/t265/depth/image_rect` (32FC1 Z metres, NaN invalid) +
`/t265/depth/camera_info` (rectified: D=0, R=I), `/t265/points` (PointCloud2 xyz),
`/t265/map_cloud` (PointCloud2 voxel centres, transient local), `/t265/status` (JSON).
Depth, CameraInfo and points of one frame carry the identical stamp.

## Clock

The isolated SDK 2.50 reports T265 frames in `global_time`, a host-synchronized
system-clock domain. `ClockMapper(mode='auto')` keeps that time unchanged
(`sensor-identity`) when the first observed lag is under 1 s, so ROS stamps equal the
sensor's mapped exposure/pose time on the host wall clock (no `/clock`, no
`use_sim_time`). Other domains (e.g. paced recordings) use the sliding-window minimum of
host-receive minus sensor time, reported as `min-offset`.

Measured relations are reported, not assumed: `clock.receive_lag_ms` (host receive −
stamp), `clock.lag_trend_ms_per_min` (drift of that relation), and in
`tests/check_ros_live.py` the ROS subscriber receive time − header stamp per topic,
the depth-stamp distance to the nearest pose TF, and the fraction of depth points that
land on map voxels after the TF chain at the same stamp. See `reports/v02-live-mapper.md`
for values. The SDK's own host-clock synchronization accuracy is not independently
measured; a hardware time reference would be required for that.

## Edge compute, local display (stream relay)

To keep DDS on loopback when another host computes, `examples/live_mapper.py
--stream-out -` writes `t265_reborn.stream` records (pose, float16 depth at
`--stream-depth-hz`, map voxel centres, status; no pickle, bounded sizes) to stdout, and
`tools/stream_to_ros.py` republishes them through the same `RosLiveSink` on the display
host. Over SSH: `ssh jetson '... live_mapper.py --stream-out - ...' | scripts/ros_viz.sh
python tools/stream_to_ros.py`. Stamps are produced on the edge host (its ClockMapper);
the display host does not re-stamp. A recorded replay through the pipe passed the same
checker on an isolated domain (63 MB for 169 frames at full depth rate). Run concurrent
ROS checks on distinct `T265_REBORN_ROS_DOMAIN_ID` values; the checker fails when more
than one publisher node is present.
