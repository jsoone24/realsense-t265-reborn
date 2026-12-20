# Stable research interface (schema 1, v0.2)

Research projects (B depth, C integrity, D view selection) use these artifacts and
APIs instead of private evidence layouts or internal modules. Changes to a schema bump
`schema`; old readers must reject unknown schemas. Firmware pose is never depth ground
truth; D435/OptiTrack references belong to the dataset, not to these artifacts.

| Artifact | Producer | Format / contract |
|---|---|---|
| Neutral stereo recording | `recording.Recorder` / `RecordingSource`, `examples/replay.py --write-recording`, `tools/openloris_neutral_record.py` | directory: `session.json` (schema 1, calibration + SHA256), `frames.jsonl` journal, per-frame `NNNNNN.npz` (uint8 `left`/`right`), per-frame SHA256, stereo-aligned `pose`, attached `imu`, `receive_ns`, `provenance`. `RecordingSource(path, allow_partial=True)` recovers complete prefixes. Not a lossless full-rate pose/IMU archive. |
| Factory calibration | `export.write_calibration` (`live_mapper.py --export-artifacts` → `artifacts/calibration.json`), `Calibration.as_dict()` | KB4 intrinsics `K_left/K_right`, `D_left/D_right` (k1..k4), `T_right_left`, `T_pose_left` (T_destination_source, row-major, metres), image size, `distortion`, `calibration_sha256` (exact serialized values). With the SDK source, `imu.gyro` / `imu.accel` add the SDK-reported motion intrinsics (`data` 3×4, `noise_variances`, `bias_variances`) and `T_pose_imu`, `T_left_imu`; absent values are omitted, never guessed. |
| Firmware pose trajectory (full rate) | `export.PoseLog` via `LiveMapper(pose_observer=...)` → `artifacts/poses.csv` | `# schema,1` then `sensor_s, clock, epoch, sequence, confidence, receive_ns, x_m..z_m, qx..qw (xyzw), v*, a*, w*, alpha*, mapper_confidence`. Every pose seen (not rate-limited); `confidence` is the vendor category, not covariance; `epoch` increments on reset/relocalization/discontinuity. |
| Pose discontinuity events | `export.write_events` (`live_mapper.py --export-artifacts` with the SDK source → `artifacts/events.jsonl`) | one JSON line per epoch start (`epoch`, `reason`: SDK relocalization notification / larger pose-time reversal / clock-domain change / caller discontinuity, `receive_ns` host monotonic), `device_removed`, and a `summary` with dropped late poses. Join with `poses.csv` by `epoch`. Firmware `enable_pose_jumping` stays at the device default unless `SDKSource(tracking_options=...)` sets it. |
| Raw IMU metadata | `export.ImuLog` via `LiveMapper(frame_observer=...)` → `artifacts/imu.csv` | `stream, sensor_s, clock, sequence, x, y, z` (SI). Samples delivered with stereo pairs; trailing samples after the last pair may be missing; inspect `sequence` gaps. |
| DepthResult | `depth.StereoDepth.compute` (and optional backends with the same contract); `export.save_depth` → `.npz` | `depth` Z metres in the rectified left camera (NaN invalid), `valid`, rectified `K`, `R_rect_left`, `baseline_m`, `backend`; corrected disparity `x_left − x_right − (cx_left − cx_right)`. |
| Point cloud / map export | `export.write_ply` (`last-cloud-rectified-optical.ply`, `map-voxel-centres.ply`), `pipeline.run` `occupied.xyz`, `stream` records | binary little-endian float32 xyz PLY with frame comment; map voxel centres in `t265_world` with resolution comment. |
| Live result stream | `stream.StreamSink` / `stream.read_records` | `T2S1` framed records (start, pose, f16 depth, map, status), no pickle; see docs/ros2-live.md. |
| Firmware loopback input | patch0008 + `tools/t265_wheel_loopback.py` (SDK bag of raw fisheye/IMU → physical firmware → new poses) | input: SDK 2.50-compatible bag with fisheye 1/2, gyro, accel; output: new firmware poses with original raw hashes; see docs/adr-007-firmware-loopback.md and docs/adr-009-public-wheel-firmware-experiment.md. Requires the physical T265 and the hardware owner. |
| ROS2 topics/TF | `ros_live.RosLiveSink` | docs/ros2-live.md (frames `map`, `t265_world`, `t265_pose`, `t265_left_rectified_optical`). |

Stability promise for v0.2: these names, fields and units stay; additions are new
optional columns/files. Tests: `tests/test_export.py`, `tests/test_live.py` (stream),
`tests/test_pipeline.py` (recording). Platform-internal modules (`private/` layouts,
`experiments/`, frozen research modules listed in docs/research-boundary.md) are not
part of this interface.
