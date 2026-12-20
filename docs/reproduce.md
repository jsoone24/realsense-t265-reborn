# Reproduce the local v0.1 work

Verified host: WSL Ubuntu24.04 x86_64, GCC13.3, Python3.12.3, CMake3.28.3, Ninja1.11.1. Run from this repository. Do not reuse output directories: recording and pipeline examples refuse overwriting existing results. Use `umask 077` and keep outputs in ignored `private/`.

## CPU modules

Required existing host tools are C/C++ compiler, CMake, Ninja, Python3.12 development/venv support and OctoMap1.9.7 development files. The current host already had OctoMap. These recipes do not install missing OS prerequisites; report them or obtain approval first.

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/doctor.py --json
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-desktop.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/python -m pip install pybind11==2.13.6
bash scripts/build_core.sh
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B examples/depth_only.py
.venv/bin/python -B examples/custom_depth.py
.venv/bin/python -B examples/replay.py --write-recording private/example-recording \
  --output private/example-replay --frames 30 --profile edge --html
```

Base system Python skips optional processing tests when dependencies are missing. The test count depends on the revision and available backends. See [current checks](../STATUS.md). `build_core.sh` adds the native build directory to this project's venv only. `cmake --install build/native --prefix "$PWD/install/core"` installs the public C++ header/export and optional native module; it is not a self-contained manylinux wheel. Core venv wheel pins are x86_64; use the ARM64 manifest for Nano.

`fetch_dependencies.py --offline` verifies cached hashes. Initial SDK source archives are about67MiB each and the official boot image9.3MB. The fetcher checks required download space; allow several GiB for extracted sources/builds. Builds use bounded jobs/timeouts. No service or scheduler persists after execution.

## Isolated original SDK / Viewer

This optional path fetches vendor firmware as well as SDK sources. Review [third-party terms](../THIRD_PARTY_NOTICES.md) before fetching. Run `python3 -B scripts/fetch_dependencies.py --extract` first. Set `JETPACK_LAB` to a trusted local JetPack checkout only for the optional Nano steps.

```bash
# Optional patch compiled in, but inactive unless its runtime env var is present.
REBORN_ENABLE_CHUNKED_BOOT_PATCH=1 bash scripts/build_legacy.sh 2.50.0
bash scripts/build_python.sh
python3 -B scripts/stage_legacy.py
cmake -S . -B build/tools -G Ninja -DREBORN_BUILD_LEGACY_TOOLS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build/tools --parallel 2
ctest --test-dir build/tools --output-on-failure
scripts/python_legacy.sh tests/check_sdk_python.py
scripts/run_legacy.sh rs-enumerate-devices
python3 -B scripts/viewer_smoke.py
```

The SDK tests initialize libusb even with synthetic data. A restrictive sandbox may prevent that; use normal WSL execution with the applicable permission. A sandbox error is not a device-support result. Five synthetic streams now roundtrip (12 samples each), including image payloads, pose and IMU. This does not emulate firmware.

The experimental boot patch splits the same official runtime image into64KiB transfers only when `T265_REBORN_CHUNKED_BOOT` is present. To disable, unset it (setting it to0 still enables it). It fixed the bulk upload on this machine but did not fix runtime usbipd attachment. No permanent firmware update is performed. The general SDK launchers do not automatically bind/attach or set the experimental flag.

The legacy build recipes apply all numbered patches, including0009 for checked
runtime calibration/readback and0010 for wheel transport failures. Compilation
does not authorize calibration writes. The public-data firmware pilot has its
own bounded Nano controller and calibration approval gate; see
[ADR009](adr-009-public-wheel-firmware-experiment.md) and its
[evidence report](../reports/openloris-wheel-pilot.md). Pose-free host conversion
alone must not be reported as firmware wheel fusion.

After USB access is genuinely restored, run `build/tools/t265-smoke --help` and bounded live cycles, record a private bag, replay it, then inspect the original Viewer. Original map/static-node/wheel APIs require their own hardware tests. Do not call the hardware gates passed on the strength of synthetic tests.

Patch0008 also restores original firmware loopback. `--firmware-loopback
private/file.bag` sends recorded raw images/IMU to the physical tracker, whereas
`--playback` reads stored pose on the host. Use a full five-stream bag from that
same camera. `--image-hash` adds an optional payload agreement check; leave it
off in live timing baselines. For the120-second actual Nano record/loopback/live
recovery workflow, see [the tested probe](../reports/nano-firmware-loopback.md).

`bash scripts/build_modern.sh` builds pinned2.58.4 separately. It does not forward-port T265 into upstream. Never import both SDK ABIs in one process. [ADR002](adr-002-modern-host-backend.md) describes the compatibility-backend decision.

## Public raw / actual encoder firmware pilot

Fetch only a bounded bag index and the six-second window. The index tool checks
exact HTTP ranges and tar/bag boundaries; it does not download the full9.3GB tar.
Use new private directories and an outer timeout:

```bash
timeout 90s .venv/bin/python -B tools/openloris_index.py --run --output private/public-datasets/openloris/my-index
timeout 300s .venv/bin/python -B tools/openloris_pilot.py --run --seconds 6 --max-download-mib 192 \
  --research private/public-datasets/openloris/my-index --output private/public-datasets/openloris/my-first6s
scripts/python_legacy.sh tools/openloris_sdk_bag.py \
  --input private/public-datasets/openloris/my-first6s --output private/public-datasets/openloris/my-first6s/raw-input.bag
.venv/bin/python -B tools/wheel_input_audit.py --input private/public-datasets/openloris/my-first6s \
  --output private/public-datasets/openloris/my-first6s/velocity-audit.json
```

`openloris_index.py --cached-research private/public-datasets/openloris/research`
can audit retained prefix/footer bytes without network access. Original source
IMU sequence continuity is separate from the SDK counters assigned by conversion.
The combined mocap/encoder velocity residual is not calibrated wheel covariance.

The Nano controller reuses successfully measured CPU and patchedSDK archives,
strict board identity and the existing authenticated SSH control socket. It
never creates or saves credentials. First run its read-only preparation:

```bash
python3 -B scripts/nano_public_wheel_probe.py --run --phase prepare \
  --lab-root /path/to/jetpack_resurrection --control-path /absolute/private/master \
  --cpu-evidence private/nano-python/SUCCESS/result.json --sdk-evidence private/nano-sdk/SUCCESS/result.json \
  --input private/public-datasets/openloris/my-first6s --session private/nano-wheel/my-prepare
```

A physical experiment requires separate human authorization for volatile
source calibration writes and the exact runtime reset scope. Flags do not grant
that authorization. Within it, add `--phase experiment --prepared-evidence
private/nano-wheel/my-prepare/result.json --trial-name trial-1
--apply-runtime-calibration --reset-runtime-on-close --reset-between-arms` and
choose a new `--session private/nano-wheel/my-trial-1`. A complete four-arm
run has three inter-arm resets plus one final reset, no EEPROM/flash writes.
The controller has120s/1GiB bounds, inner cleanup time, factory readback and5s
fresh live recovery. Each trial needs a new integer trial name.

`--wheel-variance` is an explicit declared weight, not a measured covariance.
`--diagnostic-zero-wheel` is a separately labelled synthetic control that never
counts as actual encoder validation. Private stage progress/native diagnostics
help analyze failures; partial/killed main runs remain failures even if the
independent recovery works. Interpret capture, transport, GT metrics and the
predeclared repeat-effect gate separately in the [actual report](../reports/openloris-wheel-pilot.md).

## Public imagery / new firmware pose through neutral APIs

After a complete physical comparison, keep its saved `result.json`, selected
`raw-1.json` and `applied-calibration.json` together in an ignored private folder.
They are emitted in the Nano trial's `private/trial-N/` scratch. The controller
returns aggregate results, not these raw pose/calibration files; this run
retrieved a bounded metadata-only whitelist over the same approved identity/
shared-lock SSH path. Do not publish these files or assume aggregate results
contain enough information to reconstruct a pose trajectory.

The following steps require those saved artifacts but perform no USB/SDK
initialization, calibration writes, reset, network transfer or dataset download:

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 timeout 30s .venv/bin/python -B tools/openloris_neutral_record.py \
  --input private/public-datasets/openloris/my-first6s \
  --firmware-result private/saved-trial/result.json --case raw-1 --frame-step 4 \
  --output private/my-public-neutral
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 bash -c 'ulimit -v 1048576; exec timeout --signal=TERM --kill-after=5 120 .venv/bin/python -B experiments/openloris_geometric_pilot.py --recording private/my-public-neutral --input private/public-datasets/openloris/my-first6s --firmware-result private/saved-trial/result.json --output private/my-public-policy-pilot'
```

Conversion checks exact physical raw counts/hashes, source image/metadata hashes
and confident pose age, without reading GT or wheel poses. The policy pilot
uses independent OptiTrack only for offline labels; pose faults are explicitly
synthetic and parameters retain prior validation defaults. Keep maps, trajectories,
images and raw results private. [Actual12-run results and limitations](../reports/openloris-geometric-pilot.md).
It does not test natural T265 failures or equal total resource allocation.

## Optional ROS and Nano

ROS local packages: `python3 scripts/fetch_dependencies.py --manifest dependencies-ros.lock.json --extract`; then `bash scripts/python_ros.sh tests/check_ros_replay.py`. The host PyYAML package is also needed. The test expects `private/synthetic-pilot`, the generated30-frame fixture; create it with `.venv/bin/python examples/replay.py --write-recording private/synthetic-pilot --output private/synthetic-output --frames 30`. No apt/dpkg installation is performed. [ROS details](ros2-jazzy.md).

Nano recipes require the explicitly coordinated JetPack lab and existing verified Noble userspace tree:

```bash
python3 scripts/fetch_dependencies.py --manifest dependencies-nano.lock.json --extract
bash scripts/build_nano.sh /path/to/jetpack_resurrection
python3 scripts/nano_python_probe.py --lab-root /path/to/jetpack_resurrection --run
```

The CPU probe packages at most110MiB, holds the shared serial lock, verifies SSH/device identity and runs in a unique scratch for60s. It requires the synthetic fixture above and512MiB free scratch. No OS/BSP/driver changes occur. [Nano evidence and limits](nano-integration.md).

All Nano probes accept `--control-path /absolute/path/to/existing/master` when
the approved SSH master has a different name. The default is
`<lab-root>/.local/ssh-nano-session/master`. A socket file alone is not proof of
authentication; the runner checks private ownership and verifies the target
identity under the shared lock. It does not create a login or save credentials.

For the separately tested Nano SDK/Python input path:

```bash
bash scripts/build_nano_sdk.sh /path/to/jetpack_resurrection
bash scripts/build_nano_python.sh /path/to/jetpack_resurrection
python3 scripts/stage_nano_sdk.py --lab-root /path/to/jetpack_resurrection
python3 scripts/nano_sdk_probe.py --lab-root /path/to/jetpack_resurrection \
  --runtime-evidence private/nano-python/<successful-run>/result.json --run
```

The SDK probe reuses that verified CPU scratch, checks the staged ELF closure and
hashes, transfers a bounded archive, and runs C++/Python synthetic5stream replay.
Its successful real Nano run still enumerated no live device. Staging strips only
copied binaries and retains the original debug build; disk reduction is not RAM
reduction. This probe does not install a Nano USB permission rule.

After successful CPU and SDK runs, recheck current processing sources without
restaging the runtime (45-second device limit, source archive at most256KiB):

```bash
python3 scripts/nano_final_check.py --lab-root /path/to/jetpack_resurrection \
  --control-path /absolute/path/to/existing/master \
  --cpu-evidence private/nano-python/<successful-run>/result.json \
  --sdk-evidence private/nano-sdk/<successful-run>/result.json --run
```

The latest2026-10-03 recheck passed all30 current processing/budget tests plus
SDK C++/Python replay on actual Nano through the user-authorized private SSH
master. Historical runs used different bounded master names. This recheck does
not repeat earlier timing measurements or verify a live camera.

The optional GPU stage uses an existing pinned nvcc12.9.86 via `scripts/build_cuda.sh /path/to/nvcc 53`; `nano_gpu_probe.py` then takes `--lab-root`, a successful CPU `--runtime-evidence` result.json and `--run`. It verifies that runtime archive and adds Noble librt/libdl only inside scratch. Use86 for RTX3070. This machine-code path does not load libcudart12.9 into the legacy Nano.

## Evidence and recovery

`private/build-logs/`, `private/diagnostics/`, `private/nano*/` contain raw local evidence. Anonymous summaries live in reports/. SDK capture handles signals and closes sensors; Python context managers close queues/records/CUDA. Incomplete neutral records require explicit recovery. Neither input files nor output directories are overwritten implicitly.

Known remaining gates: complete original feature parity, repeatable wheel effects, diverse natural failure cases and independent depth/map truth. Public Office mocap now provides a short independent pose reference; it does not establish general accuracy. WSL direct recording/replay, live streams and Viewer confirmation pass with docs/adr-005-wsl-winusb-transport.md; Nano direct camera/local processing also passes. Reboot, drivers, root access and publication remain separate approval boundaries. Do not retry the same failure without changed evidence.

## Actual Windows reference recordings

This optional, explicitly approved diagnostic leaves core development in WSL.
It does not install Windows packages or change drivers. Camera payloads stay private.
The tested RAM-copy path avoids the measured SDK recorder allocation drops:

```bash
python3 -B scripts/run_windows_diagnostic.py --run --buffered-record --seconds 5 --sdk-log-level warning
scripts/python_legacy.sh examples/import_buffered.py --source private/windows-reference/RUN --output private/neutral-RUN
scripts/python_legacy.sh examples/replay.py --recording private/neutral-RUN --output private/edge-RUN --resize 424 400 --profile edge --frames 150
```

Use the newly returned RUN directory, never an old measurement as fresh evidence.
The five-second/256MiB bound is a diagnostic limit, not continuous recording support.
SDK bag playback can be checked with `build/tools/t265-smoke --playback private/file.bag --cycles 3 --seconds 10`.
For original Viewer metadata-only checking, `scripts/viewer_smoke.py --bag private/file.bag --observe-seconds 60 --report-dir private/viewer-RUN`
opens and closes the original application without screenshots. Window creation is
not user visual confirmation.

The2.58.4 C++ bag reference is built separately with the command below. Its first
unmodified run passed one cycle but duplicated callbacks on repeated opens.
`build_modern.sh` now applies shared patch0006; the fixed binary passed3cycles on
the actual WSL recording with exact original counts. The unmodified binary and
failure remain under ignored .deps/baselines and private evidence.

```bash
cmake -S . -B build/modern-tools -G Ninja -DREBORN_BUILD_LEGACY_TOOLS=ON -DREBORN_SDK_VERSION=2.58.4 \
  -DREBORN_LEGACY_LIBRARY="$PWD/build/modern-2.58.4/Release/librealsense2.so.2.58.4" \
  -DCMAKE_CXX_FLAGS="-I$PWD/.deps/sysroot/usr/include/nlohmann -I$PWD/.deps/sysroot/usr/include"
cmake --build build/modern-tools --target t265-smoke --parallel 2
build/modern-tools/t265-smoke --playback private/file.bag --cycles 1 --seconds 10
```

This proves recorded stream compatibility only. Direct T265 discovery is still
absent from unmodified current upstream. Keep old/new SDKs in separate processes.

## Direct WSL recording and original APIs

Install no Windows system package for the WinUSB helper. Fetch the pinned local
interpreter and libusb wheel, then use a fresh private session under the approved
root attach/detach scope:

```bash
python3 -B scripts/fetch_dependencies.py --manifest dependencies-windows-usbip.lock.json --extract
chmod u+x .deps/windows-transport/python/python.exe
python3 -B scripts/run_wsl_live_trial.py --run --seconds 180 --record --features --no-viewer \
  --session private/winusb-transport/my-recording
```

`--features` reads options/calibration, exports a private map and saves at most150
neutral stereo pairs after capture stops. Map import/static-node writes are off
by default. Their separate `--map-roundtrip` requires an explicit private map,
its `--import-map-sha256`, and specific approval for replacing imported map state.
Use `--feature-seconds 45` for a bounded user-assisted motion observation.
No notification during a short trial does not establish relocalization failure
or success. Wheel fusion requires external measured inputs.

The direct WSL bag and neutral record both replayed successfully; see
[measured results](../reports/wsl-live-recording.json). End-to-end edge processing
of150pairs took45.18ms median including resizing, with135pose-aligned integrations.
This is CPU processing on WSL, not30fps processing or a position-accuracy result.

## Original Nano direct camera

After the user connects T265 to Nano USB-A, use the existing authenticated SSH
control socket and successful CPU/SDK runtime evidence. The probe verifies the
board identity, both archive hashes and USB node access before SDK initialization.
It cannot install missing permissions. Supply a fresh ignored session:

```bash
python3 -B scripts/nano_live_probe.py --run \
  --lab-root "$JETPACK_LAB" \
  --control-path "$JETPACK_LAB"/.local/ssh-nano-session/master-services \
  --cpu-evidence private/nano-python/20261002T021144Z/result.json \
  --sdk-evidence private/nano-sdk/20261002T043333Z/result.json \
  --session private/nano-live/new-cpp-session
```

Add `--python-edge` with another new session to run the120s/1GiB bounded local
60-pair recording and424×400/212×200 CPU comparisons plus fixed verification.
The raw recording/map stays in Nano's0700 scratch/private tree; only numerical
results return to WSL. This is sequential capture then processing. Revalidate
ephemeral runtime/socket paths if the Nano or other project restarts. Measured
counts, clean exits and the two preserved failures: [Nano report](../reports/nano-live.md).

## Real-image optional compute budgets and reference recovery

Use the verified39-pair neutral record and the matching saved firmware result.
The first8 clean pairs price optional actions; the remaining31 compare base,
none/fixed/rule/always inspection with two optional ceilings and two repeats.
This is51 bounded runs with synthetic host pose faults and offline mocap labels.
To audit reference recovery, freeze the successful prior pricing rather than
recalibrating on held-out results (15runs, one repeat, lower ceiling).

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 bash -c 'ulimit -v 1048576; exec timeout --signal=TERM --kill-after=5 120 .venv/bin/python -B experiments/openloris_compute_budget.py --recording private/my-public-neutral --input private/public-datasets/openloris/my-first6s --firmware-result private/saved-trial/result.json --output private/my-public-budget'
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 bash -c 'ulimit -v 1048576; exec timeout --signal=TERM --kill-after=5 120 .venv/bin/python -B experiments/openloris_compute_budget.py --recording private/my-public-neutral --input private/public-datasets/openloris/my-first6s --firmware-result private/saved-trial/result.json --audit-pricing private/my-public-budget/results.json --output private/my-reference-audit'
```

Fresh output names are required. Old measurements use their saved source hashes;
rerunning current code exercises the reference fix and cannot reproduce the old
absorbing failure unless using its saved source snapshot. CSV includes decisions,
unavailability, capacity exclusions, spending and reference reseeds. Reseeding
never admits the failed observation. Action estimates cannot preempt native work;
report overruns and actual work counts. Common optional ceilings are not equal
whole-pipeline resources or end-to-end sensor latency. [Measured negative results](../reports/openloris-compute-budget.md).


Long public wheel-series inputs: index all Office members with
`tools/openloris_office_index.py --research <pinned-metadata> --output private/... --run`;
select the three motion windows before firmware scores. Run `openloris_pilot.py`
with `--seconds 45` or35, explicit `--max-download-mib`/`--max-disk-mib`, and a
per-input timeout. `--resume` requires the same unfinished plan and cached SHA256.
No whole archive is required. Convert with `openloris_sdk_bag.py`; verify four
raw profiles/counts/hash/time and zero recorded pose profiles.

Use `nano_public_wheel_probe.py --run --phase prepare` before camera experiments.
A verified upload from a timed-out prepare can be reused with
`--reuse-staged-evidence`; this still hashes the whole bag and reads calibration.
For long capture use `--phase experiment --arm-label raw-1` (then wheel-1,raw-2,
wheel-2), `--wheel-variance 0.00004445126050420168`, the exact prepared/SDK/CPU
evidence, new sessions/trial names, and already approved volatile calibration /
normal reset flags. One final reset per invocation supplies the same inter-arm
isolation; each invocation keeps120s/1GiB bounds, restore/readback and5s recovery.
Use `scripts/nano_wheel_retrieve.py --lab-root "$JETPACK_LAB"` only after capture releases the shared lock.
Combine four exact arms with `tools/wheel_fusion_series.py`; failed arms are
preserved and rejected before scoring. See reports/openloris-wheel-series.md.
Native camera-free regressions: `tests/check_sdk_notifications.py` and
`tests/check_sdk_playback_backpressure.py` under the isolated SDK launcher.

Native lifetime regressions after rebuilding patched bindings:

    timeout --signal=TERM --kill-after=2 8 bash scripts/python_legacy.sh -B tests/check_sdk_native_release.py
    timeout --signal=TERM --kill-after=2 8 bash scripts/python_legacy.sh -B tests/check_sdk_notifications.py

SDKSource context management handles stop/close, notification clearing, restore
and owned release. Direct patched callers do the same before release_native() on
owned sensors/devices/contexts. Do not concurrently access a wrapper during its
release. Other aliases are not forcibly closed. External unpatched modules have
no promised native repair. [Evidence](../reports/native-handle-lifecycle.md).


## Independent D435 reference from existing long Office inputs

Reuse the successful per-run raw source and its own bag index. Do not reuse
connection IDs from another Office run. This supplementary extraction uses
32 samples/run and at most16MiB/run in the measured protocol. Fresh outputs
are required; the full Office archive is unnecessary.

The dataset raw Header conflicts with CameraInfo. Default parsing rejects it.
For this particular documented source alias, fetch the exact publisher file
as private data (not executed code); the decoder checks its pinned Git blob:

```bash
mkdir -p private/depth-reference-proof
curl --fail --max-time 20 --max-filesize 16384 \
  https://raw.githubusercontent.com/lifelong-robotic-vision/openloris-scene-tools/ce6a4839f618bf036d3f3dbae14561bfc7413641/dataprocess/final_merge.py \
  -o private/depth-reference-proof/final_merge.py
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 bash -c 'ulimit -v 1048576; exec timeout --signal=TERM --kill-after=5 120 "$@"' -- \
  .venv/bin/python -B tools/openloris_depth_reference.py \
  --input private/public-datasets/openloris/my-office1-5-long \
  --research private/public-datasets/openloris/my-office-index/office1-5 \
  --output private/my-d435-reference --frames 32 --max-download-mib 16 \
  --publisher-header-alias-proof private/depth-reference-proof/final_merge.py --run
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 bash -c 'ulimit -v 1048576; exec timeout --signal=TERM --kill-after=5 120 "$@"' -- \
  .venv/bin/python -B experiments/openloris_depth_reference.py \
  --reference private/my-d435-reference --output private/my-d435-comparison
```

First run without --run to inspect range bytes/span before downloading.
After a failed extraction, --reuse-cache private/my-failed-reference validates
the identical frozen input/selected ranges and rehashes bytes before reuse.
It does not overwrite the failed output. Record the source Header interpretation
and the unverified dataset-generation commit. The evaluator uses fixed20ms
camera association/25ms GT brackets, no pose input to stereo, and the repaired
90° forward view. Keep source snapshots when reproducing old geometry.
Reported sensor differences do not establish absolute depth/map truth.
[Results and failures](../reports/openloris-depth-reference.md).


## Current forward-view raw processing comparison

For an existing successfully converted long Office input and the same frozen
32-reference selection, run the camera-free benchmark in the isolated SDK:

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 bash -c 'ulimit -v 1048576; exec timeout --signal=TERM --kill-after=5 120 "$@"' -- \
  bash scripts/python_legacy.sh -B experiments/openloris_raw_depth_replay.py \
  --input private/my-long-office-input --selection private/my-d435-reference/result.json \
  --output private/my-raw-depth-replay
```

On actual Nano, deploy the same source/selection metadata into a new private
scratch directory, use the existing approved SSH identity/shared lock, and reuse
the already staged public input bag. Do not upload images again for this check.
Run with the verified Noble Python runtime and legacy SDK paths from successful
CPU/SDK evidence (r/s below), within120s/1GiB:

```bash
export PYTHONHOME="$r/python" PYTHONPATH="$PWD/src:$s/python:$r/modules" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_CORETYPE=ARMV8 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ulimit -v 1048576
timeout --signal=TERM --kill-after=5 120 \
  "$r/runtime/ld-linux-aarch64.so.1" --inhibit-cache --library-path "$s/lib:$r/runtime" \
  "$r/python/bin/python3.12" -B experiments/openloris_raw_depth_replay.py \
  --input "$cached_public_stage/private/data" --selection private/selection.json \
  --output private/my-raw-depth-replay
```

The full raw bag hash/counts and selected image bytes/time/exposure must pass.
Compare calibration, selection/source hashes, all3 repeat depth/validity hashes
and valid fractions; keep mismatches as failures instead of rounding arrays.
Playback has zero recorded pose profiles. Timers separate hashing/decoding from
processing+resize. Numerical consistency is not absolute accuracy or wheel
fusion. [Actual results](../reports/forward-view-desktop-nano.md).


## Long natural complete-processing comparison

This camera-free follow-up reuses completed, valid raw-only CAPTURED_ARM
artifacts; failed/incomplete arms, wheel-mislabeled captures, raw hash/count
mismatches and non-increasing pose clocks are rejected. Use the strict current
converter and immutable config. Calibration restoration/live recovery evidence
must accompany each arm. Do not silently replace a failed comparison result.

```bash
# Choose the matching Office1-5 first45s or Office1-7 first35s source and its
# existing valid raw-1 result. All three paths stay under ignored private/.
timeout 120 bash scripts/python_legacy.sh -B tools/openloris_neutral_record.py \
  --input "$PUBLIC_SOURCE" --firmware-result "$RAW_ARM_RESULT" \
  --case raw-1 --frame-step 6 --output "$NEW_NEUTRAL_OUTPUT"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 timeout 120 \
  bash scripts/python_legacy.sh -B experiments/openloris_long_compute_budget.py \
  --recording "$NEW_NEUTRAL_OUTPUT" --input "$PUBLIC_SOURCE" \
  --firmware-result "$RAW_ARM_RESULT" --output "$NEW_RESULT_OUTPUT"
```

Set the shell variables to real verified private paths and use fresh output
directories. The executed wrapper additionally uses RLIMIT_AS1GiB, records
/usr/bin/time output and limits result export to32MiB. Converter combined output
budget was1GiB. Config fixes5Hz/first8 pricing/two repeats/two ceilings and the
inherited policy/geometry/label settings. No SDK/camera or additional download.

Invalid25ms GT brackets stay unlabelled while observations remain algorithm
inputs. An actual native-call overrun invalidates that arm's matched-budget
claim; all its metrics remain available. Whole setup/IO/GT/export are separately
measured, not included in online processing ceilings. Read
[long result](../reports/openloris-long-compute-budget.md) before interpreting
budget drops or map-capacity exclusions as quality changes.
