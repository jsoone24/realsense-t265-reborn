# Actual Nano firmware loopback and live recovery

2026-10-02, original Jetson Nano, stock BSP/kernel with isolated Noble runtime,
librealsense2.50.0 plus patch0008. **PASS for the bounded same-camera experiment.**
The Nano itself recorded a new five-second SDK bag, replayed it on the host,
forwarded its raw samples into T265 firmware for eight seconds, then returned
to five-second live capture. Images stayed in a private0700 Nano scratch;
only measurements returned through the authenticated SSH session.

| Stage | Left / right | Gyro / accel | Pose | Shutdown |
|---|---|---|---|---|
| Local live capture |148 /148|997 /320|892|PASS|
| Host SDK reference |148 /148|997 /320|892|PASS|
| Firmware raw-input playback |148 /148|997 /320|891|PASS|
| Subsequent live recovery |149 /149|997 /320|906|PASS|

Both firmware image streams matched the reference count, byte count and rolling
FNV1a64 checksum, each100,403,200 image bytes. Raw IMU counts also matched.
Recorded pose was filtered from the input; the firmware produced new pose.
All stages reported zero observed sequence gaps, reordering, nonfinite fields
and hardware-error notifications. Firmware pose timestamps were normalized to
the device clock, and subsequent live pose recovered. These are functional
checks; no absolute accuracy, deterministic pose replay or continuous recording
claim follows.

The first attempt retained **FAIL** evidence: raw loopback echoed the data and
produced pose, but timestamps approximately doubled the host epoch and later
live pose was absent. SSH expired near the wrapper's end; the remote metadata
was recovered under identity/hash/ownership checks and also exposed a generated
report SyntaxError. A second run failed its initial capture with pose absent.
We fixed both the shared device timeline and script preflight, rebuilt the
actual ARM64 SDK, then performed one approved normal volatile SDK reset before
the successful third trial. Failed records/logs remain private; neither failed
trial is counted as a successful session. OS, BSP, root permissions, calibration
and permanent firmware were unchanged.

Reproduction uses the existing approved SSH master and verified CPU/SDK runtime
evidence; the probe validates generated shell/Python before touching hardware:

```bash
python3 -B scripts/nano_loopback_probe.py --run \
  --lab-root /path/to/jetpack_resurrection \
  --control-path /absolute/path/to/authenticated/master \
  --cpu-evidence private/nano-python/<successful-run>/result.json \
  --sdk-evidence private/nano-sdk/<new-successful-run>/result.json \
  --session private/nano-loopback/<new-run>
```

The remote timeout is120s, address-space limit1GiB, and required free scratch
space768MiB. `--reset-runtime-once` is off by default and requires the applicable
normal-device-reset authorization. No password is saved by the probe. Input bag
SHA-256, source/runtime hashes and anonymous measurements are in
[the JSON](nano-firmware-loopback.json); raw evidence is
`private/nano-loopback/local-record-3-device-clock/` and
`private/nano-sdk/20261002T081003Z/`. See [ADR007](../docs/adr-007-firmware-loopback.md).

Host regressions passed five CTests, Python38 tests without skips, SDK Python
12-sample-per-stream replay/source release, actual WSL bag three-cycle exact
replay, and packet ASan/UBSan (leak detection disabled because of sandbox ptrace
constraints). Actual Nano also passed packet/C++/Python SDK tests. WSL live
firmware loopback, long playback and arbitrary external bags remain NOT_TESTED.

Before commit, the CLI/test build was explicitly gated to the2.50.0 TM2 backend:
current2.58.4 removes that public C++ type. Both CLI builds and three-cycle real
bag replays passed after the gate; ARM64 CLI also rebuilt. The measured Nano SDK
archive predates this equivalent compile boundary, with the same raw forwarding
and timeline implementation.
