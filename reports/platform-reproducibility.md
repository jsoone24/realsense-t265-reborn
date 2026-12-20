> Historical report. For current terms, see the [license scope](../THIRD_PARTY_NOTICES.md).

# Isolated platform packaging/consumer measurement

2026-10-03. Base private-revision-59. Scope: WSL Ubuntu24.04 amd64,
CPython3.12; private local candidate, no OS package installation or hardware trial.

Existing install/core fails an isolated source import:
ModuleNotFoundError(t265_reborn.depth). The opt-in
REBORN_INSTALL_PYTHON_PACKAGE now installs Python sources beside the native
module. Default native-only installation remains at prefix/t265_reborn, with
the existing C++ export unchanged. Absolute, parent-traversing and empty Python
install directories are rejected; four configure-only contract cases PASS.

A fresh CMake/Ninja build, CTest, DESTDIR staging, Debian metadata/content
inspection, extraction hash comparison and two clean consumers PASS.
Execution 10.755s, output 3,556,084B. Build cap240s/2GiB per
child process, overall420s,2threads,256MiB output; RSS was not measured.
Timeout cleanup terminates the build process group. New downloads0B.

The private candidate is 123,058B:
SHA256 ee34ec37a3997134aef04bd6a7457bbc47b50e36d1bb819257b5c259d3f6f199. Repacking the same verified stage with fixed
SOURCE_DATE_EPOCH gives the same SHA. Independent clean-build reproducibility
is NOT_TESTED; same-stage archive repeat is a narrower result.
All 21 extracted payload hashes match staging.

Python runs with -I -S from an isolated consumer directory. Checked package,
native, depth and mapping imports all come from the extracted prefix, without
src/build paths or editable .pth loading. NumPy1.26.4/OpenCV4.10.0 are external
dependencies supplied by the existing read-only project venv site. This proves
t265 source/build independence; a fully checkout-independent dependency environment
is not tested. Three synthetic frames give2m depth,44 occupied OctoMap cells and
three Recorder/RecordingSource frames. Actual backends:
opencv-sgbm-cpu/native-depth-cpu and octomap-cpu. No pyrealsense2 module or
librealsense mapping is present. C++ find_package(t265_reborn0.1) compiles/runs
against the extracted headers/export with no checkout paths embedded in export.

Native SHA256 35a8b28445e0d7664eb78a821a4e8370be49869827225bd1c67256b6e720f21a; ABI
cpython-312-x86_64-linux-gnu. ELF NEEDED: liboctomap.so.1.9,
liboctomath.so.1.9,libstdc++.so.6,libm.so.6,libgcc_s.so.1,libc.so.6.
No RPATH/RUNPATH or SDK library is present. Ubuntu24.04 OctoMap ownership is
liboctomap1.9t64:amd64. The first extraction/consumer candidate passed but its
Depends incorrectly used liboctomap1.9: INVALID_DEPENDENCY_METADATA preserved,
then corrected in a fresh candidate. Extraction is not an apt/dpkg install test.

Legacy/current SDK files remain separately cached; this package bundles
neither SDK nor firmware. Legacy SONAME librealsense2.so.2.50, current
librealsense2.so.2.58. No same-process dual-SDK loading was attempted.
Current SDK exists under build/modern-2.58.4/Release; an installed modern prefix
is absent in this snapshot. Existing wrappers/process isolation remain necessary
for actual SDK consumers. No ABI namespacing or upstream TM2 forward-port claim.

Baseline84unit tests,skip0,exit0 (0.964s), and read-only
doctor exit0. These are worker regressions, not new camera support evidence.
ROS Jazzy prior two-process synthetic pose/depth/meta/clock replay remains its
earlier PASS; not repeated. Live clock mapping, CameraInfo/robot TF, bare-metal
Ubuntu camera/kernel support, ARM64 package and formal licensed redistribution
remain NOT_TESTED/unimplemented. Pure setuptools wheel packaging is unchanged.
Project license selection remains unresolved; no public release, SDK/firmware,
udev/service/driver or global environment change occurred.

Reproduction and runtime dependency boundaries:
docs/platform-packaging.md. Exact commands, private logs, source/ELF/payload
hashes and all failed calls are indexed by the paired JSON report. Lead review
and integration are required before changing main status.
