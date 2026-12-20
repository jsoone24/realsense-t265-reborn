# Actual Nano relocalization and map-preservation observation

Evidence date:2026-10-02. The physical T265 remained attached directly to the
original Jetson Nano. Collection used the verified librealsense2.50.0/Noble
Python3.12 userspace on its stock BSP. Pose is produced by T265 firmware; the
adapter runs on CPU. No recorded images were substituted for live input.

The initial user-assisted60s motion trial received1,800frames per eye,
12,013gyro/3,854accel/11,915pose samples. Observed sequence gaps/reordering and
source drops were zero; shutdown was clean. Tracker confidence was3 for11,860
poses and2 for55. No relocalization notification arrived. Covering the cameras
was requested, but loss of tracking was not observed; this is not proof of a
successful occlusion/recovery test.

The original SDK's map-preservation flag changes the volatile tracking mode used
at sensor open. Its documentation defines preservation across stop/start as
retaining a map as though it were saved and loaded. We added Boolean tracking
configuration to the same public `SDKSource` API used by processing modules.
Configuration occurs before open; partial failures and close restore the original
host option values. The probe does not import maps or write calibration/firmware
updates. Restoring the flag does not undo maps learned during normal streaming.

With preservation enabled,10s live learning followed by a new20s live session
produced one actual firmware relocalization notification in each session. This
first success is retained separately. A final repetition added explicit option
readback and motion-vector finite checks; its results were:

| Final session | Left / right | Gyro / accel / pose | Real notifications | Consumed pose epochs0 /1 | Option after close |
|---|---:|---:|---:|---:|---:|
| Learning10s |300 /300|2,001 /642 /1,903|1|31 /254|0|
| Revisit20s |600 /600|4,004 /1,285 /3,906|1|42 /543|0|
| Default recovery10s |300 /300|2,002 /643 /1,911|0|epoch0 only|default0|

All final sessions had sequence gaps/reordering/nonfinite values0, source drops0,
no callback error and clean shutdown. Each preservation session reported its
original option restored to0. The actual notifications advanced the public
source from epoch0 to1 and subsequent consumed stereo frames had epoch1 poses.
Native SDK logs independently contained the same event: two log lines represented
one distinct session/timestamp pair, not two physical events.

WSL44unit tests passed without skips, including option validation and rollback
after a partial native failure. Actual Nano23processing/budget/source tests and
C++/Python synthetic SDK replay passed without skips and exited0. No C++ library
or BSP change was needed for these tracking options.

Reproduction, while the approved Nano identity and existing runtimes are available:

```sh
python3 -B scripts/nano_relocalization_probe.py --run --preserve-restart \
  --lab-root <home>/jetpack_resurrection \
  --control-path private/nano-session/master \
  --cpu-evidence private/nano-python/20261002T021144Z/result.json \
  --sdk-evidence private/nano-sdk/20261002T081003Z/result.json \
  --session private/nano-relocalization/new-preserve-restart
```

The runner enforces strict SSH host/board identity, shared local/remote locks,
runtime archive hashes, T265-only USB access, a90s execution timeout,1GiB address
space and a256KiB source archive cap. One process owns the camera. Pose traces,
notifications and SDK logs remain in Nano's owner-only private scratch; only
metadata returns. All collectors and our bounded SSH sessions were closed.

Raw evidence is private/nano-relocalization/{live-motion-1,preserve-restart-1,
preserve-restart-2,default-recovery-1}/ and private/nano-final/20261002T112038Z/.
Exact payload/source/result hashes and sanitized counts are in
[the JSON report](nano-relocalization.json).

This proves actual live event delivery and API behavior on Nano, not position
accuracy, natural loop-closure robustness, live downstream map/GUI recovery or
WSL event delivery. Synthetic buffer invalidation tests remain distinct from
the live epoch observations. Wheel fusion remains BLOCKED: the user explicitly
confirmed that no wheel device or measured input is available.

Primary references, accessed2026-10-02: original
[v2.50.0 T265 documentation](https://github.com/realsenseai/librealsense/blob/v2.50.0/doc/t265.md)
and [tracking-mode/event implementation](https://github.com/realsenseai/librealsense/blob/v2.50.0/src/tm2/tm-device.cpp).
