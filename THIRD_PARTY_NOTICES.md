# Provenance and licensing status

The [MIT License](LICENSE) covers original project code. The [patches](patches/README.md) retain separate Apache-2.0 and GPL-3.0-only terms. This review covers the source tree. Binary distributions require their own notices. Upstream source/firmware, extracted packages and built binaries remain in ignored local directories. Dependency locks record URLs, byte sizes and SHA-256. Access/review date:2026-10-02.

| Component actually used | Pin and role | Upstream terms / retained evidence |
|---|---|---|
| librealsense |2.50.0 commit c94410a420b74e5fb6a414bd12215c05ddd82b69; separate2.58.4 build;2.53.1 source comparison only | Apache2.0 host source; upstream third-party notices also apply. Local staged SDK includes original LICENSE. Patches preserve API and attribution. [License](https://github.com/realsenseai/librealsense/blob/v2.50.0/LICENSE) |
| Intel T265 runtime image |0.2.0.951,9,323,648B; SHA2560265fd111611908b822cdaf4a3fe5b631c50539b2805d2f364c498aa71c007c0 | Vendor binary, distinct from Apache host source. Official download and hash verified; redistribution clearance remains unresolved. Do not check in or relicense. |
| pybind11 |2.13.6; modern Python binding and our native module | BSD3-clause; source LICENSE preserved in local source. [License](https://github.com/pybind/pybind11/blob/v2.13.6/LICENSE) |
| OpenCV |headless wheel4.10.0.84 (runtime4.10.0), Nano stock4.1.1 C++ comparison | Main4.x code Apache2.0; wheel includes additional third-party components/terms. Preserve wheel LICENSE and LICENSE-3RD-PARTY. [License](https://github.com/opencv/opencv/blob/4.10.0/LICENSE) |
| OctoMap / OctoMath |1.9.7, Ubuntu1.9.7+dfsg-3.1build3 ARM64; local mapping | BSD3-clause core. Octovis GPL component is not linked. Ubuntu copyright files preserved. [Source](https://github.com/OctoMap/octomap/tree/v1.9.7) |
| NumPy |1.26.4 x86_64/ARM64 wheels | BSD3-clause core with bundled library notices, including OpenBLAS. Preserve full dist-info licenses. [License](https://github.com/numpy/numpy/blob/v1.26.4/LICENSE.txt) |
| Plotly.py / Plotly.js |5.24.1 wheel, embedded JS renderer | MIT; JS bundle license header is retained by HTML export. [License](https://github.com/plotly/plotly.py/blob/v5.24.1/LICENSE.txt) |
| libusb, GLFW, nlohmann/json |Pinned local Ubuntu packages for SDK build/runtime | libusb LGPL2.1-or-later, GLFW zlib/libpng, JSON MIT; use the package copyright files for exceptions and exact notices. |
| ROS2 Jazzy / Fast DDS and closure |dependencies-ros.lock.json, extracted only | Mixed upstream packages; preserve each package's share/doc copyright and share licenses. Open Robotics InRelease signature and Packages SHA verified. Not covered by one blanket license claim. |
| CPython/Noble runtime |Python3.12.3 and verified ELF slice from coordinated JetPack lab; ARM dev dependencies pinned | Python PSF plus Ubuntu/glibc/GCC/OpenSSL and other component terms, including LGPL obligations. Source tree/hash inventory in private evidence. Local experiment only; no bundled distribution. |
| Windows reference probe |Official pyrealsense2 2.50.0.3812 cp39 wheel and CPython3.9.13 embedded ZIP; dependencies-windows-diagnostic.lock.json | Temporary diagnostic only. Wheel LICENSE and Python LICENSE.txt retained in ignored .deps. Python executables have verified PSF signatures. This obsolete interpreter is not the product runtime. |
| CUDA compiler / driver |Existing nvcc12.9.86 sm_53/sm_86 cubins; stock Nano Driver API10020 and WSL driver | NVIDIA terms, distinct from project code. Compiler/driver not redistributed. Our depth kernel is newly written from the public geometry equation; no proprietary implementation copied. |

The JetPack project is not vendored: local scripts import its existing strict SSH identity/locking helpers and read its verified toolchain/runtime. Its repository state can change, so archive/source hashes accompany each experiment. Do not publish those private device configurations or raw command logs.

The separate [usbipd-win 5.3.0 diagnostic patch](patches/usbipd/README.md) contains upstream code context. Its terms are [GPL-3.0-only](LICENSES/GPL-3.0-only.txt). See the [file attribution](patches/README.md).

Python packaging also uses pinned setuptools75.3.0, wheel0.44.0, packaging26.3 and tenacity9.1.4. Their installed dist-info license files remain available locally. Releasing a wheel, static binary, image or runtime archive requires an artifact-specific notice/source-offer review; review the exact distribution contents independently.

The shared ros_reader query patch (0006) repairs repeated playback after seek/open in both2.50.0 and2.58.4. It remains a patch to upstream Apache-2.0 code; no SDK source tree or vendor firmware is committed. The Windows reference/recording results do not expand the vendor license grant.

Patch0008 restores raw firmware input using the v2.50.0 protocol and the original
v2.25.0 host/libtm SendFrame layout as primary references (Apache-2.0 host source,
reviewed2026-10-02). It remains an upstream host-code patch; no firmware binary
or full libtm source is included. [References and decision](docs/adr-007-firmware-loopback.md).

The WinUSB transport uses official embedded CPython3.14.8 under PSF-2.0 and
libusb1 wheel3.4.0 under LGPL-2.1-or-later, separately from the old SDK reference
probe. Their source URLs, licenses, bytes and hashes are in
dependencies-windows-usbip.lock.json. Python LICENSE.txt and wheel metadata remain
with the local dependencies; binaries are not committed.

## Data and model boundaries

[OpenLORIS-Scene terms](https://github.com/lifelong-robotic-vision/OpenLORIS-Scene/blob/master/download.md) specify CC BY-ND 4.0. Credit X. Shi, D. Li et al., “Are We Ready for Service Robots? The OpenLORIS-Scene Datasets for Lifelong SLAM” (ICRA 2020). Do not redistribute adapted datasets without separate permission. This snapshot contains evaluation code and reports. Raw frames, derived bags and weights are excluded.

[RAFT-Stereo](https://github.com/princeton-vl/RAFT-Stereo/blob/6e93ed2169bd858dbb43033988563f3b0bb49506/LICENSE) and [IGEV](https://github.com/gangweiX/IGEV/blob/4a3d937aab788b3ff3ed49b7b5c81340ab46a5eb/LICENSE) license their referenced code under MIT. Check model files and training data separately. The research dependency inventory records references, without granting permission to redistribute any external artifact.

## Firmware and compiled artifacts

Intel's [firmware source template](https://github.com/realsenseai/librealsense/blob/c94410a420b74e5fb6a414bd12215c05ddd82b69/common/fw/fw.c.in#L1-L3) identifies included firmware files as proprietary. The [firmware build](https://github.com/realsenseai/librealsense/blob/c94410a420b74e5fb6a414bd12215c05ddd82b69/common/fw/CMakeLists.txt#L58-L90) prepares firmware resources, and the [TM2 backend](https://github.com/realsenseai/librealsense/blob/c94410a420b74e5fb6a414bd12215c05ddd82b69/src/tm2/CMakeLists.txt#L13-L18) links the firmware library. A built SDK can therefore contain firmware even if the distribution has no standalone .mvcmd file.

The optional fetch and build instructions identify upstream downloads. They do not grant any rights to firmware. Check the vendor terms applicable to your use before fetching. Keep device builds and caches local unless separate redistribution rights are established. Hardware-free CPU replay does not require firmware.
