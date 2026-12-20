# D1/D2/D3: stereo depth error decomposition, boundary-aware stereo and photometric ensemble (v0.2)

Date: 2026-10-04. Worker: Research-Quality (separate worktree, WSL x86 CPU only).
Status: **MEASURED SENSOR AGREEMENT**, pre-registered. Absolute depth accuracy is
still **NOT_ESTABLISHED**. The v0.1 and R1 numbers and judgements are not changed.
The D435 is a reference with its own error, including its own edge artefacts. It
is not ground truth. T265 firmware pose is not used anywhere.

## Verdict summary

| Item | Pre-registered verdict | Class (D9) |
|---|---|---|
| C4 `disc_band`: drop 2 high-side pixels at each stereo jump | **PASS on both runs**. Bleed rate −0.016 / −0.020, coverage loss 0.6 / 0.4 % | A (small product improvement) |
| C5 `edge_snap`: drop pixels between a stereo jump and the grey edge | **PASS on both runs**. Bleed rate −0.007 / −0.011, coverage loss 0.1 / 0.1 % | A (small) |
| C1/C2 stricter LR (1.0 / 0.5 px), C3 occlusion test, C6 uniqueness 15 | FAIL. Bleed not lower; C3 has almost no effect after the LR check | B (negative) |
| C7 block 3 | FAIL (passes office1-7 only; office1-5 bleed CI includes 0; accuracy worse) | B |
| C8 SGBM_MODE_HH | FAIL as a boundary candidate: bleed **+0.064 / +0.065**. It is more accurate off the edges (EXPLORATORY) | B |
| C9 combined confidence, filter at c ≥ 0.25 | FAIL as a filter: coverage −54 / −59 %, and office1-5 bleed rises. As a **ranking** it passed (AUC −0.006 vs texture only, CI < 0 on both runs) | A/B: weak insertion-weight signal |
| D3 V1 CLAHE, V3 gamma 2.0, V4 contrast stretch | FAIL (worse on most metrics) | B (negative) |
| D3 V2 gamma 0.5 | FAIL (passes office1-7; office1-5 bleed +0.011, CI upper +0.022 > +0.01) | B |
| D3 F1 consensus, F2 fill, F3 min-LR fusion | FAIL. Good coverage +0.5 to +1.7 pts, but the bad1 CI upper bound exceeds the +1 pt margin on office1-5 (F1) or on both runs (F2, F3); runtime 5–8× | B (negative) |

Recommended backend: `t265_reborn.depth_quality.BoundaryAwareStereoDepth(mode='disc_band')`
(C4) as an **optional** drop-in. `edge_snap` (C5) is a gentler alternative. The
effect is real but small: about 2 points of bleed rate, about 0.1 px of
fattening width. It does not change the R1 limits (≤ 2 m recommended at
424×400; > 4 m unsupported). No D3 variant is recommended. None of this is
novel (C): LR/occlusion checks, edge-aware confidence and photometric ensembles
are all well studied.

## Inputs, protocol, commands

- Inputs (read-only, shared): the 64 native D435 reference frames used by R1:
  `private/depth-reference/office1-{5,7}-reference-2-header-alias`. The
  reference geometry is identical to R1: the OptiTrack-motion-compensated D435
  cloud, z-buffered into the rectified-left view. Nothing was downloaded. No
  camera, USB, Nano, SSH or ROS was used.
- Protocol: `private/v02-depth-quality/protocol.json`, sha256
  `0e700d60edfad28c66a1d22e0b0302c68880325d6de447e1033607664c09c4ff`, hashed
  at 2026-10-04T03:43:36Z. (The file's own `written_utc` field says 03:45; that
  was typed by hand.) The hash was taken before any candidate output or new D1
  stratum was computed.
  - Every candidate parameter is fixed a priori (OpenCV defaults or common
    practice). Nothing is fitted, so both runs are evaluation data.
  - Improvement requires the criteria to hold on **both** runs. The test is a
    paired cluster bootstrap over frames (B=2000, seed 20261004, 95 %
    percentile CI).
  - The only data-derived constant is R1's frozen offset δ (−0.5988 px at
    424×400, −0.2867 px at 212×200). It is used only in the DIAGNOSTIC
    "offset-removed" columns.
- Command (bounded: `ulimit -v 6 GiB`, `timeout 1800`, `OPENBLAS_NUM_THREADS=1`,
  `cv2.setNumThreads(1)`): `private/v02-depth-quality/run.sh run-1`, which runs
  `python -B experiments/depth_quality_v02.py --reference office1-5=… --reference office1-7=… --protocol private/v02-depth-quality/protocol.json --output private/v02-depth-quality/run-1`.
  - Run: 213 s, peak RSS 924 MB, exit 0.
  - Private result sha256 `14a800ad…a2a1`; script sha256 `edf111e1…c7dd`.
  - Public projection: [depth-quality-v02.json](depth-quality-v02.json). It
    holds the same numbers with per-frame motion rows removed, plus the
    exploratory control.
- Regression gate:
  - The experiment's own rectified-pair matcher reproduced `StereoDepth`'s
    disparity and valid mask bit-exactly on 32/32 frames per run. The
    candidate baseline was re-checked on every frame.
  - D1 overall rows reproduce R1 exactly (e.g. office1-5 424×400: coverage
    0.795, +142 mm, 210 mm, Δd −0.58 px).
- Deviations and notes:
  - (1) A 2-frame smoke run was used only to check the code; its outputs were
    not used.
  - (2) Edge F-score is undefined for C4: it removes exactly the high-side
    stereo jump pixels, so no stereo jump remains to score. It is reported as
    NA. This is a property of the metric, not a fix.
  - (3) An EXPLORATORY registration check shifted the reference ±4 px. The
    near-edge median |Δd| is minimal at (0,0) for office1-5 and (−1,−1) for
    office1-7. Boundary metrics are therefore not dominated by a D435↔T265
    image misregistration larger than about 1 px.
  - (4) Under `unittest discover` the venv's editable install resolves
    `t265_reborn` to the main repo `src`. With `PYTHONPATH=<worktree>/src`, all
    107 tests pass, including 4 new ones.

## D1: error decomposition (baseline StereoDepth, 424×400)

Δd = fB/Z_stereo − fB/Z_D435, so a positive value means stereo reads nearer.
"off-rem" is the DIAGNOSTIC column with δ removed. Cells give office1-5 /
office1-7.

**Calibration vs matcher.** Textured (≥ 8 grey/px), non-edge pixels at 0.5–4 m:

| | office1-5 | office1-7 |
|---|---|---|
| median Δd (≈ constant calibration/rectification offset) | −0.598 px | −0.677 px |
| matcher spread, robust σ_d | 0.36 px | 0.30 px |
| median \|Δd\| raw → offset-removed | 0.63 → 0.24 px | 0.69 → 0.21 px |
| bad1 (\|Δd\|>1 px) raw → offset-removed | 0.170 → 0.089 | 0.164 → 0.046 |
| all valid pixels: bad1 raw → offset-removed | 0.337 → 0.260 | 0.328 → 0.202 |

- Removing the frozen offset halves to two-thirds the error on clean surfaces,
  so on those surfaces the offset is the dominant error. Over all valid pixels,
  most of the > 1 px failures remain after offset removal, so they are matcher
  or scene failures.
- Share of offset-removed bad pixels by cause:
  - low texture (< 4 grey/px): 82 / 85 %;
  - within 3 px of a reference depth edge: 7.4 / 8.8 % (those pixels are only
    3.9 % of valid pixels, about a 2× enrichment);
  - beyond 4 m: 6.8 / 5.8 %.
- At 212×200 the picture is the same: offset −0.285 / −0.397 px, σ_d 0.28 px,
  and off-rem clean bad1 0.034 / 0.022.

**Invalid causes** (fraction of reference-supported pixels):

| | valid | left band x<32 | Z < fB/32 | SGBM no match | LR fail | other |
|---|---|---|---|---|---|---|
| office1-5 424 | 0.795 | 0.023 | 0.007 | 0.083 | 0.087 | 0.006 |
| office1-7 424 | 0.865 | 0.013 | 0.001 | 0.040 | 0.073 | 0.007 |
| office1-5 212 | 0.745 | 0.105 | 0.000 | 0.027 | 0.121 | 0.001 |
| office1-7 212 | 0.766 | 0.095 | 0.000 | 0.011 | 0.126 | 0.002 |

**Distance to the reference depth edge.** All distances, 424×400. Cells are
median signed mm / median Δd px / bad1. "Background side" means the pixel is
behind a nearby surface (in a B_k band); "foreground side" means it is on the
near surface (in an F_k band).

| px from edge | background side o1-5 | background side o1-7 | foreground side o1-5 | foreground side o1-7 |
|---|---|---|---|---|
| 0–1 | −587 / +2.44 / 0.75 | −491 / +2.40 / 0.79 | +158 / −1.16 / 0.57 | +161 / −1.01 / 0.51 |
| 1–2 | −370 / +1.85 / 0.68 | −320 / +1.85 / 0.71 | +143 / −1.07 / 0.54 | +131 / −0.96 / 0.47 |
| 2–3 | −220 / +1.15 / 0.60 | −229 / +1.24 / 0.62 | +133 / −0.98 / 0.50 | +127 / −0.91 / 0.44 |
| 3–4 | −121 / +0.56 / 0.53 | −100 / +0.37 / 0.51 | +126 / −0.95 / 0.48 | +122 / −0.88 / 0.41 |
| 4–6 | −16 / +0.07 / 0.45 | +27 / −0.12 / 0.42 | +119 / −0.92 / 0.46 | +113 / −0.85 / 0.38 |

- Background pixels next to a depth edge read strongly nearer (foreground
  fattening). The effect decays to about zero by 4 px.
- Foreground pixels next to the edge read farther, by about 0.4 px more than
  the constant offset. So both sides blur toward each other. Contributors are
  SGBM aggregation, INTER_AREA downsampling and the D435's own edge.
- At 212×200 the background side is +1.37 / +1.07 px at 0–1 px and about 0 by
  2–4 px.

**Other strata.** All at 1–3 m (full tables in the JSON). Cells are coverage /
σ_d / bad1.

| Stratum | office1-5 | office1-7 |
|---|---|---|
| Grey edge ≤ 1 px | 0.94 / 0.39 / 0.18 | 0.96 / 0.33 / 0.16 |
| Grey edge ≥ 10 px (textureless) | 0.68 / 1.06 / 0.48 | 0.79 / 0.67 / 0.47 |
| Angular rate 0–10 °/s | 0.83 / 0.57 / 0.29 | 0.87 / 0.47 / 0.34 |
| Angular rate 20–40 °/s | 0.74 / 0.87 / 0.43 | 0.91 / 0.38 / 0.31 |
| Angular rate 40–80 °/s | 0.68 / 1.00 / 0.46 | – |
| Blur proxy ≥ 2 px, textured non-edge | 0.94 / 0.50 / 0.22 (off-rem 0.18) | – (max 1.04 px) |
| Blur proxy < 0.25 px, textured non-edge | 0.96 / 0.31 / 0.12 (off-rem 0.05) | 0.98 / 0.28 / 0.15 (off-rem 0.03) |
| Local valid density < 0.25 (valid pixels only) | 0.01 / 3.86 / 0.83 | 0.01 / 2.72 / 0.91 |
| Local valid density ≥ 0.9 | 1.00 / 0.51 / 0.26 | 1.00 / 0.42 / 0.29 |
| Radial angle 0–20° vs 35–60° (textured non-edge) | σ 0.30 vs 0.44 | σ 0.26 vs 0.39 |

- Motion: in office1-5 (exposure field 30000, assumed µs), frames with
  > 20 °/s or a blur proxy > 2 px have about 1.5× σ_d and lower coverage.
  office1-7 (exposure 10000) has no such frames (max blur proxy about 1 px) and
  no clear degradation. Motion is per frame (32 frames per run) and confounded
  with scene content. The exposure unit is an assumption.
- Isolated valid pixels (9×9 valid density < 0.25) are almost always wrong, but
  they are few.
- The periphery has larger spread. This is consistent with R1, which found no
  radial bias trend.

## D2: bleeding metric and boundary-aware candidates

**Bleeding metric** (pre-registered, at the profile resolution):

- Reference disparity d_ref = fB/Z_D435.
- A 4-neighbour pair (p, q) is a **jump** when d_p − d_q ≥ max(2 px,
  0.2·d_p). p is a foreground-edge pixel (FGE).
- **Background band B_k**: reference pixels at rounded Euclidean distance
  k = 1..6 px from the nearest FGE that are also significantly behind the
  13×13 local foreground: d_fg − d_ref ≥ max(2, 0.2·d_fg).
- A B_k pixel is **bled** when stereo is valid and d_stereo ≥ (d_ref + d_fg)/2.
  That is, stereo is closer to the nearby foreground than to its own reference
  background.
- **Bleed rate** = Σ bled / Σ valid over B_1..B_6 (the primary metric).
- **Bleed width** = Σ_k bled_k/valid_k (px). This is the expected fattening
  extent along the boundary normal.
- Also reported: background-band coverage, foreground erosion rate (the mirror
  rule), stereo-vs-reference depth-edge F-score (2 px tolerance), and
  image/depth edge agreement. The fraction of reference FGE within 2 px of a
  Canny(25,75) edge is 0.53 / 0.67.

**Baseline.** Bleed rate is 0.367 / 0.367 and bleed width 2.24 / 2.24 px. The
per-distance rate falls from 0.55 / 0.62 at k=1 to 0.22 / 0.18 at k=6. The
residual at k=6 is not purely fattening: it includes D435 edge errors and
clutter. Background-band coverage is 0.82 / 0.84 and the edge F-score
0.12 / 0.19.

**Candidates versus baseline.** Values are Δ [95 % CI]; each cell gives
office1-5 ; office1-7. "vs control" is the bleed-rate difference against the
baseline thinned to the same per-frame valid count, lowest texture removed
first.

| Cand | Bleed rate | Bleed width px | vs control | Coverage | Bg-band coverage | Non-edge median \|Δd\| | ms |
|---|---|---|---|---|---|---|---|
| C1 lr 1.0 | +0.001 [−0.000,+0.002] ; +0.003 [+0.002,+0.005] | +0.01 ; +0.02 | +0.005 ; +0.001 | −0.008 ; −0.007 | −0.012 ; −0.014 | −0.002 ; −0.002 | 37 ; 39 |
| C2 lr 0.5 | +0.003 [−0.003,+0.008] ; +0.011 [+0.006,+0.015] | +0.02 ; +0.08 | +0.013 ; +0.010 | −0.042 ; −0.037 | −0.067 ; −0.064 | −0.010 ; −0.012 | 37 ; 38 |
| C3 occlusion | +0.000 ; +0.000 | 0 ; 0 | 0 ; 0 | −0.0002 ; −0.0001 | −0.000 | 0 | 38 ; 40 |
| **C4 disc_band** | **−0.016 [−0.023,−0.011] ; −0.020 [−0.024,−0.016]** | −0.09 [−0.13,−0.06] ; −0.10 [−0.12,−0.08] | −0.014 [−0.022,−0.006] ; −0.021 [−0.025,−0.017] | −0.006 ; −0.004 | −0.025 ; −0.032 | +0.000 [−0.002,+0.000] ; +0.000 | 38 ; 40 |
| **C5 edge_snap** | **−0.007 [−0.010,−0.004] ; −0.011 [−0.013,−0.008]** | −0.04 ; −0.05 | −0.007 ; −0.011 (CI < 0) | −0.001 ; −0.001 | −0.010 ; −0.016 | +0.000 ; +0.000 | 39 ; 41 |
| C6 uniq 15 | −0.001 [−0.003,+0.002] ; +0.000 | −0.00 ; −0.01 | +0.008 ; −0.001 | −0.033 ; −0.023 | −0.036 ; −0.032 | −0.014 ; −0.008 | 37 ; 38 |
| C7 block 3 | −0.003 [−0.010,+0.003] ; −0.018 [−0.027,−0.010] | −0.02 ; −0.11 | +0.004 ; −0.020 | −0.023 ; −0.011 | −0.016 ; −0.011 | **+0.016 ; +0.008** (worse) | 38 ; 40 |
| C8 HH | **+0.065 [+0.052,+0.081] ; +0.064 [+0.045,+0.080]** | +0.39 ; +0.37 | +0.066 ; +0.061 | +0.004 ; −0.013 | +0.005 ; +0.022 | −0.036 ; −0.050 (better) | 47 ; 48 |
| C9 conf ≥ 0.25 | +0.038 [+0.007,+0.068] ; −0.090 [−0.121,−0.056] | +0.11 ; −0.66 | −0.011 ; −0.012 | **−0.535 ; −0.593** | −0.441 ; −0.458 | −0.104 ; −0.094 | 40 ; 43 |

Notes on the table:

- The baseline runs at 37.0 ; 38.6 ms median per frame from the rectified pair,
  single thread.
- C4 and C5 meet all three D2 criteria (a, b, c) on both runs, with coverage
  loss ≤ 0.6 %, which is within the ≤ 5 % default rule.
- Per-distance bleed with C4 at k=1..3: 0.540/0.455/0.381 (office1-5) and
  0.606/0.492/0.396 (office1-7), against the baseline 0.555/0.476/0.401 and
  0.624/0.521/0.425.

**EXPLORATORY band-local control** (not pre-registered; not used for the
verdict): `experiments/depth_quality_v02_band_control.py`. It removes the same
per-frame number of pixels uniformly at random from the 2-px band on **both**
sides of every stereo jump, with 5 seeds. The bleed rate only moves from
0.3672 / 0.3665 to 0.3654–0.3658 / 0.3654–0.3660 for the C4 count, and to
about 0.3666 / 0.3663 for the C5 count. C4 reaches 0.351 / 0.347 and C5 0.360 /
0.356. The gain therefore comes from choosing the high (near) side, not from
removing pixels near edges in general.

**C9 as an insertion weight** (sparsification over retaining 100 % to 30 % of
the baseline valid pixels):

- AUC of bad1 is 0.2641 vs 0.2704 for texture-only ranking (office1-5) and
  0.2514 vs 0.2571 (office1-7). The Δ CIs are [−0.0071, −0.0056] and
  [−0.0063, −0.0051], so the "useful ranking" criterion passes.
- The gain is small, and the confidence is a heuristic score, not a calibrated
  probability. Its filtering operating point is not recommended.

**Interpretation.** The other candidates either do nothing to bleeding or make
it worse:

- Stricter LR (C1, C2), the explicit occlusion test (C3) and a higher
  uniqueness ratio (C6) remove pixels mostly away from boundaries. In
  particular, C3 adds nothing after OpenCV's internal disp12 check and the LR
  check.
- Block 3 (C7) is inconsistent across runs and less accurate.
- HH (C8) is the clearest trade-off. Its full 8-path aggregation spreads
  foreground disparity further, adding about 0.4 px of fattening width, while
  it improves off-edge accuracy.

## D3: photometric ensemble (identical frozen stereo pairs)

Transforms of the same 8-bit image add no scene information. Any change here is
matching robustness, **not HDR**. Variants are applied to the rectified pair
with fixed parameters:

- V1: CLAHE, clip 2, tiles 8×8;
- V2: gamma 0.5 (brighten);
- V3: gamma 2.0 (darken);
- V4: joint p1–p99 stretch.

Each variant is matched with the baseline SGBM settings and validity. Values
are Δ vs baseline [95 % CI]; each cell gives office1-5 ; office1-7.

| Cand | Good coverage | bad1 | Median \|Δd\| px | Bleed rate | Coverage | ms |
|---|---|---|---|---|---|---|
| V1 CLAHE | −0.053 ; −0.033 | +0.025 ; +0.018 | +0.026 ; +0.002 | +0.010 ; −0.003 | −0.051 ; −0.027 | 40 ; 39 |
| V2 gamma 0.5 | **+0.018 [+0.011,+0.024] ; +0.028 [+0.023,+0.034]** | −0.007 ; −0.020 | −0.006 ; −0.020 | **+0.011 [+0.001,+0.022]** ; −0.012 | +0.018 ; +0.016 | 38 ; 40 |
| V3 gamma 2.0 | −0.018 ; −0.052 | +0.012 ; +0.044 | +0.014 ; +0.028 | −0.023 ; +0.012 | −0.013 ; −0.023 | 38 ; 40 |
| V4 contrast | −0.015 ; −0.007 | +0.009 ; +0.004 | +0.010 ; +0.002 | −0.001 ; +0.005 | −0.012 ; −0.005 | 39 ; 38 |
| F1 consensus | +0.007 ; +0.007 | **+0.011 [+0.009,+0.013]** ; +0.007 | +0.012 ; +0.004 | +0.003 ; +0.001 | +0.024 ; +0.020 | 287 ; 294 |
| F2 fill | +0.009 ; +0.005 | +0.012 ; +0.010 | +0.014 ; +0.008 | +0.001 ; −0.001 | +0.028 ; +0.022 | 281 ; 285 |
| F3 min-LR | +0.017 ; +0.002 | +0.044 ; +0.036 | +0.058 ; +0.032 | +0.004 ; +0.007 | +0.083 ; +0.052 | 196 ; 203 |

- No D3 candidate passes on both runs.
- V2 (gamma brighten) is the only variant that is consistently better on good
  coverage, bad1 and median on both runs. It fails only the pre-registered
  bleed non-inferiority test on office1-5 (+0.011; the margin is CI upper
  < +0.01). office1-5 is the darker 30 ms run (mean grey 42–74).
- The fusions add coverage, but the added pixels are worse than the baseline
  ones (bad1 rises), and runtime grows 5–8×.
- Matched-coverage table (all candidates thinned by texture rank to 0.6 / 0.7
  of support, in the JSON): V2 has bad1 0.289 / 0.305 against the baseline
  0.302 / 0.318 (office1-5) and 0.248 / 0.254 against 0.267 / 0.276
  (office1-7). The fusions are worse than the baseline at matched coverage.
- **EXPLORATORY** (C8 HH scored with the D3 criteria, which were not
  pre-registered for it): good coverage +0.021 / +0.027, bad1 −0.024 / −0.042,
  median −0.034 / −0.044 px, but bleed +0.065 / +0.064. It would fail D3(d).

## Runtime

Median ms per frame, WSL x86, single thread, rectified pair → final mask; p90
in the JSON:

- baseline: 37 / 39;
- C4: 38 / 40;
- C5: 39 / 41;
- C9: 40 / 43;
- HH: 47 / 48;
- single photometric variants: 38–40;
- fusions: 196–294, because they run 5 SGBM pairs.

The exported module (16 frames, including rectification) took 50 ms median for
`edge_snap`, and 78 ms for `disc_band` with `with_confidence=True`, which runs
one extra right-matcher pass. This says nothing about Nano or CUDA.

## Exported backend (for Lead integration)

`src/t265_reborn/depth_quality.py` provides:

- `BoundaryAwareStereoDepth(calibration, mode='disc_band'|'edge_snap', with_confidence=False, **StereoDepth kwargs)`.
  `compute(frame)` returns a `QualityDepthResult`, a `DepthResult` subclass
  with `removed` and an optional `confidence`.
- It wraps the unchanged `StereoDepth` and only invalidates pixels: no filling,
  no smoothing.
- On 16 real frames it matched the experiment's C4 and C5 masks and the C9
  confidence (masked by the filter) bit-exactly.
- Tests: `tests/test_depth_quality.py` (4 synthetic tests).
- No core file was modified.

## D9 classification

- **A, product engineering:** the C4/C5 boundary filter. This is a small,
  cheap, optional bleed reduction, and the C9 confidence is a weak
  insertion-weight ranking.
- **B, empirical sensor characterization:**
  - the offset vs spread vs failure decomposition;
  - the two-sided edge blur profile;
  - low texture as the dominant cause of failures that remain after offset
    removal;
  - motion-blur sensitivity at 30 ms exposure;
  - the negative results for LR/occlusion/uniqueness/HH/block 3 and for the
    photometric ensemble.
- **C, novel:** nothing claimed. Edge-aware confidence, LR/occlusion checks,
  temporal and ensemble stereo are well studied.

## Limits

- One office environment, one T265 unit, 64 frames (two runs). Motion strata
  are per frame and confounded with scene content.
- The D435 has its own edge fattening, flying pixels and noise, so the bleed
  rate measures disagreement with the D435 boundary, not true boundary
  error. The residual bleed at 6 px shows evaluator and scene effects.
  Registration is checked only to within about 1 px.
- The edge F-score uses the 4-neighbour jump rule, so reference edges that the
  D435 renders as ramps are missed. Absolute F values are low (0.12–0.19) and
  are only comparable between candidates.
- The exposure field unit (µs) is assumed. The blur proxy is rotational only.
- Effect sizes for C4/C5 are small. Downstream benefit (mapping, OctoMap false
  occupancy, D8) is NOT_TESTED.
- WSL x86 CPU only. Nano, CUDA and live T265 are NOT_TESTED.
