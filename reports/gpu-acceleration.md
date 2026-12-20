# GPU acceleration evaluation (v0.2 P2, RTX3070/WSL only)

Status: **RTX3070 MEASURED, CONTENDED; Nano NOT_TESTED.** On 2026-10-04 the
Platform-GPU worker measured these paths on the same recorded frames: the current
CPU pipeline, three hybrids and a new CUDA census/SGM path. All runs used the CUDA
Driver API with cubins (sm_86 and sm_53). Nothing depends on libcudart, and no stage
silently falls back to the CPU. Every timing block below is labelled CONTENDED. An
unrelated workload outside this project kept the RTX3070 busy throughout. Its
idle-baseline utilization ranged from about 1% to 98%. WSL hides that process, so
the compute-apps list is empty. Two bounded waits for an idle GPU never saw idle.
Treat the numbers as indicative only. They are not uncontended RTX3070 performance,
and they are not Nano results. The v0.1 CUDA disparity→Z (`cuda_depth.py`,
`native/depth.cu`) is unchanged.

## What was implemented

| Stage | CUDA kernel (native/stereo.cu) | Equivalence to CPU |
|---|---|---|
| (a) rectification | `remap_bilinear_u8` | Emulates the OpenCV 4.10 fixed-point INTER_LINEAR remap: 1/32 px rounding, 15-bit weights, constant border, NaN/overflow handling. **Bit-exact** on the recording and on adversarial maps. |
| (b) matching | `census9x7`, `sgm_path` (4 or 8 paths, one warp per scanline), `sgm_winner_left` (uniqueness 0.95, parabola subpixel), `sgm_winner_right`, `median3x3` | A **different algorithm** from OpenCV SGBM. Census cost, P1=10, P2=120, LR tolerance 1px, no speckle filter. These follow libSGM's published defaults and were fixed before any measurement. Nothing was tuned against SGBM or D435. |
| (c) masks + Z + cloud | `validate_depth`, `row_count`, `scan_rows`, `compact_cloud` | Same mask semantics as `StereoDepth.compute`: valid mask exact, Z rtol 2e-6. The ordered cloud **matches `geometry.cloud` bit for bit** (float64 math). |
| (d) map-input selection | `subsample_points` | The same `np.linspace` selection as `OctomapMapper`, so OctoMap input is **identical**. No voxel or range filter was added, because that would change mapping behaviour. |

Python: `src/t265_reborn/cuda_stereo.py`:
- `CudaStereo(calibration, cubin, rectify, matcher, geometry, ...)` sets each stage's placement explicitly. The backend name lists every stage, e.g. `cuda-remap+cuda-census9x7-sgm8p+cuda-mask-depth+cuda-map-input512`. It reuses `StereoDepth` for maps, K and baseline, so the geometry is identical.
- `compute(frame) -> CudaDepthResult` is a `DepthResult` subclass with `map_points` and an optional GPU `points`.
- `compute_map_input(frame, with_depth=False)` is the **device-resident hot path**. It does one H2D of raw L/R, then rectify → SGM → mask/Z → cloud → map input on the device, with a single synchronization. It then downloads only the selected points, plus Z/valid if requested.
- `CudaMapInputMapper` is an `OctomapMapper` subclass that uses the GPU selection and raises if it is missing.
- One thread-owned context per instance, pinned staging buffers, about 22 MB of device buffers at 424×400, and a CUDA context of about 0.3 GB.

Core change: `OctomapMapper.integrate` now calls a new overridable `select_points(depth)`. The body is the same as before; existing tests pass.

## Profile and comparison (Office1-7 neutral, 40 measured frames after 5 warmup frames, OpenCV 1 thread)

Medians in ms (p95 for end-to-end); run `rtx3070-run2-office17`. All blocks CONTENDED. CPU stage times also vary ±30% between runs because of CPU load.

424×400, edge (512 map points):

| stage | CPU | GPU rectify + CPU SGBM | CPU SGBM + GPU geometry | GPU rect+geometry, CPU SGBM | GPU SGM8 | GPU SGM4 | SGM8 hot path | SGM4 hot path |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rectify (CPU, or H2D+kernel+D2H) | 1.41 | 0.34+0.69+0.27 | 1.30 | 0.34+0.38+0.25 | 0.34+0.48+0.25 | 0.33+0.82+0.27 | — | — |
| SGBM left / right (CPU) | 17.15 / 17.42 | 17.92 / 17.75 | 17.65 / 17.16 | 16.74 / 16.82 | — | — | — | — |
| SGM kernels (event) | — | — | — | — | 2.92 | 1.59 | 2.64 | 1.34 |
| masks + Z (CPU) or kernel (event) | 3.22+0.51 | 3.39 | 0.26 | 0.26 | 0.18 | 0.22 | 0.07 | 0.05 |
| H2D disparity / D2H outputs | — | — | 0.53 / 0.54 | 0.49 / 0.54 | — / 0.55 (+0.32 disparity) | — / 0.53 | H2D 0.75 (event) / D2H 0.28 | 0.58 / 0.27 |
| cloud (CPU) | 2.64 | 2.83 | GPU | GPU | GPU | GPU | GPU | GPU |
| map select + transform | 0.36 | 0.38 | 0.31 | 0.32 | 0.32 | 0.29 | 0.30 | 0.31 |
| OctoMap insert (CPU) | 3.76 | 3.97 | 3.44 | 3.46 | 4.12 | 3.58 | 3.65 | 3.66 |
| **depth stage total** | 39.88 | 41.59 | 39.78 | 37.38 | 6.90 | 7.10 | 6.89 | 5.09 |
| **end-to-end** (p95) | **47.29** (52.5) | 48.69 (54.3) | 43.45 (47.2) | 41.42 (47.5) | **11.84** (15.4) | 11.24 (14.0) | **11.02** (13.5) | 9.33 (12.1) |
| vs CPU | 1.00× | 0.97× | 1.09× | 1.14× | 3.99× | 4.21× | 4.29× | 5.07× |
| init (context+module+buffers) | 0 | 184 | 180 | 172 | 163 | 199 | 208 | 173 |

The CPU resize (INTER_AREA) adds 0.5–0.7ms to every path. End-to-end figures exclude it; the JSON has values with resize included.

Other configurations, end-to-end medians (ms), CPU / best hybrid / GPU SGM8 / SGM8 hot:
- 424×400 desktop (2048 points): 70.1 / 50.8 / 30.6 / 28.5. OctoMap insert takes 17–23ms here, stays on the CPU and dominates.
- 212×200 desktop: 24.9 / 24.4 / 20.0 / 25.0. Here the GPU gain disappears into the OctoMap insert (14–21ms) and noise.
- 212×200 edge: 17.4 / 14.0 / 9.3 / 6.9.
- Frozen32 Office1-7 input (the same input as the existing Nano runs), edge: at 424, 53.6 / 43.6 / 17.3 / 11.3; at 212, 18.9 / 13.1 / 8.4 / 8.8.

SGM kernel breakdown at 424×400, using CUDA events (indicative because contended):

| Kernel group | Time |
|---|---|
| census (both images) | ≈0.1ms |
| 8 paths | 0.18–0.36ms each, ≈2.5ms total |
| winners + median | 0.16ms |

At 212×200 the 8 paths take ≈0.85ms in total.

**Faster paths on RTX3070, end to end including transfers (contended, indicative):**
- At 424×400 the full GPU path is about 4–5× faster than CPU on the edge profile and about 2.3–2.5× on desktop.
- At 212×200 it is about 1.9–2.5× faster on edge and about 1.2× on desktop (the hot path ≈1.0×).
- The hot path saves about 0.3–1.5ms over the full-result path, because it skips the D2H of rectified images and disparity and the intermediate syncs.
- Hybrids that keep CPU SGBM give at most about 1.1–1.4× and sometimes less than 1× within noise. SGBM is about 75% of CPU depth time, so moving rectify, masks or cloud alone has little effect. This confirms the Lead's observation.

## Quality vs current CPU SGBM (same frames)

- All hybrids give identical results: same valid mask, same disparity, and depth max abs diff 0. The OctoMap occupied-cell count and the sorted-map hash match the CPU path. The CPU path reproduces the reported current-pipeline map figures on frozen32 (29/1250 and 28/1165).
- GPU SGM8 (a different matcher), medians over frames:

| Measure | 424×400 | 212×200 |
|---|---|---|
| valid fraction, GPU vs CPU | 0.722 vs 0.742 | 0.837 vs 0.685 |
| both valid | 0.600 | 0.630 |
| \|Δdisparity\|, median, on pixels valid in both | 0.29px | 0.20px |
| within 1px | 85% | 94% |
| depth relative difference, median / p95 | 4.0% / 37% | 6.0% / 43% |

  SGM4: valid fraction 0.70 at 424 and 0.82 at 212; within 1px 83% and 92%.
- **Map behaviour changes.** Without SGBM's speckle filter, GPU SGM produces more scattered points. The edge profile gets more OctoMap capacity resets: 5 instead of 3 out of 45 frames on Office1-7, and 6 instead of 3–4 on frozen32. That leaves fewer integrated frames and sometimes zero exported cells at the end. At 212 desktop the occupied cells rise from 1679 to 5476. This is a product-relevant regression risk, not a speed issue.
- D435 sensor agreement uses the unchanged `experiments/openloris_depth_reference.py`, 32 samples per sequence, motion-corrected median abs / p90. The CPU rerun reproduced the stored Office1-7 numbers exactly.

| Sequence / size | CPU SGBM: valid, median abs, p90 | GPU SGM8: valid, median abs, p90 |
|---|---|---|
| Office1-7 212 | 0.690, 0.260m, 1.151m | 0.848, 0.223m, 1.063m |
| Office1-7 424 | 0.763, 0.222m, 1.050m | 0.725, 0.210m, 1.011m |
| Office1-5 212 | 0.686, 0.237m, 1.026m | 0.807, 0.220m, 1.065m |
| Office1-5 424 | 0.700, 0.210m, 1.050m | 0.659, 0.227m, 1.174m |

  Neither matcher dominates. Both show the same large systematic bias (0.12–0.20m median signed), which belongs to R1 and is not a matcher property. This is sensor agreement, not accuracy.

## Recommendation

1. **RTX3070 / desktop:** adopt `compute_map_input` as an optional, explicitly named backend. Its depth stage is about 6× faster and its end-to-end time about 2.3–5× faster at 424. Do **not** make it the default, because the matcher changes map behaviour (capacity resets, more scattered cells). Default adoption needs an a-priori mapping-quality gate. Re-measure on an idle GPU before quoting speedups.
2. **Hybrids with CPU SGBM:** do not adopt. They give no meaningful end-to-end gain. The exception is GPU geometry with CPU SGBM, which is output-identical and about 1.1–1.25× faster. It is acceptable as an option but not worth defaulting.
3. **Nano:** undecided. Use the Lead's run below. If GPU SGM is slower end to end on the Nano, keep the CPU path there.
4. OctoMap insert stays on the CPU (CUDA OctoMap is out of scope) and now dominates the desktop profile.

## Nano run (Lead only)

Bundle `private/nano-gpu-stereo-bundle/20261004T040048Z/bundle.tar.gz` in the worker worktree, 64,257B, sha256 `f079bde77caf20869a02cf319ade46dace8b8e33df3a0fdff4ca0bfd30bf32c3`. It contains the sm_53 cubin, the experiment, `src/t265_reborn`, `native/stereo.cu`, the two loader libraries from `nano_gpu_probe.py`, MANIFEST.sha256 and run.sh. Rebuild it with `scripts/build_nano_gpu_stereo_bundle.py --lab-root <jetpack-lab>`. On the Nano, after extracting into a new scratch directory:

    sh run.sh <verified runtime dir> <frozen32 neutral recording> <new output dir> --frames 30 --warmup 2 --profiles edge

run.sh checks the manifest hashes, applies `timeout 1000` and passes `--timeout-s 900`. It sets no `ulimit -v`, because CUDA context creation needs large virtual reservations. Contention is sampled from `/sys/devices/gpu.0/load` when nvidia-smi is absent. The output is `results.json` with backend names, device info, cubin hashes, per-stage timings, quality and contention labels. Untested risk: this nvcc-12.9 sm_53 cubin uses warp shuffles and ballots and double precision. The earlier `depth.sm53.cubin`, built with the same nvcc, did load on driver API 10020.

## Reproduce (RTX3070)

    scripts/build_cuda_stereo.sh <jetpack-lab>/.local/cuda-12.9.1/bin/nvcc 86   # and 53
    PYTHONPATH=src:<main>/build/native .venv/bin/python -B -m unittest tests.test_cuda_stereo
    PYTHONPATH=... python -B experiments/gpu_stereo_compare.py --input <office1-7-neutral> \
        --output private/gpu-compare/<new> --cubin-dir build/cuda --frames 40 --warmup 5 --timeout-s 900
    python3 tools/gpu_stereo_summary.py private/gpu-compare/<new>/results.json
    PYTHONPATH=... python -B experiments/gpu_stereo_d435_reference.py --reference <ref> --output private/d435/<new> --cubin build/cuda/stereo.sm86.cubin

## Limits and remaining work

- All RTX3070 timings are CONTENDED. An idle repeat is required before any speedup figure is quoted as RTX3070 performance. Nano is NOT_TESTED.
- GPU SGM has no speckle filter, which drives the map regressions above. Adding one, or a voxel/range map-input filter, changes the algorithm. Each would need a gate fixed beforehand, not tuning against these results.
- The resize stays on the CPU (0.2–0.7ms). A GPU area-resize would enlarge the H2D 4×.
- No multi-frame stream overlap: each frame is synchronous. The ctypes launch overhead is about 1ms of host submit per frame.
- The hot path returns map input only. The geometric verifier needs rectified images and so needs `compute()`.
- DepthResult.cloud() with stride>1 runs on the CPU.

## Lead re-run under light GPU contention (2026-10-04 15:0x KST)

Same runner and Office1-7 input on main (`private/v02/gpu-compare-cool-1/results.json`),
40 frames after 5 warmup, OpenCV 1 thread, while the live soak #5b also ran (host load
~3–4). Foreign GPU load had dropped from 90–98 % to idle samples mostly 2–30 % with spikes
to 36–55 %; by the strict 10 % rule every block is still labelled CONTENDED. End-to-end
median ms:

| Profile | CPU | best hybrid | GPU SGM8 | SGM8 hot | SGM4 hot | best GPU vs CPU |
|---|---:|---:|---:|---:|---:|---:|
| 424×400 edge | 42.4 | 37.8 | 9.7 | 8.2 | 7.1 | 6.0× |
| 424×400 desktop | 53.0 | 47.1 | 22.8 | 20.4 | 18.1 | 2.9× |
| 212×200 edge | 14.2 | 12.4 | 8.3 | 8.6 | 7.0 | 2.0× |
| 212×200 desktop | 25.2 | 24.2 | 27.2 | 23.5 | 22.3 | 1.13× |

The ordering matches the worker's heavily contended runs: the device-resident hot path
is the only path with a large end-to-end gain (424 edge), hybrids that keep CPU SGBM stay
≤1.12–1.14×, and the desktop profile is dominated by CPU OctoMap insertion. Quality
differences of GPU SGM (different matcher, more capacity resets) are unchanged, so the
CPU path stays the default. An idle-GPU run with an idle CPU is still not available.

## RTX 3070 vs original Jetson Nano on the identical input (2026-10-04 19:00 KST)

Same frozen 32-pair Office1-7 neutral recording (manifest `87d5ddbc…`), same runner,
30 frames after 2 warmup, OpenCV 1 thread. Nano: stock L4T R32.7.6 / 4.9.337-tegra,
isolated Python 3.12 runtime, sm_53 cubin via the CUDA driver API; run inside a Nano
window granted by the jetpack-nano-reborn session (`private/v02/nano-gpu-compare-1/`).
RTX 3070: WSL, host load 0.4–1.9 during a coordinated quiet window, but the desktop
compositor keeps idle GPU samples at ~20 %, so its blocks stay labelled CONTENDED; most
Nano blocks are UNCONTENDED. End-to-end median ms (transfers included):

| Profile | Nano CPU | Nano best hybrid | Nano best GPU (hot) | RTX CPU | RTX best GPU (hot) |
|---|---:|---:|---:|---:|---:|
| 424 edge | 268.3 | 245.4 (1.09×) | 69.9 SGM4 (3.8×) | 36.9 | 5.5 SGM4 (6.7×) |
| 424 desktop | 338.2 | 317.8 (1.06×) | 153.6 SGM4 (2.2×) | 50.5 | 18.8 SGM8 (2.7×) |
| 212 edge | 78.5 | 74.8 (1.05×) | 36.6 SGM4 (2.1×) | 10.2 | 4.5 SGM4 (2.3×) |
| 212 desktop | 138.2 | 137.7 (1.00×) | 120.3 SGM4 (1.15×) | 18.3 | 15.4 SGM4 (1.19×) |

**Cross-device determinism:** for every one of the 32 path/profile/size cells the sorted
occupied-map SHA256 is identical on the Nano and the RTX 3070 (CPU 1165 cells at 424 edge
reproduces the v0.1 Nano/WSL value). Hybrids that keep CPU SGBM give ≤1.09× on the Nano;
the device-resident GPU SGM path is the only large gain (3.8× at 424 edge) but is a
different matcher with more capacity resets (SGM8 ends with 0 cells at 424 edge on both
devices), so the CPU path remains the default and GPU SGM stays an optional backend.
Desktop profiles are limited by CPU OctoMap insertion on both devices.
