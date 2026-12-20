# Validation ledger — 2026-10-02

This is an unreleased local implementation. v0.1 is incomplete because live T265
and original feature/Viewer gates remain blocked. Commands and raw logs stay in
ignored private/. Public reports contain synthetic/anonymous results only.

| Check | Result | Evidence |
|---|---|---|
| Original diagnostic tests/doctor |9 PASS; doctor is discovery only |private/diagnostics/resume-tests.txt, resume-doctor.json |
| Current Python CPU contracts |25 tests PASS, no skips |private/diagnostics/resized-source-tests.txt |
| C++ installed API consumer |configure/build/run PASS |private/build-logs/consumer-*, private/diagnostics/installed-cpp-example.txt |
| WSL SDK recorder/errors |4 CTests PASS; Python5stream replay and exact calibration assertions PASS |ctest-sdk-final.txt, sdk-final-cleanup-regression.txt |
| ROS2 Jazzy |30/30 messages on four topics, actual two-process contents PASS |ros-roundtrip.json; first startup-race failure retained in ros-check.txt |
| Research GUI |synthetic final HTML rendered and visually reviewed |gui-render-verification.json |
| Nano original CPU pilot |12 processing tests + two profiles ×3 runs PASS_REAL_HW |private/nano-python/20261002T021144Z/ |
| Nano GPU geometry |invalid masks/every Z value + hybrid pipeline PASS_REAL_HW |private/nano-gpu/20261002T023249Z/ |
| Nano SDK C++/Python |synthetic5streams each12 PASS_REAL_HW; live CLI No device detected |private/nano-sdk/20261002T025712Z/ |
| Latest Nano code regression |16 tests PASS_REAL_HW, no skips; C++3cycle/Python five-stream replay PASS |private/nano-final/20261002T043435Z/ |
| Selective verification |initial synthetic pilot complete, drift failure and H2 insufficiency recorded |research-pilot.md/json |
| Live camera / accuracy / power |BLOCKED or NOT_TESTED, not inferred |STATUS.md |
| Windows reference probe preparation |official artifact checks and actual camera-free import PASS; real Windows streams and bounded buffered recording PASS; WSL direct USB still BLOCKED |private/windows-reference/20261002T035542Z/, docs/usb-recovery-review.md |

Important repaired failures: negative libusb error counts/initialization cleanup;
SDK software motion/pose extrinsics omitted from recording; one-slot stereo pairing
lost4/12 replay pairs; old-epoch references prevented always-check recovery;
missing-pose startup; SDK cleanup exceptions were swallowed; ROS discovery race;
16-disparity close-range false matches. Each has either a direct regression or an
explicit measured negative case. None is evidence of restored real-camera parity.

The first final Nano regression was blocked before transfer because the old SSH
master disappeared (private/nano-final/20261002T030700Z/). A subsequent check found
the replacement master used by the Nano project's recent hardware experiment.
Its live process and target identity were verified before running under the shared
lock. Explicit --control-path now selects that existing session. All 15 tests
passed in1.090s, followed by C++ and Python synthetic five-stream replay with12
pairs,12 aligned poses and zero dropped frames. Source hashes match that earlier recorded code revision. Direct authentication without a shared session remains unavailable;
this does not block reuse of the verified replacement master.

Nano staging first failed because strip's toolchain library path was missing,
then an empty archive reached the device and failed before SDK execution. Staging
now uses the pinned toolchain wrapper and the runner rejects missing/hash-mismatched
artifacts before transfer. The next run passed C++ but exposed a missing libpython;
the final staged ELF closure included it and both languages passed. These failures
are retained in private/nano-sdk/20261002T025352Z/ and20261002T025506Z/.
The GPU slice initially mixed stock librt with Noble libc; supplying matching
Noble librt/libdl inside scratch fixed it. No system library was replaced.

One diagnostic accidentally wrote check.py in the Nano SSH starting directory.
The exact generated SHA was checked and the file moved into a unique scratch;
no earlier contents are known. This scope mistake and correction are recorded,
not hidden by the passing numerical calibration result.

Incremental commits/pushes are now user-authorized for the existing private repository.
No release, CI, scheduler, external image upload, login modification,
or unapproved reboot/driver/BSP change was performed. See THIRD_PARTY_NOTICES.md
before any distribution.

Actual Windows reference/WSL replay results and limitations: [windows-reference.json](windows-reference.json). The SDK reopen regression now checks three cycles. Viewer content is not visually confirmed by the user. Earlier Nano source hashes refer to their recorded versions; the resized source and new SDK patch subsequently passed16 processing tests and three SDK cycles on the actual Nano (private/nano-final/20261002T043435Z/).

First implementation commitprivate-revision-79 is published on the existing private main and mirrored locally with identical commit/tree SHA. A post-Windows-stream ordinary attach comparison still reset the T265 to boot; no further unchanged attach attempt was made.
