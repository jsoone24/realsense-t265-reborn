# D6: deep stereo as an offline reference (RAFT-Stereo, IGEV-Stereo), v0.2

> A-repo note (2026-10-04): kept here as a sensor-characterization report (historical baseline). The experiment code (`experiments/deep_stereo_*.py`) and run scripts were not merged into this platform repo; they are in the B-depth handover package `private/handover/B-depth/20261004-v02/package.tar.gz` (sha256 18da0661…0d152), which records their hashes and worktree base commit private-revision-44.

Date: 2026-10-04. Worker: Platform-DeepStereo (separate worktree, WSL2 x86 +
RTX 3070). Status: **MEASURED SENSOR AGREEMENT, OFFLINE REFERENCE ONLY**.
Absolute depth accuracy is still **NOT_ESTABLISHED**. This is **not** a
production backend, and nothing here changes v0.1, R1 or D1–D3 judgements.
D9 class: **B (sensor characterization)**. Jetson Nano: **NOT_TESTED** (analysis
only, the Nano was not touched).

## Verdict summary

1. **The R1 disparity offset is shared by every matcher.** It is a
   calibration/rectification effect, not an SGBM artefact. On the same
   rectified pairs, two independent deep networks show the same offset as SGBM.
   - Textured, non-edge pixels, median Δd at 424×400: RAFT-Stereo −0.60 /
     −0.66 px, IGEV-Stereo (SceneFlow) −0.65 / −0.69 px, SGBM −0.60 / −0.68 px
     (office1-5 / office1-7).
   - The D435-free motion-stereo check finds the same: stereo − motion =
     −0.41 / −0.52 px (RAFT) and −0.46 / −0.59 px (IGEV), against −0.33 /
     −0.43 px for SGBM.
   - The deep models have essentially no pixel locking (|median error| ≤ 0.07
     px against SGBM's ±0.34 px on the R1 synthetic shift test). That rules out
     the matcher as the cause of the constant offset.
2. **Deep stereo removes most of SGBM's random and catastrophic error, but not
   the bias.** The fairest view is on the same pixels (both valid; post-hoc
   comparison):
   - RMSE: 767–803 mm (SGBM) vs 373–480 mm (RAFT) and 414–540 mm (IGEV).
   - Robust σ_d: SGBM 0.38–0.65 px, RAFT 0.25–0.44 px, IGEV 0.24–0.39 px.
   - Low-texture pixels improve the most (median |error| 224–309 → 152–241 mm).
   - On textured, non-edge pixels the median |error| hardly moves (SGBM
     180–206 mm, RAFT 177–220 mm, IGEV 173–237 mm). That number is dominated by
     the shared calibration offset.
   - Deep models are dense: coverage is 0.999–1.000 raw, or 0.92–0.99 with an
     LR check, against SGBM's 0.75–0.87.
3. **Boundaries behave differently, not uniformly better.**
   - On common pixels, deep models assign foreground depth to background-side
     pixels less often (bleed 0.14–0.35 vs SGBM's 0.34–0.44).
   - They assign background depth to foreground-side pixels more often
     (erosion 0.64–0.78 vs 0.63–0.66).
   - Their median |error| on the edge stratum is higher (221–260 vs 199–204 mm
     at 424×400).
   - Both rates are inflated or deflated by the shared farther-reading bias, so
     only compare rows with each other.
4. **Checkpoint choice matters, and one checkpoint failed.**
   - IGEV-Stereo's **Middlebury** checkpoint (pre-registered) overestimates
     small disparities. On the synthetic test the error is +2 to +6 px for
     d < 8 px, which gives −0.2 to −1.0 m median signed error. It is rejected
     as a reference.
   - IGEV's **SceneFlow** checkpoint (added post hoc) and RAFT's Middlebury
     checkpoint behave correctly.
   - RAFT-Middlebury with fp16 and 8 iterations was unstable on office1-5
     (σ_d 1.1–1.2 px, synthetic error +27 px at d=2.6 px).
   - The RAFT **realtime** checkpoint (7 iterations) stayed close to the full
     model.
5. **Not a product path.**
   - On the RTX 3070 the full models take 240–355 ms per frame at 424×400
     (fp32 or fp16, 32 iterations). RAFT-realtime takes 52–65 ms.
   - The Nano is assessed as implausible for full models. A realtime-class
     model at 212×200 might reach a few Hz only after a TensorRT conversion
     with a grid_sample replacement. That is an estimate, not a measurement.
   - Recommendation: keep deep stereo as an offline reference for
     characterization (B). Do not add it as a backend.

## Inputs, setup, protocol

- **Data (read-only, shared).** The same 64 native D435 references as R1:
  `private/depth-reference/office1-{5,7}-reference-2-header-alias`. The
  per-run `input_result_sha256` values are in the JSON. Nothing was downloaded
  for data. No camera, USB, Nano, SSH or ROS was used. No image left the
  machine.
- **Identical inputs.** The deep models consume exactly the rectified left and
  right uint8 images produced by the unchanged `StereoDepth`: 90° forward view,
  `ResizedSource` 212×200 (f=100 px) and 424×400 (f=200 px), B=63.98 mm.
  - A wrapper replaces only the disparity computation. Rectification maps, ROI
    and K are those of `StereoDepth`.
  - Z comes from the same `_native.depth_from_disparity(d, f, B, offset, 8 m)`.
  - The principal-point offset cx_left − cx_right was verified to be **0.0**
    for every frame, with cx = (w−1)/2 in both rectified views.
  - Disparity follows the corrected convention d = x_left − x_right.
    RAFT-Stereo's output is negated, because it predicts x_right − x_left.
- **Validity.**
  - *raw*: d > 0, inside the left ROI, and x−d inside the image and the right
    ROI. This is the same as `StereoDepth` before its LR check. There is no
    disparity cap: the deep models can measure Z < 0.40 m at 424×400, where
    SGBM's 32-disparity search ends.
  - *lr*: raw plus |d_L + d_R(x−d)| ≤ 1.5 px. d_R comes from the model run on
    the flipped and swapped pair, and the threshold is the same as SGBM's.
- **Evaluator.** The unchanged R1 functions in
  `experiments/depth_accuracy_strata.py` (`run_profile`, `analyse`,
  `motion_stereo`, `counterfactual`, `synthetic_matcher` logic) are called
  through `experiments/deep_stereo_reference.py`.
  - `--model sgbm` reproduces R1 exactly. For office1-7 at 424×400 it gives
    222.47 mm median |error|, 767.57 mm RMSE and +181.25 mm signed over
    2,411,008 common pixels.
  - A deep rerun with saved arrays reproduced its first run to the last digit,
    so the evaluation is deterministic.
- **Protocol.** `private/deep-stereo/protocol-d6.json` (sha256 `85d77216…fa720f`; file
  mtime 12:46:49 KST, before the first deep result at 12:52:57) was written
  before any deep result. It fixes the
  models (RAFT-Middlebury raw and lr, IGEV-Middlebury raw; fp32; 32
  iterations), the input adaptation, the validity rules, the boundary-bleeding
  definition and the runtime/contention rules.
  - **Post hoc**, labelled as such: IGEV-SceneFlow (added after IGEV-Middlebury
    failed); RAFT-realtime and RAFT fp16 with 8 iterations (Nano-relevance
    sensitivity); the classical `disc_band` row; and the common-pixel table.
  - No threshold was changed after results were seen.
- **Boundary bleeding (pre-registered).**
  - A pixel is at a reference discontinuity when, in its finite 5×5 D435
    window, zmax − zmin > max(0.1·zmin, 0.10 m). Let mid = (zmin+zmax)/2.
  - **Bleed** = a background-side pixel (ref ≥ mid) gets stereo Z < mid.
  - **Erosion** = a foreground-side pixel gets stereo Z ≥ mid.
  - This differs from the D2 metric in `reports/depth-quality-v02.md`, so
    absolute values are not comparable with that report.
- **Commands.** Each run is bounded by `timeout 1500`. Threads are 2. The GPU
  allocator cap is 1.9 GiB, through
  `torch.cuda.set_per_process_memory_fraction`, plus about 0.6 GiB of context.
  - Per row: `private/deep-stereo/run.sh <name> <model> [--mask lr] [--iters N --precision fp16]`
    runs `.venv-deep/bin/python -B experiments/deep_stereo_reference.py --reference office1-5=… --reference office1-7=… --protocol private/deep-stereo/protocol-d6.json --model … --output private/deep-stereo/<name>`.
  - Benchmark: the same command with `--benchmark [--onnx] [--bench-variants …]`.
  - Common pixels: `private/deep-stereo/run-common.sh`, which runs
    `experiments/deep_stereo_common_pixels.py` on `--save-pred` runs.
  - Public projection: `experiments/deep_stereo_summary.py … --output reports/deep-stereo-reference.json`.
  - Wall time per deep evaluation was 222–245 s. Peak RSS was 1.5–1.7 GB.
    Every run exited 0.
- **Script versions.** `deep_stereo_reference.py` gained options during the
  task (benchmark, `--save-pred`, classical mode). The deep and SGBM evaluation
  path itself did not change. Each run's JSON records the script sha256 it
  used. The final sha256 is `0fb81020…`.

### Environment and downloads (user-approved scope)

- **Location.** A separate project-local venv,
  `<project>/.venv-deep`, created from Python 3.12.3. It
  holds PyTorch **2.6.0+cu126** (cuDNN 9.5.1) and the NVIDIA runtime wheels.
  The official sources and weights are under `.venv-deep/deep-stereo/`.
- **GPU under WSL works.** Driver KMD 617.14 with CUDA UMD 13.4 gives
  `torch.cuda.is_available()` = True, sm_86, and a correct cuBLAS matmul.
- **Manifest.** [`dependencies-deep-stereo.lock.json`](../dependencies-deep-stereo.lock.json)
  lists every wheel, source zip and weight file with its URL, version, size,
  sha256 and license. Installation used `--require-hashes --no-deps`.
  - **3.119 GB newly transferred** (3.189 GB of artefacts including pip-cache
    hits), under the approved 4 GB.
  - `triton` (253 MB) was deliberately omitted: it is not needed without
    `torch.compile`, and `pip check` reports it missing.
  - Small runtime dependencies required by the official code: timm 0.5.4,
    torchvision 0.21.0+cu126, pillow and opt_einsum.
  - Not installed: scipy, replaced by a runtime stub for a training-only
    import. Also not installed: onnx.
- **Sources.**
  - RAFT-Stereo: princeton-vl, commit `6e93ed21`. MIT license, verified in the
    LICENSE file and GitHub's SPDX. Weights come from the README's
    `models.zip` (sha256 `95c5dbbb…`).
  - IGEV: gangweiX, commit `4a3d937a`, MIT. Weights come from the README's
    Google Drive: middlebury.pth `018b6788…` and sceneflow.pth `ce482e60…`.
  - No separate license is stated for any of the weights, and the licenses of
    their training data were not reviewed.
- **IGEV backbone.** The ImageNet backbone download was suppressed by forcing
  `pretrained=False`. The checkpoint then loads with `strict=True`.
- **Disk side effects.**
  - `.venv-deep` is **not** covered by `.gitignore`: only `/.venv/` is. It is
    kept there as instructed, and the Lead should add `/.venv-deep/`.
  - The first pip install ran without `--no-cache-dir`, so about 2.7 GB of
    wheels were also written to the shared `~/.cache/pip`. This used disk, not
    extra download.

### Domain mismatch

- **Training data.** The models were trained on pinhole RGB data: SceneFlow
  (synthetic), plus Middlebury fine-tuning.
- **Input.** The T265 input is grayscale fisheye, rectified to a 90° pinhole
  view and replicated to 3 channels.
  - It has black out-of-FOV corners and replicate padding to multiples of 32
    (424×400 becomes 448×416).
  - Disparities are small: below about 21 px at 212×200 and about 75 px at
    424×400. The models were trained for up to 192 px or more.
- **No adaptation.** No fine-tuning or other adaptation was done. The IGEV
  Middlebury failure at small disparities is consistent with this mismatch.

## Main comparison: identical inputs and the same evaluator

Held-out office1-7, all D435-supported pixels. Each matcher is evaluated on its
own valid pixels. Cells are median signed / median abs / RMSE in mm; then
coverage, within 10 %, median Δd and robust σ_d in px. The last columns are
textured non-edge (TNE) |error| in mm, TNE Δd in px, and the bleed and erosion
rates.

| Row | Profile | Signed / abs / RMSE | Cov | ≤10 % | Δd | σ_d | TNE abs | TNE Δd | Bleed | Erosion |
|---|---|---|---|---|---|---|---|---|---|---|
| SGBM (current) | 424×400 | 181 / 222 / 768 | 0.865 | 0.407 | −0.70 | 0.49 | 180 | −0.68 | 0.419 | 0.654 |
| Classical D2 `disc_band` (Lead candidate) | 424×400 | 182 / 222 / 767 | 0.861 | 0.407 | −0.70 | 0.49 | 180 | −0.68 | 0.410 | 0.661 |
| RAFT-Stereo Middlebury, raw | 424×400 | 186 / 194 / 383 | 1.000 | 0.459 | −0.66 | 0.31 | 176 | −0.66 | 0.235 | 0.756 |
| RAFT-Stereo Middlebury, LR | 424×400 | 187 / 193 / 374 | 0.983 | 0.463 | −0.66 | 0.31 | 175 | −0.66 | 0.228 | 0.767 |
| IGEV-Stereo SceneFlow, raw (post hoc) | 424×400 | 204 / 208 / 479 | 0.999 | 0.382 | −0.71 | 0.27 | 191 | −0.69 | 0.193 | 0.748 |
| IGEV-Stereo SceneFlow, LR (post hoc) | 424×400 | 204 / 207 / 458 | 0.963 | 0.389 | −0.71 | 0.25 | 189 | −0.69 | 0.184 | 0.759 |
| IGEV-Stereo Middlebury, raw (**failed**) | 424×400 | −188 / 235 / 839 | 1.000 | 0.397 | +0.87 | 2.27 | 227 | +0.74 | 0.835 | 0.162 |
| RAFT-Stereo realtime, 7 it (post hoc) | 424×400 | 175 / 185 / 406 | 1.000 | 0.483 | −0.67 | 0.38 | 176 | −0.66 | 0.251 | 0.732 |
| D435 (the reference) | – | 0 / 0 / 0 by definition | 1 | 1 | 0 | – | – | – | – | – |
| SGBM (current) | 212×200 | 200 / 260 / 802 | 0.766 | 0.367 | −0.38 | 0.38 | 198 | −0.40 | 0.342 | 0.660 |
| Classical D2 `disc_band` | 212×200 | 201 / 260 / 802 | 0.765 | 0.367 | −0.38 | 0.38 | 198 | −0.40 | 0.339 | 0.662 |
| RAFT-Stereo Middlebury, raw | 212×200 | 196 / 224 / 379 | 1.000 | 0.388 | −0.37 | 0.28 | 165 | −0.35 | 0.243 | 0.713 |
| RAFT-Stereo Middlebury, LR | 212×200 | 196 / 224 / 373 | 0.989 | 0.391 | −0.37 | 0.28 | 165 | −0.35 | 0.241 | 0.718 |
| IGEV-Stereo SceneFlow, raw | 212×200 | 204 / 221 / 439 | 1.000 | 0.409 | −0.39 | 0.30 | 159 | −0.35 | 0.174 | 0.706 |
| IGEV-Stereo Middlebury, raw (**failed**) | 212×200 | −894 / 894 / 1345 | 1.000 | 0.101 | +3.84 | 1.59 | 844 | +3.58 | 0.971 | 0.021 |
| RAFT-Stereo realtime, 7 it | 212×200 | 228 / 258 / 471 | 1.000 | 0.355 | −0.42 | 0.39 | 202 | −0.41 | 0.237 | 0.713 |

Diagnosis run office1-5, 424×400 (same column order):

- SGBM: 142 / 210 / 803, coverage 0.795, Δd −0.58, TNE 205 mm, bleed 0.440.
- RAFT raw: 154 / 174 / 478, coverage 1.000, Δd −0.55, TNE 219 mm, bleed 0.367.
- IGEV-SceneFlow raw: 197 / 211 / 562, coverage 0.999, Δd −0.64, TNE 236 mm,
  bleed 0.322.
- IGEV-Middlebury raw: −601 / 601 / 1194 (failed).
- RAFT fp16 with 8 iterations: 48 / 204 / 1026, σ_d 1.09 (unstable).

All bins (distance, angle, texture), the 212×200 rows and the LR rows are in
the JSON.

**About the D435 row.** D435 is the reference and is not ground truth.
Independent evidence carried over from R1: D435 − motion stereo = +0.10 to
+0.15 px in T265 disparity units, about +2 % Z at 2 m.

**Classical candidate.** This is `BoundaryAwareStereoDepth(mode='disc_band')`
from the main repo's `src/t265_reborn/depth_quality.py` (sha256 `e6419e1d…`,
read-only and not modified). It ran through the same wrapper.
- With this report's bleed definition, it lowers bleed by 0.009 / 0.006, at a
  coverage cost of 0.004–0.006.
- That is the same direction as D2, but smaller, because the metric differs.
- Everywhere else it is identical to SGBM, since it only removes pixels.

### Same pixels (both SGBM and the deep model valid; post hoc)

| Run / profile | Common px | Median abs (SGBM / RAFT / IGEV-SF) mm | RMSE mm | σ_d px | Low-texture abs mm | Edge abs mm | Bleed |
|---|---|---|---|---|---|---|---|
| o1-5 212 | 529,700 | 237 / 191 / 212 | 767 / 480 / 540 | 0.41 / 0.33 / 0.30 | 259 / 152 / 197 | 242 / 248 / 248 | 0.350 / 0.286 / 0.303 |
| o1-5 424 | 2,220,682 | 210 / 180 / 211 | 803 / 478 / 529 | 0.65 / 0.44 / 0.39 | 224 / 167 / 204 | 204 / 221 / 241 | 0.440 / 0.354 / 0.304 |
| o1-7 212 | 541,123 | 260 / 232 / 227 | 802 / 373 / 414 | 0.38 / 0.25 / 0.27 | 309 / 241 / 238 | 238 / 247 / 245 | 0.342 / 0.220 / 0.142 |
| o1-7 424 | 2,411,008 | 222 / 192 / 208 | 768 / 376 / 468 | 0.49 / 0.29 / 0.24 | 251 / 193 / 209 | 199 / 236 / 260 | 0.419 / 0.215 / 0.171 |

The IGEV common-pixel counts are up to 1,188 smaller than RAFT's. The pixels
SGBM rejected but RAFT filled (165k–574k) have a median |error| of 152–215 mm
and an RMSE of 399–480 mm. They are roughly as good as the common pixels and
much better than SGBM's own RMSE.

### Distance (office1-7, 424×400, textured non-edge)

Each cell is signed / abs mm.

| Ref Z (m) | SGBM | RAFT raw | IGEV-SF raw |
|---|---|---|---|
| 0.3–0.5 | 14 / 14 | 9 / 11 | 13 / 14 |
| 0.5–0.75 | 29 / 29 | 34 / 34 | 32 / 32 |
| 0.75–1 | 52 / 53 | 53 / 54 | 59 / 59 |
| 1–1.5 | 87 / 89 | 84 / 85 | 89 / 90 |
| 1.5–2 | 186 / 188 | 166 / 168 | 185 / 186 |
| 2–3 | 320 / 324 | 316 / 318 | 328 / 329 |
| 3–4 | 687 / 714 | 669 / 683 | 703 / 711 |

The bias grows as roughly Z² for all three matchers. That is the signature of a
constant disparity offset.

**All pixels, 4–6 m.** SGBM is −986 / 1098 mm, a near-biased failure. RAFT is
+111 / 230 mm and IGEV +951 / 953 mm. The deep models do not show SGBM's
far-range foreground failure.

**All pixels, 6–8 m.** Every deep model reads 5.3–5.6 m nearer than the
reference there (coverage 0.68–0.69). SGBM returns nothing in that bin.

### Systematic decomposition

| Row | o1-7 424: affine a (px) / b | Implied Z² offset px | Stereo − motion px (o1-5 / o1-7, 424) | Synthetic max \|median err\| px |
|---|---|---|---|---|
| SGBM | −0.535 / −0.018 | −0.72 | −0.33 / −0.43 | 0.34 |
| RAFT raw | −0.526 / −0.018 | −0.73 | −0.41 / −0.52 | 0.07 |
| IGEV-SF raw | −0.549 / −0.020 | −0.77 | −0.46 / −0.59 | 0.07 |

Counterfactual, diagnostic only and not adopted: the R1 single offset is frozen
from office1-5 (−0.598 px for RAFT at 424×400). Applied to held-out office1-7,
the RAFT median |error| falls from 194 to 52 mm and TNE from 176 to 39 mm. For
IGEV-SF it falls to 44 / 36 mm. SGBM reaches 87 / 48 mm.

The deep matchers absorb the correction better, because their random error is
lower. Correcting the calibration matters more than changing the matcher.

The reference-free epipolar residual is a property of the rectified images, so
it is identical across rows: median dy −0.06 to +0.004 px.

## Runtime and memory (RTX 3070, WSL2, PyTorch eager)

Fixed office1-7 rectified pairs. Per variant: 2 warm-up frames, then 12 timed
frames, bracketed by `torch.cuda.synchronize`. Before each block, `nvidia-smi`
was sampled for 3 s. A block is labelled **CONTENDED** if the median
utilization was ≥ 10 % or the maximum ≥ 30 %.

During these blocks the foreign load was mostly low: median utilization 1–12 %,
with other processes holding 2.5–3.4 GiB. Several blocks are still labelled
CONTENDED. The other chat's training was not observed at about 96 % during
these runs, so heavier contention would slow the numbers further.

| Model | Precision / iters | 212×200 ms (p90) | 424×400 ms (p90) | Peak alloc / reserved GiB at 424 | Conv+matmul GFLOP at 424 | Labels (212 / 424) |
|---|---|---|---|---|---|---|
| RAFT-Middlebury | fp32 / 32 | 180 (216) | 325 (354) | 0.53 / 0.87 | 2266 | U / U |
| RAFT-Middlebury | fp16 / 32 | 161 (180) | 241 (249) | 0.35 / 0.90 | 2266 | **C** / U |
| RAFT-Middlebury | fp16 / 16 | 87 (92) | 134 (139) | 0.35 / 0.90 | 1307 | U / U |
| RAFT-Middlebury | fp16 / 8 | 49 (54) | 94 (99) | 0.35 / 0.90 | 828 | U / U |
| IGEV-SceneFlow | fp32 / 32 | 197 (256) | 355 (423) | 0.31 / 0.45 | 1876 | U / U |
| IGEV-SceneFlow | fp16 / 32 | 242 (257) | 291 (316) | 0.25 / 0.46 | 1876 | **C** / U |
| IGEV-SceneFlow | fp16 / 8 | 79 (85) | 118 (155) | 0.25 / 0.46 | 600 | U / U |
| RAFT-realtime | fp32 / 7 | 35 (38) | 65 (80) | 0.17 / 0.21 | 179 | U / U |
| RAFT-realtime | fp16 / 7 | 55 (62) | 52 (54) | 0.13 / 0.22 | 179 | **C** / **C** |

U = UNCONTENDED_AT_START; C = CONTENDED.

- **Launch-bound at small sizes.** At 212×200, fp16 is not faster than fp32.
  The iterative GRU is limited by kernel launches at this size.
- **Whole-process GPU memory**, estimated from `nvidia-smi` before and during
  the runs, was about 0.9 GiB. That includes the CUDA context. It stayed below
  the 2.5 GiB budget throughout. The allocator cap of 1.9 GiB was hit only by
  the ONNX export attempt.
- **Evaluation-run timing.** In the evaluation runs, the deep inference for
  left + LR took 310–800 ms per frame on top of SGBM. This is an offline
  workload.
- **Accuracy at fewer iterations.** RAFT-Middlebury with fp16 and 8 iterations
  was unstable on office1-5, as shown above. A low-latency setting therefore
  needs its own accuracy check. Low-latency timings must not be quoted with the
  32-iteration accuracy.

## Jetson Nano deployment assessment (NOT_TESTED, analysis only)

- **Target.** Jetson Nano 4 GB: Tegra X1, sm_53 Maxwell, 128 CUDA cores. The
  repository's Nano runs stock L4T 32.7.6, with CUDA Driver API 10020 per
  `reports/desktop-nano.md`.
  - The JetPack 4.6.x stack is CUDA 10.2, cuDNN 8.2 and TensorRT 8.2.
  - Peak throughput is about 472 GFLOP/s FP16 and 236 GFLOP/s FP32 (NVIDIA
    specification).
- **What deployment would need.**
  1. Leave PyTorch: there are no PyTorch 2.x CUDA builds for sm_53 or CUDA
     10.2. The path is ONNX export, then a TensorRT 8.2 engine.
     - ONNX export is **NOT_TESTED** here. `torch.onnx.export` needs the `onnx`
       package, which is outside the approved scope.
     - The first attempt also hit the allocator cap, because it ran with
       autograd enabled.
     - The iterative GRU loop would be unrolled for a fixed number of
       iterations.
  2. Replace `grid_sample`. RAFT's correlation lookup and IGEV's geometry
     volume use `F.grid_sample`. TensorRT added `IGridSampleLayer` only in
     8.5.1 ([TensorRT 8.5.1 release notes](https://docs.nvidia.com/deeplearning/tensorrt/archives/tensorrt-851/release-notes/tensorrt-8.html)),
     so TensorRT 8.2 on the Nano would need a custom plugin or a gather-based
     rewrite of the 1D lookup.
  3. Fix the iteration count and precision (fp16). Then re-validate accuracy,
     since fp16 with 8 iterations already failed on the desktop.
- **Compute (lower bounds from measured conv/matmul FLOPs, 100 % utilization).**

  | Model | Profile | Lower bound (fp16) | Realistic, 30–50 % utilization |
  |---|---|---|---|
  | RAFT-Middlebury, 32 it | 424×400 | ≥ 4.8 s | about 10–16 s |
  | RAFT-Middlebury, 8 it | 424×400 | ≥ 1.75 s | – |
  | RAFT-realtime | 424×400 | ≥ 0.38 s | – |
  | RAFT-realtime | 212×200 | ≥ 0.10 s | about 0.2–0.35 s |

- **Memory.** Desktop peak allocations are 0.13–0.53 GiB, plus the
  CUDA/TensorRT context. The Nano's 4 GB is shared with the OS and the T265
  pipeline. That is feasible for realtime-class models at 212×200 and tight for
  the full models at 424×400.
- **Verdict.**
  - Full RAFT and IGEV models are **not plausible** as a Nano frame-rate
    backend.
  - A realtime-class model at 212×200 might reach a few Hz after the
    conversion work above. That is unmeasured.
  - Even then, it would not remove the calibration offset, which is the
    largest error term.
  - This analysis does not justify a Nano experiment ahead of a per-device
    disparity-offset calibration.

## D9 classification

- **B (sensor characterization).** Deep stereo serves as an independent
  matcher, confirming that the R1 offset is calibration-side and quantifying
  how much of SGBM's error is matcher noise or failure versus bias.
- Not **A**: it is not adopted and not a backend.
- Not **C**: running pretrained RAFT-Stereo or IGEV on a fisheye-rectified pair
  is not novel.

## Limits

- One indoor environment, one T265 unit and 64 frames. D435 has its own error
  and is not ground truth. Deep stereo is not ground truth either.
- The models were not trained for this domain. One of the three checkpoints
  failed outright, so the choice of checkpoint is itself a result.
- The bleed and erosion rates are confounded by the shared farther-reading
  bias. They are only for comparing rows, and they differ from D2's metric.
- The rows added post hoc are labelled. The common-pixel analysis was decided
  after the first results.
- Timings are WSL2 + RTX 3070 with PyTorch eager, under variable foreign GPU
  load. They are not TensorRT and not Nano. The Nano section is an estimate
  only.
- ONNX/TensorRT conversion was not tried, because the onnx package is outside
  the approved scope.
- `scipy` is stubbed and `triton` is omitted. Neither is used for inference
  here.
