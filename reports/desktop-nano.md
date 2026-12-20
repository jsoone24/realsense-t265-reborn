# Desktop / original Nano measurements — 2026-10-02

The public CPU pipeline processed the same30-pair192×128 synthetic recording on WSL and on the real original Nano. Actual Nano Python3.12.3/NumPy1.26.4/OpenCV4.10.0 and the ARM64 native module ran12 processing tests with no skips, then each profile three times. The Nano remained on stock4.9.337/L4T32.7.6; Noble interpreter/libraries were isolated in scratch. This is not a full Ubuntu24.04 boot test.

| Host/profile | Median processing ms across3 runs | p95 ms across3 runs | Valid fraction | Occupied cells |
|---|---|---|---|---|
| WSL desktop |5.76–6.63|8.41–11.09|0.71354|480|
| WSL edge |4.89–7.03|7.04–15.83|0.71354|111|
| Nano desktop CPU |38.06–39.28|45.19–46.40|0.71354|480|
| Nano edge CPU |34.26–34.28|35.40–35.47|0.71354|111|

All30 frames integrated. Desktop/edge both use32 disparities; edge reduces map sampling2048→512 and increases voxel size8→12cm. Its map is less detailed. This does not demonstrate a faster implementation of identical map quality. WSL scheduling was affected by concurrent builds; these short repeats do not establish a hard real-time rate. Processing excludes file decoding, exports and GUI. The full Nano process high-water RSS was64464KiB; WSL reached60736KiB. These shared-process values cannot establish profile-specific memory savings.

The first 16-disparity edge candidate failed close range: at0.8m the valid-pixel median Z error was1.03m and p95 error5.60m; at1m p95 error0.855m. It was therefore removed from the default. The known2m plane alone would have hidden this failure. The32-disparity baseline had zero reported error on these simple quantized planes, which is not a claim of real-scene accuracy. See [machine-readable CPU results](desktop-nano-cpu.json).

A separate stock C++ OpenCV4.1.1 Nano stereo probe processed the same pixels:32-disparity medians24.85–25.62ms,16-disparity18.56–18.60ms. It omits rectification/mapping and differs in OpenCV version; it is not an end-to-end comparison with the Python pipeline.

## Measured optional GPU stage

Real Tegra X1 sm_53, stock CUDA Driver API10020, nvcc12.9.86 cubin,5,427,200 bytes of explicit device buffers. The35 repeats at each size include5 warmups. Every output/invalid mask was compared to the CPU reference. Observed maximum Z difference was0 on these chosen inputs. Initialization cost85.87ms is separate.

| Z conversion only | CPU median ms | GPU including copies median ms | GPU p95 ms |
|---|---|---|---|
|192×128|0.538|1.408|2.229|
|848×800|13.890|10.742|14.131|

The hybrid30-frame edge pipeline took median35.62ms/p9539.64ms versus the earlier CPU edge~34.27ms. SGBM, masks and OctoMap stayed on CPU. Keep CPU as the small-frame default. Larger-array arithmetic is an optional measured path; the larger test did not run full-resolution T265 stereo. No GPU power savings, new CUDA runtime or new BSP support is claimed. [GPU result](nano-gpu-geometry.json).

The first GPU attempt stopped before computing because the CPU-only runtime lacked matching Noble librt/libdl and mixed in stock librt. Supplying those two files in new scratch resolved the loader error. No system library was replaced. Raw evidence: private/nano/20261002T015513Z/, private/nano-python/20261002T021144Z/, private/nano-gpu/20261002T023122Z/ (failure), private/nano-gpu/20261002T023249Z/ (pass), private/profile-final-wsl/.

Remaining: live T265, actual scene/ground-truth quality, sensor-to-output delay, long runs, per-profile isolated memory, power measurement and Nano display. These are not inferred from the CPU/GPU pilots.
