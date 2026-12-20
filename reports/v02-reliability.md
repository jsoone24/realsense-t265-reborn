# v0.2 reliability on the WSL desktop (real T265)

Date 2026-10-04 KST. WSL2 Ubuntu 24.04 (6.18.33.2), real T265 on the Windows desktop via
the WinUSB→USB/IP loopback transport (ADR-005), isolated SDK 2.50, CPU backend. All
sessions are bounded (`scripts/run_wsl_live_trial.py`); evidence is private under
`private/winusb-transport/v02-*`. The host was shared with other projects' CPU/GPU jobs;
load is recorded where it mattered. Not native Ubuntu, not Nano.

| Test | Result | Evidence / numbers |
|---|---|---|
| Repeated start/stop | **PASS 10/10** | `v02-startstop-1`: ten full live-mapper sessions (SDK open/stream 10 s/close), each 300 frames, ~1,907 poses, 0 errors, 0 threads left, 11.0–11.4 s wall; plus 3×5 s C++ smoke cycles in other sessions |
| SDK hardware reset → re-enumeration (separate process, not streaming) | **PASS 3/3** | `v02-reset-1`: boot 03e7:2150 → SDK RAM firmware upload → runtime 8087:0b37 → re-attach (38.6 s each) → 5 s smoke, 5 streams, gaps 0 |
| Cold boot (device power-up in boot mode) automatic upload | **PASS** in every session that started in boot mode | `v02-live-4`, `v02-reconnect-2` (start and reconnect), `v02-reset-live-2` (start and reconnect): boot→runtime 23.8–56.2 s (longest under load ~60) |
| Physical cable pull during live mapping, #1 | **FAIL (preserved)** | `v02-reconnect-1`: the Windows worker forwarded NO_DEVICE only as URB status, so the vhci port stayed attached and recovery never started; mapper ended cleanly after the 20 s stereo timeout |
| Physical cable pull, #2 (after worker presence monitor) | **PASS** | `v02-reconnect-2`: DEVICE_LOST → kernel disconnect → mapper exit → device back in 4.6 s → boot upload → re-attach → 40 s mapper, 0 errors; 77.5 s loss→recovery |
| Live in-process SDK reset, #1 | detection **PASS**, recovery **FAIL (preserved)** | `v02-reset-live-1`: SDK device-removed callback ended the mapper 2.02 s after the reset call (was 20 s); recovery failed because Windows worker start-up took 11–15 s under host load ~90 (module import over `\\wsl.localhost`) and every 5 s identity probe timed out |
| Live in-process SDK reset, #2 (30 s probe/attach timeouts) | **PASS** | `v02-reset-live-2`: removal detected in 1.96 s, device back 17.7 s, upload 35.4 s, re-attach, 40 s mapper 0 errors; 119 s loss→recovery at host load 40–60 |
| 1 h soak #1 (static camera, ROS publishing) | **FINISHED, with findings** | below |
| 1 h soak #2 (after the Path fix), host load ~40 | **FAIL (preserved)** | `v02-soak-2`: after ~110 s, 160 pose gaps >10 ms (max 644 ms), six small backward pose timestamps treated as resets (6 epochs, 5 map clears), then the video stream stalled and the mapper ended on the 20 s timeout with the device still attached. Changes: ADR-017 (drop small reversals, `--restart-on-stall`) |
| Soak #3 opening smoke | **FAIL (preserved)** | device left video-dead (IMU/pose only) after the soak #2 stall; one approved SDK reset restored video |
| 1 h soak #3b (ADR-017, `--reset-on-stall 2`, full-rate pose log), load median 12.7 | **FAIL (preserved)** | three segments of 457/604/167 s each ended in a video stall; two automatic reset recoveries (646/233 s). Pose delivery itself was nearly complete (182–196 Hz by receive time, 0.05 % sequence loss), but SDK `global_time` stamps jumped +644 ms and back 0.53 s (7/5/2 false epochs) |
| Device hardware clock probe (`--sdk-global-time off`) | **PASS** | `v02-hwclock-3`: 3,946 poses over 20 s, intervals 4.995–5.0 ms, 0 reversals, 0 missing; ClockMapper min-offset lag p50 5.9 ms; device–host drift ≈ −14.8 ms/min tracked by the sliding minimum |
| 1 h soak #4 (device clock, worker ABOVE_NORMAL, `--reset-on-stall 1`), load median 18.4, max 26.6 | **FAIL (preserved)** | after the user's third replug: cold-boot upload 39.2 s, smoke PASS; segment 1 stalled at 104 s (pose coverage 83 %), automatic reset recovery (275 s, last approved reset 10/10); segment 2 stalled at 204 s (211 pose gaps >10 ms, 185 frame gaps >50 ms); no reset budget left |

Approved hardware resets used: 10 of 10 (four of them restored a video-dead device after
load-induced stalls). User physical replugs: 3.

## Soak #1 (`v02-soak-1`, 3,602.7 s, host load median 4.9, max 6.5 on 12 threads)

- No error, crash or hang; all threads stopped; detach and transport exited 0; no capacity
  reset, no epoch change; map ended at 13,612 cells / 64,494 nodes / 1.7 MB.
- SDK streams over the hour: fisheye 29.97 Hz (107,885 / 107,879 frames), pose 199.4 Hz
  (717,976, all published), gyro 199.0 Hz, accel 63.9 Hz. SDK stereo pairing drops 76;
  sensor gaps up to 133 ms (frames) and 110 ms (pose) in the sampled tail.
- Depth processing 12.0 Hz mean (per-minute 5.2–19.2 Hz) with latest-first queue max 1
  (64,762 drops by design); host age p50 94 ms, p95 327 ms.
- **Finding:** pose publish host latency p95 176 ms (2–4 ms in short runs). The pose thread
  rebuilt a Path of up to 20,000 poses every 0.5 s. Fixed: motion-decimated appends, Path
  published at ~1 Hz from the status thread, capacity 5,000. Soak #2 checks the fix.
- RSS 130 → 191 MB (peak 204 MB); slope fell to 11 MB/h in the second half.
- T265 temperatures: ASIC 48.6 → 51.2 °C (max 54.9), motion module 38.5 → 42.5 °C.
- Clock (SDK `global_time`, identity mapping): host receive − stamp p50 −2.4 ms, min −5.8 ms,
  drift +0.17 ms/min. Over an hour the SDK's host-time estimate ran up to ~6 ms ahead of
  the receive time, so its synchronization is only a few-millisecond agreement.
- Whole-GPU samples (foreign jobs, mapper used no CUDA): util median 44 %, 1.7–3.7 GiB, ≤70 °C.
- Gap statistics in this run came from bounded tail samples; whole-run gap counters were
  added afterwards (`pose_gaps_over_10ms`, `frame_gaps_over_50ms`, `max_sensor_gap_ms_whole_run`).

## SDK global_time under USB/IP latency

The TM2 backend (librealsense 2.50 `tm2_sensor::time_sync`) asks the device for its time
every 500 ms and accepts a new device→host offset only when the USB round trip is below
0.25 ms, but forces acceptance after three slow tries at start. Over USB/IP the round trip
is rarely that short, so the offset starts wrong and occasional updates move it by
hundreds of milliseconds: `global_time` stamps jumped +644.4 ms and back ~0.53 s while
device sequence numbers and receive intervals stayed regular. Earlier "pose gaps" of
110–644 ms in timestamp terms were these jumps, not lost data. `SDKSource(global_time=False)`
uses each frame's `FRAME_TIMESTAMP` metadata (device clock) and lets ClockMapper map it to
host time (ADR-017 addendum). Soak #1's −5.8 ms "stamps ahead of receive" belongs to the
same mechanism.

## Correction: pose loss must be measured in device time (2026-10-04)

In librealsense 2.50's TM2 backend the pose `frame_number` is a host-side counter
(`frame_num++`), so consecutive pose sequence numbers do not show device-side loss. The
earlier "0.05 % sequence loss" statements for soak #3b are withdrawn. Device-time slot
coverage of the full-rate pose logs (unique 5 ms slots / span):

| Run | Clock | Video streaming | Host load | Pose coverage | Backward steps |
|---|---|---|---|---|---|
| `v02-hwclock-3` (20 s) | device | no (video-dead device) | ~14 | 100.0 % | 0 |
| `v02-reset-live-1` (19 s) | global | yes | moderate | 96.3 % | 0 |
| `v02-soak-3b` segment 1 (456 s) | global | yes | ~13 | 97.0 % | 7 |
| `v02-soak-3b` segment 2 (603 s) | global | yes | ~13 | 98.0 % | 4 |
| `v02-soak-4` segment 1 (102 s) | device | yes | ~20 | 83.4 % | 8 (max 0.63 s) |

The 105–110 ms holes appear with continuous host receive intervals, so whole runs of pose
messages are missing, and backward steps of 0.53–0.63 s appear in device time as well.
The global_time jumps described above therefore are at least partly delivery loss and
reordering made visible, not only the offset estimator. Video also loses frames
(`frame_gaps_over_50ms` 149 in 102 s, device frame IDs). Pose v0.1 "gaps 0" checks
used the same host counter; v0.1 judgments are not changed, but pose completeness on
this path is only established by device-time coverage.

## WSL transport sensitivity to host load

Under heavy load from other projects (load average 40–90), the same WSL path delivered
only ~85 Hz of poses with gaps up to 644 ms (`v02-reset-live-2`, by SDK sequence numbers),
versus 193 Hz with no sequence gaps at lower load (`v02-reset-live-1`). Worker start-up
time also grew from <5 s to 11–15 s. This is a property of the Windows-hosted USB/IP
bridge, and a reason to complete the native Ubuntu validation (BLOCKED: no bare-metal host).

## Soak #5b: 1 h PASS on a quiet host (current code)

`v02-soak-5b`, started 15:02 KST after a coordinated quiet window (another session paused
its CPU batch). The device was video-dead at start; the trial's first segment stalled in
22 s and one approved reset recovered it (reset 11 of 20). The measured segment then ran
**3,676 s with no error, hang, epoch change or capacity reset**, host load median 2.95
(max 4.0), device clock (`--sdk-global-time off`), worker ABOVE_NORMAL, ROS publishing.

| Metric | Value |
|---|---|
| SDK streams | fisheye 29.98 / 29.98 Hz, pose 200.06 Hz, gyro 200.08 Hz, accel 64.2 Hz |
| Pose device-time coverage | 99.95 % (735,402 poses; 3 gap events, max 644 ms); 10 late poses dropped |
| Frame gaps >50 ms (device time) | 12 |
| Depth processing | 20.2 Hz mean (per-minute 16.3–22.1), latest-first queue max 1 |
| Host age p50 / p95 | 74.9 / 94.3 ms |
| Pose publish host latency p50 / p95 / max | 1.29 / 2.07 / 22.3 ms (soak #1: p95 176 ms before the Path fix) |
| RSS first / last / peak | 137 / 147 / 171 MB, no upward trend |
| T265 temperature | ASIC 45.5 → 49.8 °C (max 51.6), motion module 35.0 → 39.5 °C |
| Map | 15,509 cells at end, no capacity reset |
| Clock | device clock ≈ host + 52 ms, drift −0.95 ms/min, tracked by ClockMapper min-offset |
| ROS published | 735,402 TF/pose, 74,340 depth/CameraInfo/points, 3,574 map clouds |
| GPU | whole-device util median 96 % from foreign jobs; mapper used no CUDA |

Aggregate JSON: `reports/v02-soak-5b-summary.json`.

## Soak conclusion on the shared WSL host

Two full hours on quiet hosts passed (soak #1 at load ~5 with the old code, soak #5b at
load ~3 with the current code). Every soak attempt with host load ≥12
(other projects' CPU jobs) ended with a video stall within 2–10 minutes, preceded by pose
and video loss on the USB/IP path; the device then stays video-dead until an SDK reset or
replug. Detection and automatic reset recovery work, but continuous operation on this
path requires a lightly loaded host. A long soak on native Ubuntu (no USB/IP bridge) or on
an idle desktop remains to be done.

## Not covered

Native Ubuntu and Nano reliability; GPU memory over a soak with a CUDA backend (the live
mapper runs CPU by default); soak with continuous motion; long runs on an idle host.
