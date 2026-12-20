# Compatibility checkpoints — 2026-10-02

| Component | Pin / observation | Verification |
|---|---|---|
| Official T265 baseline |librealsense2.50.0, c94410a420b74e5fb6a414bd12215c05ddd82b69 |GCC13/WSL build, synthetic replay and actual5stream3cycle live PASS |
| Comparison candidate |2.53.1,23b0904ba126e87327bc2908c1a5f79342eae867 |Source inspected; build/stream NOT_TESTED |
| Current upstream |2.58.4 beta,2026-08-30 release |Original separate build/CLI PASS; repeated real-bag replay FAIL, then PASS with shared patch0006; no native T265 discovery added |
| Modern Python |3.12.3 + pybind11 2.13.6 |Compatibility SDK and independent processing execution PASS |
| ROS2 Jazzy |Pinned packages in local prefix |Two-process localhost synthetic pose/depth/clock/metadata PASS |
| T265 image |Official0.2.0.951, unchanged bytes |SHA checks/boot upload PASS; runtime WSL attach PASS via WinUSB-preserving transport |
| Original Viewer |Upstream2.50.0 with narrow local patches |WSLg live and recorded images/pose user-confirmed PASS; normal close, no frame/udev warnings after fixes |
| CPU processing |OpenCV4.10.0/NumPy1.26.4/OctoMap1.9.7 |WSL x86_64 and real Nano ARM64 replay PASS |
| Original Nano |Stock4.9.337 + isolated Noble/Python3.12 |CPU pipeline, GPU Z conversion, direct T265 capture/local processing and firmware loopback/live recovery PASS; full Noble boot unverified |
| Nano GPU |sm_53 cubin compiled with12.9.86, stock Driver API10020 |Numerical Z conversion and copy-inclusive timings PASS; SGBM/map remain CPU |
| Other RealSense cameras / native desktop Linux |Separate environments |Hardware NOT_TESTED |

The2.54.1 removal announcement names2.50.0 as the last validated T265 release.2.53.1 source still has TM2 and the same firmware pin; this is not proof of hardware parity. Modern host support here is an isolated compatibility backend with a neutral API, not a version-label change or a completed current-upstream forward-port. ABI coexistence uses separate processes/prefixes.

Primary sources: [removal announcement](https://github.com/realsenseai/librealsense/discussions/11882), [baseline](https://github.com/realsenseai/librealsense/tree/c94410a420b74e5fb6a414bd12215c05ddd82b69), [comparison](https://github.com/realsenseai/librealsense/tree/23b0904ba126e87327bc2908c1a5f79342eae867), [current release](https://github.com/realsenseai/librealsense/releases/tag/v2.58.4). Patch rationale and maintenance limits are in ADR001–007; current hardware evidence is in [nano-live](../reports/nano-live.md) and [firmware loopback](../reports/nano-firmware-loopback.md).
