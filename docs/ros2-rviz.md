# Local RViz2 and visualization messages (v0.2 P1)

A second project-local layer, `.deps/ros-viz/prefix`, sits on top of the base Jazzy
runtime in `.deps/ros/prefix` (see [ros2-jazzy.md](ros2-jazzy.md)). It adds
`tf2_msgs`, `nav_msgs`, `visualization_msgs`, `rviz2` and `rviz_default_plugins`.
Nothing is installed with apt or dpkg. No sudo is used and no system file changes.

## Reproduce
```bash
/usr/bin/python3 scripts/resolve_ros_viz.py metadata   # signed indices -> .deps/ros-viz/meta
/usr/bin/python3 scripts/resolve_ros_viz.py resolve    # -> dependencies-ros-viz.lock.json
python3 scripts/fetch_dependencies.py --manifest dependencies-ros-viz.lock.json --extract
```
- `metadata` downloads InRelease plus `binary-amd64` Packages over HTTPS from
  repo.ros2.org (noble main) and archive.ubuntu.com (noble, noble-updates,
  noble-security; main and universe). It checks each InRelease with `gpgv`: the ROS
  signer must be `C1CF6E31E6BADE8868B172B4F42ED6FBAB17C654`, and Ubuntu indices use
  `/usr/share/keyrings/ubuntu-archive-keyring.gpg`. Each index must match the SHA256
  and size listed in its InRelease.
- `resolve` builds the Pre-Depends/Depends closure of the roots. It skips a
  dependency when the host dpkg database (read-only `dpkg-query`) or the pinned base
  lock already satisfies it. Each deb's SHA256 and size come from the verified
  Packages index. The lock records the host packages it assumed
  (`host_assumed_packages`), the base-layer packages it reused, and any version drift
  between the base layer and the current index. Drift was empty on 2026-10-04.
  Running the resolver twice gives a byte-identical lock.
- The lock depends on this host's dpkg state. On a host with fewer packages
  installed, run `resolve` again so the missing packages are pinned.

Result on 2026-10-04: 65 debs (15,580,308 bytes), plus 24,353,814 bytes of index
metadata. The extracted prefix is about 84 MB. The ROS InRelease SHA256 matched the
one already pinned in `dependencies-ros.lock.json`.

## Launcher
`scripts/ros_viz.sh python ARGS...` or `scripts/ros_viz.sh rviz2 ARGS...` puts the
viz prefix ahead of the base prefix in `PYTHONPATH`, `LD_LIBRARY_PATH`,
`AMENT_PREFIX_PATH` and `QT_PLUGIN_PATH` (for the extracted Qt SVG plugins). It keeps
the same DDS settings as `python_ros.sh`: Fast DDS, `ROS_DOMAIN_ID` 66 (override
with `T265_REBORN_ROS_DOMAIN_ID`), LOCALHOST discovery, no static peers, and
inherited profile/discovery-server overrides removed. ROS logs go to
`private/ros-viz/ros-log`.

In rviz2 mode the launcher also does two things:
- It points `HOME` at `private/ros-viz/home` (override with `T265_REBORN_RVIZ_HOME`),
  so RViz's `~/.rviz2/persistent_settings` stays inside the repository.
- It picks the GL driver from `T265_REBORN_RVIZ_GL`. The default, `auto`, sets
  `GALLIUM_DRIVER=d3d12` when `/dev/dxg` exists and the caller has not chosen a
  driver. The other values are `d3d12`, `software` (`LIBGL_ALWAYS_SOFTWARE=1`) and
  `system` (leave the environment unchanged). Without a GL setting, the host Mesa
  picked llvmpipe under WSLg.

```bash
scripts/ros_viz.sh rviz2 -d config/rviz/t265_live.rviz
scripts/ros_viz.sh python examples/ros_viz_synthetic.py --duration 60   # synthetic feed
```

## Topics and frames (`config/rviz/t265_live.rviz`)
Fixed Frame: `map`.

| Display | Type | Topic / frame |
|---|---|---|
| TF | tf2_msgs/TFMessage | `/tf`, `/tf_static` |
| Trajectory | nav_msgs/Path | `/t265/trajectory` (map) |
| Pose | geometry_msgs/PoseStamped | `/t265/pose` (map) |
| Odometry (disabled by default) | nav_msgs/Odometry | `/t265/odom` (map → t265_pose) |
| Points | sensor_msgs/PointCloud2 | `/t265/points` (left_rectified_optical) |
| MapVoxels | sensor_msgs/PointCloud2, Boxes 0.08 m (live sink voxel centres; transient local) | `/t265/map_cloud` (t265_world) |
| Depth | sensor_msgs/Image 32FC1 | `/t265/depth/image_rect` (+ `/t265/depth/camera_info`) |

The synthetic frame tree is: `map → t265_pose` (dynamic, on `/tf`) and
`t265_pose → left_rectified_optical` (static, transient local). The optical frame
is +Z forward, +X right and +Y down. The live publisher (L2/L3) may rename these;
the config and this table must then change together. Synthetic Odometry sets
covariance[0] to -1 (unknown). It does not claim zero covariance.

## Verification (WSL2 + WSLg, x86, RTX 3070; 2026-10-04)
- `scripts/ros_viz.sh python tests/check_ros_viz_roundtrip.py`: PASS. Two processes
  on the same host exchanged TFMessage (`/tf` and `/tf_static`), PoseStamped,
  Odometry, Path, PointCloud2, MarkerArray, Image and CameraInfo. 58/60 of each
  arrived, and the static TF arrived once. Contents were checked field by field. Fast
  DDS may use shared memory on one host, so this result does not cover LAN.
- `scripts/ros_viz.sh python tests/check_ros_viz_rviz.py --gl {auto,d3d12,system,software}`:
  PASS in all four modes. RViz2 ran under `timeout -s INT 40` while the synthetic
  publisher fed it. Each run checked that:
  - the process was still alive when probed and was stopped by the timeout;
  - the `rviz` node was discovered, and every configured topic had an RViz
    subscriber (TF through RViz's internal `transform_listener_impl_*` node);
  - an X11 window titled `config/rviz/t265_live.rviz - RViz` was viewable at
    1280x800 (`scripts/x11_window_probe.py`, ctypes libX11; it walks below the
    Weston frame);
  - the log had no ERROR, plugin, transform or abort lines.

  GL_RENDERER from `--ogre-log`: `auto`/`d3d12` gave `D3D12 (NVIDIA GeForce RTX
  3070)`; `system`/`software` gave `llvmpipe (LLVM 20.1.2, 256 bits)`. The window
  captures show Global Status Ok, the depth image, the point cloud, voxels, the path
  and TF axes, with RViz's counter at about 31 fps.
- What these checks establish: window creation, delivery to RViz subscriptions, and
  a clean log. A user has NOT yet confirmed the display visually. Nothing here was
  measured on native Ubuntu, Nano, LAN or a live T265.

## Known limits
- One run stopped with SIGTERM while using `--ogre-log` aborted at shutdown with
  `std::system_error: Invalid argument`. The core went to the WSL crash handler. The
  checker stops RViz with SIGINT, and none of those shutdowns aborted.
- `Plugin_OctreeZone.so` has an unresolved dependency on `Plugin_PCZSceneManager`
  (the same packaging as upstream). RViz does not load it.
- The `-dev` packages in the closure come from ROS package metadata. They are
  extracted but not needed at runtime. Their `.so` symlinks may dangle, which is
  harmless.
