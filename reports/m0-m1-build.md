# M0 / M1 build evidence — 2026-10-02

M0 PASS. M1 overall remains incomplete until actual streams, recording and
Viewer camera display are verified. Initial Git state was clean. No commits,
pushes, CI, scheduled services or project license decisions were made.

Executed:

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/doctor.py --json
python3 -B scripts/fetch_dependencies.py --offline
bash scripts/build_legacy.sh 2.50.0
python3 scripts/stage_legacy.py
cmake -S . -B build/tools -G Ninja -DREBORN_BUILD_LEGACY_TOOLS=ON
cmake --build build/tools --parallel 2
ctest --test-dir build/tools --output-on-failure
python3 -B scripts/viewer_smoke.py
bash scripts/build_python.sh
```

Original baseline:9 diagnostic tests pass. Final host processing suite:24 tests pass without skips. Baseline SDK, original Viewer, enumeration,
recorder and converter binaries build on GCC 13.3. Four CTests pass
outside the restricted sandbox: native geometry, synthetic5stream bag roundtrip and
injected USB initialization/list failures. The roundtrip validates 12 frames
per image stream,12 pose values and12 gyro/accel values each, including timestamps and exact payloads.
It does not simulate onboard SLAM or validate a real camera.

The restricted sandbox cannot initialize libusb. Originally this produced
segfaults; after patching, it reports `LIBUSB_ERROR_OTHER` without crashing.
Synthetic SDK replay still initializes an SDK context, so that SDK-specific
test needs normal WSL permissions. Sensor-neutral replay will not require it.

The WSLg window `Intel RealSense Viewer v2.50.0` was detected and closed through
WM_DELETE_WINDOW, exit 0. An initial metadata probe missed the reparented window;
recursive traversal corrected the probe. No screenshot or camera pixels were
sent externally. Human visual confirmation and real camera display remain
NOT_TESTED. Python bindings build against Python 3.12 with local pybind11 2.13.6
and one explicit iostream include repair.

Raw logs: `private/build-logs/`, `private/diagnostics/sdk-regressions-host.txt`,
`private/diagnostics/viewer-window.json`. Dependency bytes and SHA-256 values:
`dependencies.lock.json`; staged runtime hashes: `install/legacy-2.50.0/staging-manifest.json`.

The user approved usbipd-win installation and T265-only bind/attach/reconnect.
Installer SHA-256 and Authenticode were valid, MSI exit 0, version 5.3.0 verified.
The boot identity was forwarded at480Mbit/s. Approved T265-only udev owner-only access (mode 0600)
rules were installed. Do not infer runtime fisheye bandwidth from boot mode.
The unchanged official image uploads with the experimental64KiB chunk patch,
but runtime attach still fails and returns the device to boot mode. Delayed,
immediate and separately approved force-bind attempts are recorded as failures.
No root SDK execution or reboot was used. See STATUS.md and docs/known-issues.md.

Latest SDK regression evidence: private/diagnostics/ctest-sdk-final.txt,
private/diagnostics/sdk-python-five-stream.txt. Error-injection tests now require
both the exact expected handled error and exit1, so unrelated failures cannot pass.
