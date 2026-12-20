# v0.2 D4 temporal depth fusion and D8 OctoMap insertion quality

Date: 2026-10-04. Worker: Research-Map (separate worktree, WSL2 x86 Ryzen 5600X CPU only;
not native Ubuntu, not Nano, no GPU stage). The v0.1 judgements and R1 results are unchanged.
Status: **D4 T1 (temporal confirmation filter) PASS on its pre-registered outlier criterion;
D4 T2/T3 (temporal median) FAIL; D8: no insertion policy passed, so no policy is recommended.**

## What was compared, and what was not

- OctoMap is a mapping backend, not SLAM. It integrates the firmware pose plus stereo depth.
  The T265 firmware pose is used **only** as the transform that aligns frames. It is never depth truth.
- The D435 is a reference with its own error. OptiTrack is used only for evaluation:
  motion-compensating the D435 reference (as in R1), building the reference map, and an SE(3)
  trajectory fit.
- Temporal fusion **cannot remove a bias common to all frames**. R1 found a disparity offset of
  about −0.6 px at 424×400, which gives a Z²-growing positive bias. The fused signed error stays
  within a few mm of the single-frame signed error: office1-7 T2 +157 mm vs +157 mm. A synthetic
  test (`test_common_bias_is_not_removed`) asserts this behaviour.

## Data, protocol and commands

- **Inputs** (read-only, nothing downloaded or duplicated):
  - OpenLORIS office1-5 (45 s) and office1-7 (35 s): the sha256-verified Y8 fisheye images.
  - The 200 Hz pose stream that the **new physical T265** produced from those raw images plus
    IMU (raw-only firmware case `raw-1`; the source bag has no pose). This firmware output is
    already captured; no hardware was used here.
  - The 32 hash-verified native D435 reference frames per run.
  - OpenLORIS OptiTrack.
  - Input hashes are in `reports/v02-map-quality.json`.
- **Stereo**: the live-desktop profile with no matcher change. That is `StereoDepth` at 424×400,
  32 disparities, block 5, LR check, 90° forward view and max depth 4.0 m.
- **Protocol** `private/map-quality/protocol.json`, registered **2026-10-04T03:46:24Z** with
  sha256 `0662437b1affc2278cd0b40ff22fd839b17f8ec92a5a0705e8bd3480402878af`. It was written before
  any candidate output existed. It fixes:
  - the split: office1-5 = development (nothing was tuned on it), office1-7 = held-out verdicts;
  - the candidates, metrics, tolerances, bootstrap and pass criteria.
  - Nothing was changed afterwards. Everything else in this report is marked EXPLORATORY.
- **Commands.** All runs were bounded: `ulimit -v 6 GiB`, timeout, `OPENBLAS_NUM_THREADS=1`,
  `cv2.setNumThreads(1)`, one process. `private/map-quality/py.sh` is the wrapper (venv python,
  worktree `src` plus `build/native`).
  - `py.sh experiments/temporal_fusion_d4.py --protocol private/map-quality/protocol.json --output private/map-quality/d4-run-1`
    took 46 s with a peak RSS of 284 MB and exit 0.
  - `run-d8.sh d8-run-1` runs `experiments/octomap_quality_d8.py`. It took 7 min 23 s with a
    peak RSS of 406 MB and exit 0.
  - EXPLORATORY: `experiments/temporal_fusion_d4_controls.py` and `experiments/map_policy_runtime.py`.
  - `python -m unittest discover -s tests`: 111 tests, 1 skipped, OK. This includes the new
    `tests/test_map_quality.py` (7 synthetic tests).
- **Private result sha256**:
  - D4 `6a9fee17…`, D8 `e880b947…`;
  - controls `0c864320…`, runtime `ef90248a…`;
  - the full hashes are in the JSON.
  - D4 recorded the `map_quality.py` hash before a later speed-only change to `VoxelConfirm`.
    That class is not used by D4, and `temporal_confirm` was unchanged.

## D4: k-of-N temporal confirmation

**Method.**
- **Alignment.** The current frame f is fused with history frames f−2, f−4, f−6 and f−8. That is
  30 Hz with stride 2, close to the ~15 Hz live processing rate. Each history depth map is turned
  into points and moved into the current rectified camera with
  `inv(world_rectified(pose_f)) · world_rectified(pose_j)`, using the firmware pose and the
  firmware `T_pose_left`. It is then nearest-pixel z-buffered; holes stay NaN.
- **Tolerance.** τ(Z) = max(5 cm, 2·Z²·0.30 px/(f·B)). The 0.30 px comes from R1's σ_d.
- **Pixel classes.**
  - agree: |Ẑ−Z| ≤ τ;
  - conflict: history nearer, or history farther;
  - no evidence: a disocclusion or out of view;
  - confirmed: at least k agree;
  - inconsistent (rejected): at least k conflicts and fewer than k agreements. This catches moving
    objects, occlusion changes and local pose error;
  - unconfirmed (rejected): everything else.
- **History-frame rejections.**
  - A missing pose, or a pose bracket over 25 ms.
  - Firmware confidence < 2. If the *current* frame has confidence < 2, the frame falls back to
    single-frame depth.
  - A pose epoch different from the current frame.
  - Whole-frame disagreement, which signals pose error or large motion: overlap < 10 % of the
    current valid pixels, or agreement < 50 % within the overlap.
  - If fewer than k history frames survive, the output is single-frame depth, counted as a fallback.
- **What happened in this data.** No history frame was rejected for any reason, and no target fell
  back. That is because the firmware confidence was 2–3 throughout and there were no resets.
  **The rejection paths were therefore exercised only by the synthetic tests, not by real data.**

**Coverage-matched results on held-out office1-7** (32 targets; the reference is restricted to
0.4–4 m). For office1-5 see the JSON; every direction is the same there.

| | Retention of T0-valid | Confirmed / inconsistent / unconfirmed | Noise ratio on S_c [95 % CI] | Gross-error ratio vs T0-all [CI] | Median abs T0 → cand (mm) | Median signed (mm) | Fusion ms median / p95 |
|---|---|---|---|---|---|---|---|
| T1 (k2/N4, keep current) | 0.819 | 0.766 / 0.155 / 0.079 | 1.000 (identical values) | **0.665 [0.628, 0.696]** | 184 → 184 | +157 → +157 | 19.9 / 27.2 |
| T2 (k2/N4, median) | 0.819 | same mask | 0.916 [0.903, 0.930] | 0.597 [0.562, 0.628] | 184 → 183 | +157 → +157 | 33.0 / 44.4 |
| T3 (k1/N2, median) | 0.866 | 0.821 / 0.138 / 0.041 | 0.945 [0.932, 0.957] | 0.687 [0.658, 0.712] | 185 → 184 | +160 → +157 | 18.0 / 24.8 |

Definitions and reading of the table:
- **Gross error** means |error| > 0.25·Z_ref.
- **The single-frame baseline T0** has a gross rate of 13.4 % and covers 78.5 % of the
  reference-supported pixels.
- **Noise** = robust σ in the 1–2 m and 2–3 m bins on the same pixels. In the 2–3 m bin, T2
  lowers it from 0.171 to 0.159 m. In the 3–4 m bin T2 is *worse* (0.574 → 0.605 m), where
  far-range mismatches dominate.
- **Inconsistent pixels split evenly** between "history nearer" (7.8 %) and "history farther" (7.7 %).
- **Edges** (the R1 edge definition): signed error is lower at edges (+93 mm vs +163 mm on
  non-edge pixels), consistent with foreground fattening. T2 leaves edge error unchanged
  (abs 164 → 164 mm) and lowers edge gross errors by 5 %. Temporal fusion therefore does
  **not** repair edge fattening.
- **Secondary held-out-frame check.** Depth at f is warped into frame f+2, which is never used for
  fusion. Agreement within τ with the single-frame depth of f+2 rises from 0.802 (all T0 pixels) to
  0.881 (T1-kept pixels). That gain is a selection effect: T0 on the same pixels also gives 0.881.
  T2 reaches 0.896.

**Pre-registered verdicts (office1-7)**

| Candidate | Result | Reason |
|---|---|---|
| T1 | **PASS** | gross-error ratio ≤ 0.80 with CI upper < 1, retention ≥ 0.70, runtime ≤ 25 ms, office1-5 in the same direction |
| T2 | **FAIL** | noise ratio 0.916 > 0.90, and runtime 33 ms > 25 ms |
| T3 | **FAIL** | noise ratio 0.945 > 0.90 |

T1 caveats:
- Retention on office1-5 is 0.690, just below 0.70. The protocol only required the direction to
  match on office1-5, so the verdict stands, but this is reported.
- T1's runtime was 19.9 ms in D4. In the later EXPLORATORY load test it was 54 ms (see Runtime).

**EXPLORATORY coverage-matched controls for T1.** Each control keeps the same number of pixels
per target as T1. Cells are gross-error ratios versus T0-all.

| Control | office1-5 | office1-7 |
|---|---|---|
| T1 temporal confirmation | 0.544 | 0.665 |
| Nearest-first range cut | 0.730 | 0.743 |
| Random subset | 0.956 | 1.009 |

The M1 single-frame confidence mask (discontinuity plus texture) keeps only 21–23 % of pixels, at
a ratio of 0.14–0.22. Below 2 m, T1's gross rate is 5.3 % vs 11.9 % for T0 (office1-5).

T1 therefore removes more outliers than a plain range cut at the same coverage. It does this by
rejecting temporally inconsistent pixels.

## D8: OctoMap insertion policies vs the D435+OptiTrack reference map

**Reference map.**
- 32 hash-verified native D435 frames per run (848×480, d400_depth pinhole K) were used, keeping
  points with Z in 0.3–4.0 m.
- Points were transformed with `T_gtmap_base(t_depth) · T_base_d400color · T_d400color_d400depth`.
  These are the published `/tf_static` rows and the OptiTrack pose interpolated to the depth
  stamp, with a bracket of at most 25 ms.
- A reference-occupied voxel is a 0.08 m mocap-grid voxel with at least 3 D435 points in at least
  one frame. This gives 54,133 voxels (office1-5) and 44,474 (office1-7).
- **Reference-free**: in at least one D435 frame, the voxel projects onto a valid pixel and lies
  more than τ in front of the measured surface.
- **Covered** (the denominator for missing surfaces): within 4 m and inside the 424×400 rectified
  frustum of at least one processed T265 frame, using the OptiTrack camera pose.

**T265 maps.**
- Every 2nd frame (15 Hz) with a firmware pose was processed: 663 frames (office1-5) and 505
  (office1-7).
- The backend is the unchanged native `LocalMap` through `OctomapMapper`, with the live-desktop
  settings: 0.08 m, 2M nodes, 2048 points and 4 m. The policies only remove points before
  `integrate`.
- The policies are:
  - M0: baseline;
  - M1: drop discontinuities (5×5 window) and low texture (< 4 grey/px);
  - M2: voxel confirmation, at least 2 distinct frames out of the last 8;
  - M3: 2 m range;
  - M4: M1 + M2;
  - M5: D4 T1 pixel confirmation.

**Alignment** (trajectory only, map content never used).
- SE(3) from the firmware to the mocap world was fitted on the T265 rectified-camera poses:
  firmware `T_fw_pose·T_pose_left` versus mocap `T_gtmap_base·T_base_fisheye1`. Rotation is the SVD
  projection of ΣR_g·R_fᵀ, and translation is the mean residual.
- Residual position RMSE / max:
  - office1-5: 0.057 / 0.107 m, rotation median 2.1°;
  - office1-7: **0.142 / 0.241 m**, rotation median 1.5°.
- This firmware drift is the same size as τ = 0.16 m. That is why every policy was also run with
  OptiTrack poses, labelled **DIAGNOSTIC-ORACLE-POSE** (never a candidate).
- Distances were measured between voxel centres on the mocap grid after quantizing the aligned
  T265 centres, so quantization adds up to 0.07 m.

**Results, held-out office1-7, firmware pose, τ = 0.16 m.**
- FO and missing-surface CIs come from a paired 1 m-block bootstrap.
- Thickness and duplicates are measured along the reference normal (3,734 planar normals).
- "Removal" is the share of occupied voxels lost between consecutive snapshots taken every 25
  frames. "Transient" is the share of ever-occupied voxels that are absent from the final map.

| Policy | Occupied | False-occupied rate (FO ratio [CI]) | Unverifiable | Missing surface (Δ [CI]) | Missing at τ 0.32 | Thickness median / p90 m | Duplicate | Removal / transient | Nodes | Integrate ms (D8 run) |
|---|---|---|---|---|---|---|---|---|---|---|
| M0 | 35,739 | 0.025 | 61 % | 0.417 | 0.144 | 0.24 / 0.48 | 0.26 | 0.103 / 0.41 | 184k | 15.0 |
| M1 | 15,230 | 0.035 (1.39 [1.04, 1.94]) | 35 % | 0.570 (+0.153 [0.108, 0.205]) | 0.259 | 0.20 / 0.40 | 0.18 | 0.064 / 0.25 | 73k | 10.2 |
| M2 | 34,506 | 0.025 (1.02 [0.93, 1.12]) | 59 % | 0.424 (+0.007) | 0.138 | 0.24 / 0.48 | 0.24 | 0.098 / 0.39 | 166k | 27.6 |
| M3 | 15,999 | 0.061 (2.44 [1.72, 3.64]) | 26 % | 0.600 (+0.183) | 0.452 | 0.24 / 0.48 | 0.19 | 0.059 / 0.21 | 52k | 6.0 |
| M4 | 13,103 | 0.030 (1.22 [0.89, 1.60]) | 32 % | 0.610 (+0.193) | 0.314 | 0.20 / 0.40 | 0.16 | 0.063 / 0.24 | 61k | 12.2 |
| M5 | 32,325 | 0.021 (**0.83 [0.65, 1.04]**) | 56 % | 0.422 (+0.005 [−0.012, 0.025]) | 0.124 | 0.24 / 0.52 | 0.23 | 0.083 / 0.35 | 140k | 32.0 |
| M0 oracle pose (diagnostic) | 36,041 | 0.017 | 57 % | 0.352 | 0.106 | 0.24 / 0.48 | 0.19 | 0.103 / 0.40 | 182k | — |
| M5 oracle pose (diagnostic) | 33,018 | 0.012 (0.68 [0.46, 0.95]) | 52 % | 0.359 | 0.091 | 0.24 / 0.48 | 0.19 | 0.084 / 0.34 | 139k | — |

On office1-5 (development), the M0 FO rate is 0.027 and the missing-surface rate 0.390.

| Policy (office1-5) | FO ratio | Missing Δ | Note |
|---|---|---|---|
| M1 | 0.64 | +0.053 | **opposite FO direction to office1-7** |
| M2 | 0.98 | −0.014 | |
| M3 | 4.13 | +0.141 | |
| M4 | 0.26 | +0.110 | **opposite FO direction to office1-7** |
| M5 | 0.85 [0.67, 1.05] | **−0.064** | missing surfaces decrease |

No run reached a capacity reset at the 2M budget. Final OctoMap memory was 1.4–8.3 MB.

**Pre-registered D8 verdicts (office1-7): no policy passed, so none is recommended.**

| Policy | False-occupied | Missing | Runtime | office1-5 consistency |
|---|---|---|---|---|
| M1 | fails | fails | passes | fails |
| M2 | fails | passes | fails | passes |
| M3 | fails | fails | passes | fails |
| M4 | fails | fails | passes | fails |
| M5 | fails | passes | fails | passes |

M5 is the closest. Its FO ratio of 0.83 misses the ≤ 0.80 bound and its CI crosses 1, and its
added time is about 17 ms against a 10 ms limit.

**Findings and caveats**

1. **A pure range cut makes the map worse in this implementation.** M3 removed points beyond 2 m
   *before* insertion, and the binding also skips rays beyond `max_range`. So M3 loses the
   free-space carving that clears spurious cells. The FO rate rises 2.4–4.7× and missing surfaces
   rise 14–24 points.
   - The live profiles use a 4 m range. Any future near-range limit should truncate rays (insert
     free space up to the limit) rather than drop points.
   - This was not tested here; it is a backlog idea.
2. **The firmware pose contributes a large share of the map error.** Swapping in the OptiTrack
   pose, with the same depth, lowers the M0 missing-surface rate from 0.417 to 0.352 and the FO
   rate from 0.025 to 0.017 on office1-7. The remaining missing surfaces at τ = 0.16 m (35–42 %)
   drop to 9–14 % at τ = 0.32 m. That is consistent with R1's Z²-growing stereo bias displacing
   surfaces 0.15–0.3 m at 1.5–3 m. No insertion policy can fix that bias.
3. **The baseline map is unstable over time.** Between snapshots, 7–10 % of occupied voxels are
   removed, and about 40 % of all voxels ever occupied are gone from the final map.
   - M1 and M4 roughly halve this, but by inserting about 60 % fewer cells, at the cost of 15–19
     points more missing surfaces.
   - Surfaces are 2–3 voxels thick (median 0.20–0.24 m), and 23–26 % of normals show duplicate
     layers.
4. **The false-occupied rate is a weak discriminator here.** 56–61 % of baseline occupied voxels
   are unverifiable: the reference has only 32 D435 frames, and the D435's vertical FOV is narrower.
   The verifiable FO rate is already low (2–3 %).
   - M1 and M4 flip direction between the two runs, so they are not robust.
   - M5 is the only policy that lowered FO on both runs (0.85 and 0.83) without raising missing
     surfaces.

## Runtime (424×400, this CPU)

| | D8 run (machine shared, load ≈ 3–5) | EXPLORATORY dedicated run (load ≈ 6.5) |
|---|---|---|
| Depth (image load + resize + SGBM + LR check) | ~51 ms | ~53 ms |
| Integrate: M0 / M1 / M3 / M4 | 15.0 / 10.2 / 6.0 / 12.2 ms | 13.7 / 7.6 / 4.6 / 11.8 ms |
| M2 (filter / total) | — / 27.6 ms | 24 / 44 ms |
| M5 (filter / total) | — / 32.0 ms | 54 / 70 ms |

T1/M5 cost 20 ms in D4 and 54 ms under the heavier load. Its four reprojections are the cost, and
it is **not live-ready at 15 Hz** without a cheaper implementation (native or decimated).

## D9 classification

- **A, product engineering**
  - The `PolicyMapper` drop-in, which plugs into the existing LiveMapper mapper hook (tested).
  - The finding that point-dropping range limits remove free-space clearing.
  - Policy runtimes.
- **B, sensor characterization**
  - Temporal fusion does not reduce the common stereo bias.
  - Temporal median reduces noise only 5–8 %.
  - About 15 % of pixels per frame are temporally inconsistent.
  - The map error splits into firmware drift, the Z² stereo bias, and transient voxels.
- **C, potentially novel: none.** Temporal confirmation and confidence-weighted insertion are
  well-studied (for example multi-view depth fusion, and the probabilistic OctoMap update itself).
  Nothing here is claimed as new.

## Recommendation

- **D4.** T1 met its pre-registered outlier criterion on held-out data. As a depth *filter* it
  removes about one third of gross outliers while keeping 82 % of pixels. A range cut at the same
  coverage removes only about a quarter. Temporal median fusion (T2/T3) did not meet its noise
  criterion.
- **D8.** No mapping insertion policy met the pre-registered criteria, so **no policy is
  recommended** for LiveMapper. Keep `OctomapMapper` (M0) as the default.
- **Optional, unproven.** `PolicyMapper(('temporal-confirm',))` is available as an opt-in
  research tool. It has not been shown to improve the map, and it costs 20–55 ms per frame on this
  CPU.
- **Safety note.** Temporal confirmation suppresses newly appearing and moving obstacles until
  they have been seen k times, about 130 ms at 15 Hz. In this data, 7.7 % of pixels were
  "history farther" conflicts, consistent with a new foreground. Do not use it for immediate
  obstacle avoidance.

## Limits

- **Scope of the data.** One office environment, two sequences and one T265 unit. There are 32
  D435 frames per run, which makes the reference map sparse in time. The D435 has its own bias,
  roughly +2 % Z relative to motion stereo in R1.
- **Firmware pose.** It is the new physical device's output on replayed images. It is not
  OpenLORIS's original T265 pose, and it showed no confidence drops or resets, so the real-data
  pose-rejection paths are untested.
- **Evaluation geometry.**
  - The voxel distance quantization is up to 0.07 m.
  - Pruned OctoMap leaves are exported at their centre.
  - Alignment drift of 0.14–0.24 m on office1-7 is the same size as τ.
- **Runtimes.** Measured on WSL on a shared machine; not on Nano and not with a GPU.
- **Hardware and side effects.** No device, USB, SSH, ROS or network was used. STATUS,
  feature-matrix and README were not modified, and nothing was committed.
