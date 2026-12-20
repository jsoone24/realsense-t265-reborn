# Same real recording on WSL and original Nano

Measured2026-10-02. Thirty pose-aligned pairs from a private WSL T265 capture,
each replayed three times at424×400 with the same edge profile. Both machines use
Python3.12.3, NumPy1.26.4, OpenCV4.10.0 with one OpenCV thread, CPU SGBM/native depth
and CPU OctoMap. This is actual image processing on Nano, not live Nano capture.

| Observation | WSL x86_64 | Original Nano ARM64 |
|---|---:|---:|
| Per-run median processing including resize |57.35 /56.99 /50.22ms |240.85 /240.83 /240.85ms |
| Process high-water RSS, maximum |79,948KiB |77,000KiB |
| Mean valid depth fraction |0.14307213 |0.14307213 |
| Integrated frames per run |30 |30 |
| Exported occupied cells |712 |712 |
| Final depth and validity array hashes |identical |identical |

The input manifest hashes match. Only the final output arrays are byte-hash
compared; matching aggregate statistics do not prove every intermediate pixel
or full map is identical. There is no independent depth/pose ground truth.
The Nano result is roughly4.15 processed frames/s for this CPU configuration,
not30fps. RSS includes the Python process and retained high-water allocations;
it is not a per-stage or steady-state value. WSL had another project's build,
so its latency is indicative rather than an isolated capacity benchmark.

The user explicitly approved the22,206,603-byte transfer to their Nano. Strict
device identity and shared locks were used. The verified isolated Noble runtime
ran on the stock Nano kernel/BSP with a120s timeout and1GiB address-space limit.
The new private scratch containing copied images and processing outputs was
removed after the measurements; cleanup exit0. No OS, BSP, root permission,
service, or camera attachment change occurred.

Exact counts, versions, source/data hashes and limitations:
[JSON evidence](desktop-nano-real-recording.json). Raw local evidence remains in
ignored private/nano-recorded/wsl-real-30/. The source recording is also retained
privately in WSL. Existing synthetic CPU/GPU comparisons remain separate in
[the earlier report](desktop-nano.md).
