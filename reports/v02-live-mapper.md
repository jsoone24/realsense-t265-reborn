# v0.2 live 3D mapper, ROS2 TF/clock and RViz (WSL desktop)

Date 2026-10-04 KST. Host: WSL2 Ubuntu 24.04 (kernel 6.18.33.2), 5600X/RTX3070, real T265
over the existing WinUSB→USB/IP loopback transport. CPU backend
`opencv-sgbm-cpu/native-depth-cpu + octomap-cpu`, profile `live-desktop`, 424×400 area
resize in the worker, latest-first queue 1–2. Not native Ubuntu, not Nano, no GPU stage.

## Result

The live T265 pose and fisheye stream drives rectified stereo depth, point clouds and a
growing OctoMap, published to ROS2 and shown in a local RViz2 (WSLg, d3d12 → RTX3070
display only). **User visual confirmation: PASS** for the second hand-held session
(trajectory and 3D map grew continuously and resembled the room). This is a qualitative
check, not a map accuracy result.

| Run (private evidence) | Frames in / processed (Hz) | Queue drops | Poses published | Capacity resets | Final map cells | Host age p50/p95 ms | Worker p50 ms | Peak RSS KiB | Checker |
|---|---|---|---|---|---|---|---|---|---|
| v02-live-4, 60 s static, headless | 1800 / 1101 (18.3) | 698 | 7122* | 0 | 2666 | 112.0 / 135.1 | 51.8 | 107,888 | — |
| v02-ros-live-1, 90 s static, RViz | 2700 / 1546 (17.2) | 1153 | 9940* | 0 | 3423 | 80.3 / 97.3 | 55.1 | 145,596 | PASS |
| v02-ros-live-human-1, 150 s hand-held, 500k nodes / 8 m | 4500 / 2152 (14.3) | 2347 | 29934 | **3** | 0 | 90.2 / 120.9 | 66.1 | 178,924 | **FAIL** |
| v02-ros-live-human-2, 150 s hand-held, 2M nodes / 4 m | 4501 / 2130 (14.2) | 2370 | 29938 | 0 | 49,666 | 91.3 / 120.0 | 66.2 | 168,232 | PASS |

\* Before the sensor-time rate-limit fix the pose thread forwarded ~60% of poses; after it,
all 29,938 SDK poses were published at 200 Hz. Source streams in every run: fisheye 30 Hz
per eye with max sensor gap 39.7 ms, pose max gap 5.0 ms, no reversals, SDK drops 0.

Host age = host receive → worker publish. Depth runs at ~14–18 Hz with latest-first drops;
pose delivery is independent of depth (pose publish host latency p95 2.0–3.6 ms).

### Preserved failure and change

Hand-held session 1 integrated frames correctly, but free-space ray nodes exceeded the
500k-node budget about every 45 s; three capacity resets cleared the map and the final
publication was empty, so the checker failed. The user still saw trajectory, voxels and
depth. The live profiles now limit depth/ray range to 4 m — the v0.2 depth study finds
stereo beyond 3–4 m unreliable (`reports/depth-accuracy-v02.md`) — and raise budgets to
2M/1M nodes. Session 2 ended with 333,185 nodes, 9.0 MB OctoMap memory, no reset. The
checker's stamp test was also changed to report subscriber-side single-message drops
(session 1 lost one CameraInfo of 2132) instead of failing on them; the original FAIL is kept.

## ROS2 TF and clock (L3)

Frame tree and topics: `docs/ros2-live.md`. Checks (`tests/check_ros_live.py`) in the
live PASS runs: static `map→t265_world` and `t265_pose→t265_left_rectified_optical`
present; depth/CameraInfo/points stamps identical; depth stamp to nearest pose TF
p50 1.3–1.9 ms (pose period 5 ms); **94.8–99.7 % of depth points land on map voxels**
after the TF chain at the same stamp (same frame/time alignment); map and trajectory grew.

| Clock relation (live, SDK `global_time`, mode `sensor-identity`) | p50 | p95 |
|---|---|---|
| host receive − sensor stamp, pose+frames (ClockMapper) | 3.6–5.5 ms | 17.7–23.6 ms |
| ROS subscriber receive − header stamp, pose TF | 5.3–6.8 ms | 11.2–19.0 ms |
| ROS subscriber receive − header stamp, depth | 99.5–109.6 ms | 122.6–136.8 ms |

Lags were always positive (min 3.96 ms), consistent with stamps not ahead of the host
clock; the SDK's host-clock synchronization accuracy itself is not independently measured.
Paced recordings use `min-offset` mapping; there the sliding minimum changed 11 times
and pose/depth stamps of one frame differed by ~1.3 ms median, a documented limitation.

## Nano compute → WSL RViz (2026-10-04, granted Nano window)

The T265 is on the original Jetson Nano (L4T R32.7.6). The Nano runs SDK, depth, OctoMap and
`StreamSink` (`examples/live_mapper.py --stream-out -`). The result stream goes over SSH stdout to WSL.
There `tools/stream_to_ros.py` republishes it with `RosLiveSink`, so DDS stays on loopback and no LAN service is opened. RViz runs under WSLg.
Only a project-local runtime in one scratch directory was used; there were no Nano installs, sudo or OS changes.
ROS receive lag below includes the **unsynchronized Nano/WSL clock offset**, so it is not a latency measurement.

| Run (private/v02/…) | Depth path | Result | Depth on map voxels | Map cells | ROS lag p50/p95 pose TF, depth (ms) |
|---|---|---|---|---|---|
| nano-ros-live-1 | CPU 212×200 | **FAIL**: relay decoder rejected the empty first map (zero-length array) → fixed | — | — | — |
| nano-ros-live-2 | CPU 212×200 | **FAIL** `trajectory_grew` with a static camera → checker made trajectory growth conditional on >5 cm motion | 83 % | 0→2,505 | 86/97, 386/430 |
| nano-ros-live-human-1 | CPU 212×200, 3 Hz | PASS; user: map partly drawn, "the expected point-cloud image" not clear | 96 % | 0→11,832 | 88/103, 395/437 |
| nano-ros-live-gpu-1 | CUDA SGM8 424×400, 3.2 Hz | PASS (60 s) | 79 % | 0→3,403 | 93/131, 445/488 |
| nano-ros-live-gpu-human-1 | same, 180 s | PASS, but pose TF lag regression (see below) | 82 % | 0→12,034 | 193/**1571**, 485/1540 |
| nano-ros-live-gpu-2 | same, after fix, 90 s | **FAIL** `rviz_window_viewable`: the 2nd capture was scheduled after the mapper exited (harness timing); all other checks pass | 77 % | 0→3,593 | 94/118, 446/484 |
| nano-ros-live-gpu-human-2 | same, fixed code + capture fix, 180 s, hand-held | PASS (both RViz captures FOUND); trajectory 1→612 poses, cloud_map 10,819→543,028 points | 94 % | 0→13,210 | 100/311, 478/534 |

**Native Nano rates.** CPU SGBM ran at about 3 Hz at 212×200 and about 2 Hz at 424×400. The opt-in
`--cuda-stereo-cubin` path (CudaStereo: cuda-remap + census9x7-SGM8 + cuda-mask-depth, worker-thread
owned) ran at 3.78 Hz at 424×400, with median valid fraction 0.52 (30 s, `nano-gpu-live-1`).
Poses were published at 163–175 Hz. GPU SGM is a different matcher from SGBM: its live depth accuracy is not evaluated, and CPU SGBM stays the default.

**Display after user feedback.** The OctoMap voxels (0.12 m) alone did not read as a point cloud.
Two display additions were made:
- `RosLiveSink` publishes `/t265/points` with an intensity field (the rectified left grey level).
- `/t265/cloud_map` is a display-only world-frame accumulation (`PointMap`: 4 cm voxel, newest frame wins, 500k cap with oldest-first trimming, cleared on a new epoch). It is fed by integrated frames and their `T_world_optical`.

OctoMap remains the map of record. RViz shows `CloudMap` in grey, and `MapVoxels` is semi-transparent with box size equal to the live-edge resolution.

In the first GPU human run, accumulation and the 500k-point publish ran on the relay thread. This raised pose TF lag to p95 1.57 s. They now run on a point-map thread with a latest-first queue of 4. On the same recording `on_depth` p50 dropped from 17 to 3.7 ms and `on_status` from 15 to 0.1 ms, and pose TF p95 returned to 118 ms.
In `nano-ros-live-gpu-human-2`, pose TF p95 was 311 ms. That is better than 1.57 s but above the 118 ms of the 90 s rerun. The cause has not been isolated (motion-dependent cloud growth, host load and clock offset are confounded).
The cloud_map exceeds 500k because trimming is amortized at +10 %.
**User visual confirmation of the new display: NOT_TESTED** (pending).

**Nano-native soak (`nano-soak-1`, 20 min).** CUDA SGM8 424×400, MemorySink, static camera.
- No errors, hangs, epoch changes, reversals or capacity resets.
- Depth ran at 3.37 Hz (4,041 frames, 4,039 integrated; latest-first queue dropped 31,952 of 35,994 input frames by design). Poses were published at 164 Hz, with 4,766 pose gaps over 10 ms.
- RSS rose from 124.6 MB to 147.2 MB (138.9 MB at 300 s), growing more slowly over time. OctoMap cells grew from 4,254 to 4,964 over the same period, so a leak is neither established nor excluded.
- Peak thermal-zone temperature was 63 °C (AO), CPU/GPU 54 °C. System used memory was 962 MB → 955 MB.

This was not a 1 h soak and it ran on the Nano only (no WSL display path).


## Reproduce

```bash
python3 -B scripts/run_wsl_live_trial.py --run --seconds 290 --no-viewer --skip-smoke \
  --live-mapper 150 --ros-check --rviz \
  --live-args "--profile live-desktop --resize 424 400 --queue 1" \
  --session private/winusb-transport/NEW
PYTHONPATH= bash scripts/ros_viz.sh python -B tests/check_ros_live.py \
  --recording RECORDING --seconds 36 --rviz --output private/v02/NEW   # hardware-free
```

Needs the user-approved root attach scope and `vhci-hcd` loaded. RViz window evidence
is automatic; human confirmation is separate. Screenshots of real scenes stay private and
were not sent to any external service.
