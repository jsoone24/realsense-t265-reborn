# Private packaging and isolated consumers

The core CMake export is header-only. Its default install still provides headers,
CMake config and, when enabled, the native module at prefix/t265_reborn.
REBORN_INSTALL_PYTHON_PACKAGE=ON adds the Python sources and moves that module
beside them at a configurable prefix-relative Python directory. The default
complete-package destination is lib/python3.12/site-packages for Python3.12;
Debian staging explicitly uses lib/python3/dist-packages. Empty, absolute or
parent-traversing destinations fail configuration.

scripts/package_platform.py builds an SDK-free private candidate on Ubuntu24.04
WSL amd64/CPython3.12. This is extraction-tested local development packaging,
not a public release or proof of an OS install. Existing compiler/Ninja/CMake,
Python headers, pybind11, OctoMap, NumPy and OpenCV must already be available.
The script downloads nothing and never invokes apt, dpkg installation, root,
SDK initialization, firmware, udev, services or hardware.

A separate worktree can reuse existing dependency paths read-only. From its root:

```sh
python3 -B scripts/package_platform.py --run \
  --output private/platform/package-new \
  --python "$PWD"/.venv/bin/python \
  --pybind11-dir "$PWD"/.deps/src/pybind11-2.13.6/tools \
  --dependency-site "$PWD"/.venv/lib/python3.12/site-packages \
  --source-date-epoch 1791030039
python3 -B packaging/check_install_contract.py \
  --output private/platform/contract-new \
  --python "$PWD"/.venv/bin/python \
  --pybind11-dir "$PWD"/.deps/src/pybind11-2.13.6/tools
```

Output must be a fresh ignored private child so all attempts remain preserved.
The candidate flow uses explicit /usr prefix plus private DESTDIR, checks ELF
dependencies and excludes SDK/firmware/configuration payloads. It builds two
.deb archives from the same stage with fixed timestamps, compares hashes,
checks metadata/content and extracts to another private directory. All payload
hashes must match. This archive repeat is not an independent clean-build
reproducibility result.

The Python consumer uses /usr/bin/python3 -I -S, inserts only extracted package
and an explicit existing dependency site, and asserts its t265 module origins.
-S avoids editable .pth processing; no SDK is imported or loaded. NumPy/OpenCV
still come from the declared dependency provider. That proves t265 source/build
independence, not a self-contained dependency environment. C++ uses the extracted
CMake package export/headers and no SDK. The fixed synthetic consumer requires
three recorded/replayed2m-depth frames and occupied OctoMap cells.

The ABI is CPython3.12/amd64; runtime dependencies include NumPy>=1.24,<3 and
Ubuntu24.04 liboctomap1.9t64, libc6/libstdc++6/libgcc-s1. Depth additionally needs
OpenCV>=4.8,<5; GUI needs Plotly>=5,<6. ROS remains separately optional. Exact
tested versions, ELF dependencies/hashes and source hashes are retained in
result.json/provenance.json. ARM64 wheels/packages and system dependency
resolution/install transactions are not qualified by this probe.

The package does not contain librealsense, pyrealsense2 or vendor firmware.
Legacy2.50 and current2.58.4 remain separate SDK paths/processes because their
public symbols/API assumptions overlap. Do not add both to LD_LIBRARY_PATH or
import both Python SDK variants in one interpreter. Package extraction success
does not prove current SDK T265 support or other RealSense hardware coexistence.
Existing wrappers keep this boundary; sensor-neutral recordings cross it.

The existing ROS2 Jazzy adapter has verified two-process synthetic replay
and calibrated Image/CameraInfo same-host delivery with relative simulation
time and a discovery wait. Live hardware clock synchronization, a measured
robot TF tree and a native robot deployment remain unverified. This package
does not bundle ROS dependencies. See reports/ros-calibrated-dds.md.
WSL Ubuntu24.04 userspace build/consumer success also does not qualify
bare-metal USB/kernel/device support. An actual native Ubuntu test machine is
needed for that separate claim.

The script limits each build to240s, the overall flow to420s,2parallel jobs,
2GiB RLIMIT_AS per subprocess and256MiB output. These limits are not measured
peak RSS or an aggregate process-group memory cap. Timeout cleanup stops
cmake/ninja/compiler descendants as one process group. Output/hash/consumer
failures return nonzero with a terminal private result. No implicit retries.

The [MIT license](../LICENSE) covers original code in this source snapshot.
The private build qualification did not clear distribution of compiled artifacts.
The setuptools wheel omits the native module. Review the exact package contents,
dependency notices and ABI before distributing a wheel or a Debian package.
See [historical build results](../reports/platform-reproducibility.md).

Executed current-payload qualification is pinned to
private-revision-52 and SOURCE_DATE_EPOCH1791030039.
Two independent fresh build/stage/extract paths from Lead and Platform both pass
CTest and extracted Python/C++ consumers, with identical21 payload/native/deb
hashes. Full123,732B deb SHA256:
354154ed750f4737d59fc6667df116021fca0ecf2ca20c2672df9c06d8f543de.
SDKSource and ROS inputs are the measured72f5fd49... and740e3e90... hashes;
all20 source inputs and resolved native dependency hashes match. Full commands,
ABI/dependency records, actual per-step exits and comparison are retained in
reports/platform-current-repro.json.

A historical package's literal byte mismatch remains preserved. Its measured
source snapshot matched current files but its embedded source_head was private-revision-57,
different from the fixed current input. The only payload mismatch was
provenance.json/source_head; that historical HEAD's SDK/ROS Git blobs also
differed from its measured working-tree files. Thus neither HEAD alone nor
archive repacking proves identical-input fresh-build reproducibility.
No provenance normalization was performed. Later report-only Git commits
naturally change a new artifact's source_head; the qualified artifact stays
pinned to private-revision-52 rather than repeatedly rebuilding to chase documentation HEAD.
Same-host/toolchain/dependency qualification does not establish the untested
cross-host, system-install or redistribution scopes described above.
