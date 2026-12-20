# D10: direction-dependent stereo observability on the T265 dual fisheye (v0.2 research)

> A-repo note (2026-10-04): kept as a sensor-geometry characterization and research verdict (historical baseline). `src/t265_reborn/directional.py`, its tests and experiments were not merged into this platform repo; they are in the B-depth handover package `private/handover/B-depth/20261004-d10/package.tar.gz` (sha256 82a0132d…4c68b, worktree base private-revision-36).

Date: 2026-10-04. Worker: Research-Directional (separate worktree, WSL x86 CPU
only). Status: **MEASURED SENSOR AGREEMENT** against D435. D435 is a reference
with its own error, not ground truth, and absolute accuracy remains
**NOT_ESTABLISHED**. No camera, USB, Nano, SSH or ROS was used. The GPU was used only for one
exploratory, contended check (section 6). Nothing was downloaded except the bibliographic pages read for prior work.

**Verdict: ENGINEERING_BENEFIT_ONLY.** It follows the pre-registered rule.
Observability-driven allocation never met the RESEARCH_CANDIDATE rule:

- Replicated held-out wins were needed at two or more cost levels. Only one was found.
- In a cost-matched exploratory check, the equal-σ warp lowered the held-out
  angular spread by 4–6 %, but by only 0.5–2.7 % on the calibration run.
- The "utility" rule (coarser where the effective baseline is small) was
  consistently worse.

The useful outcome is engineering. A spherical-epipolar view with the margins
counted in its cost removes the R1 left-band and near-range losses: +4–7 pp
coverage on the common core set, at 0.83× the default cost, with paired accuracy
within ±2.3 %. These view constructions are prior art.

## Inputs, protocol, commands

- **Inputs (read-only, shared):** the R1 references
  `private/depth-reference/office1-{5,7}-reference-2-header-alias`, with result.json
  sha256 `73c48f76…2b00` and `bb46566e…61a2`, 2×32 frames. The published T265 KB4
  calibration is identical in both runs; calibration.json sha256 is
  `de7c65e7…bcbc` for office1-5.
- **Protocol:** `experiments/directional_protocol.json`, sha256
  `5be5a580…9a9c`. The frozen copy `private/d10/protocol-frozen.json` was
  registered at **2026-10-04T04:00:02Z**. That was after the calibration-only
  geometry, and before any candidate view had been computed on image data.
  - It fixes the split, the candidates, the k grid, the extents, the metrics,
    the W1/W2 rules and the verdict rule.
  - Calibration split = office1-5. Its only fitted quantity is the matcher
    multiplier g(LR residual, texture).
  - Held-out split = office1-7. This is the same split as R1, whose office1-7
    baseline aggregates were already public.
- **Commands.** All runs used `private/py.sh`, which sets `ulimit -v 6 GiB`,
  `timeout`, `OPENBLAS_NUM_THREADS=1` and a single OpenCV thread:
  - `python -B -m unittest tests.test_directional`: 5 tests. The full suite passed: 109 tests (1 skipped) at `private-revision-39`, and 126 tests (7 skipped) after the fast-forward to `private-revision-36`.
  - `experiments/directional_geometry.py --calibration …/office1-5-first45s/calibration.json --output private/d10/geometry-2`.
  - `private/run-eval.sh eval-4`, which runs `experiments/directional_observability.py`
    with both runs and the frozen protocol. Wall time 5 min 18 s, peak RSS
    2.0 GB. eval-3 and eval-4 give identical numbers apart from timings; eval-4
    matches the final source hashes.
  - `private/run-cuda.sh cuda-1` runs `experiments/directional_cuda.py`
    (**EXPLORATORY**, GPU, contended). Result sha256 `69b95992…dad5`.
  - `private/run-explore.sh explore-1` runs `experiments/directional_exploratory.py`
    (**EXPLORATORY**, post hoc). Wall time 7 min 47 s.
  - `experiments/directional_summary.py --project …` writes the public
    projection [directional-observability-v02.json](directional-observability-v02.json),
    which holds aggregates only.
- **Raw results (private, ignored):**

  | Run | sha256 |
  |---|---|
  | `private/d10/eval-4/result.json` | `80f50453…21c9` |
  | `explore-1/result.json` | `10fd3204…1b8f` |
  | `geometry-2/result.json` | tables identical to geometry-1 (`24255030…964b`) |

  The geometry run also writes NPZ and PNG maps. Source hashes are in the JSON.
- **Baseline reproduction:** office1-7 424×400 reproduces R1 exactly:
  222.47 mm median abs over 2,411,008 common px. office1-5 gives 210.05 mm over
  2,220,682 px.

### Definitions

- **Frame.** Rectified-left frame of the calibrated pair, the same R1 rotation
  as `StereoDepth`.
  - β = asin(x): the angle from the plane perpendicular to the baseline.
  - α = rotation about the baseline.
  - The effective baseline is B·cos β, with B = 63.98 mm.
- **Reference grid.** The R1 default-view grid (424×400, f = 200). Each
  candidate is looked up per reference ray (nearest pixel), so each ray counts
  once, deduplicated.
- **S_core:** reference pixels with u ≥ 34 (where the default view has its full
  32-disparity search) and 0.45 ≤ Z ≤ 6 m. It removes the R1 left band. All
  verdict comparisons are paired on S_core.
- **σδ:** the robust σ of the angular disparity error B·cosβ·(1/r̂ − 1/r_ref),
  in mrad. It is the random component. The R1 constant offset, ≈ −2.1 to
  −3.0 mrad median here, is common to all views.
- **Cost:** matched width (including margins) × height × numDisparities. It is
  deterministic. Wall time is from a shared CPU and is secondary.

## Prior work (accessed 2026-10-04) and what differs

| Work | Venue | Overlap with this test |
|---|---|---|
| Abraham & Förstner, "Fish-eye-stereo calibration and epipolar rectification" (doi:10.1016/j.isprsjprs.2005.03.001) | ISPRS J. P&RS 59(5), 2005 | Fisheye-pair rectification to epipolar images beyond 180°. Our lat-long and spherical-epipolar views are this family. |
| Pollefeys, Koch, Van Gool, "A simple and efficient rectification method for general motion" (doi:10.1109/ICCV.1999.791262) | ICCV 1999 | Polar rectification around the epipole. |
| Shigang Li, "Binocular Spherical Stereo" (doi:10.1109/TITS.2008.2006736) | IEEE T-ITS 9(4), 2008 | Spherical model and lat-long rectification of a fisheye pair. A depth-error-vs-direction analysis was not confirmed from the abstract. |
| Roxas & Oishi, "Variational Fisheye Stereo" (doi:10.1109/LRA.2020.2967657, arXiv 1909.07545) | IEEE RA-L 5(2), 2020 | Real-time variational matching along epipolar curves without rectification, **on an Intel T265**. No per-direction allocation. |
| Meuleman, Jang, Jeon, Kim, "Real-Time Sphere Sweeping Stereo from Multiview Fisheye Images" (doi:10.1109/CVPR46437.2021.01126) | CVPR 2021 | **Closest.** Its "adaptive spherical matching" picks the camera per direction by how much a ray's projection changes between depth candidates, which is an observability measure. The method detail was read via the KAIST patent US12015755B2; the paper PDF could not be opened. |
| Gallup, Frahm, Mordohai, Pollefeys, "Variable Baseline/Resolution Stereo" (doi:10.1109/CVPR.2008.4587671) | CVPR 2008 | Allocates baseline and resolution for a constant depth error at minimum compute, by depth rather than direction. |
| Pulling, Tan, Hu, Scherer, "Geometry-Informed Distance Candidate Selection for Adaptive Lightweight Omnidirectional Stereo Vision with Fisheye Images" (doi:10.1109/ICRA57147.2024.10611359) | ICRA 2024 | Geometry-derived candidates at even ray-angle steps, which is close to our disparity-range adaptation. Whether this is per direction is not confirmed. |
| Häne et al., plane-sweep dense matching on fisheye (doi:10.1109/3DV.2014.77) | 3DV 2014 | Direct fisheye matching. |
| Won, Ryu, Lim, SweepNet (ICRA 2019) / OmniMVS (ICCV 2019) | — | Spherical sweep. SweepNet averages pairs. |
| Eder et al., "Tangent Images…" (doi:10.1109/CVPR42600.2020.01244) | CVPR 2020 | Icosahedral tangent-plane tiling (spherical subdivision). |
| Wang et al., 360SD-Net (doi:10.1109/ICRA40945.2020.9196975) | ICRA 2020 | Equirectangular stereo with a polar-angle input. |
| Jiang et al., RomniStereo (doi:10.1109/LRA.2024.3357315) | IEEE RA-L 2024 | Learned adaptive weighting of sweep outputs. |
| Li et al., MODE (ECCV 2022); Deng et al., OmniStereo (CVPR 2025) | — | Multi-pair and 360° stereo fusion and projections. |
| Jiang et al., "Fisheye Stereo Vision: Depth and Range Error" (arXiv 2602.02973) | preprint 2026 | Analytic depth/range error vs incidence angle. The B·cosθ form was not verified in the text. |
| Intel `t265_stereo.py` (librealsense v2.50.0 example) | — | 90° virtual pinhole with SGBM. States that T265 depth quality is limited. Reports no accuracy numbers. |

Fisheye tiling, cubemaps, equirectangular or spherical rectification, the
conformal ("Mercator about the epipoles") warp and confidence-weighted fusion
are all treated as **known**. The concrete difference tested here is narrower:

- a **single fixed** factory-calibrated pair, so there is no camera choice;
- one per-direction field (B·cosβ, the triangulation angle and the native KB4
  epipolar pixel density) used jointly to set the angular resolution warp, the
  disparity search, and the per-ray confidence for fusion and map insertion;
- verification against an independent D435 reference on held-out data.

The search found no paper doing exactly this on a T265. That is a statement
about the search, not proof of absence.

## 1. Directional geometry (calibration only)

The common visibility covers 5.72 sr (|β|, |α| ≤ 84.5°). The default 90° view
covers 2.16 sr. The largest centred lat-long square inside the common FOV is
±72°.

The **D435 reference covers only |β| ≤ 46.6° (p99 44.5°) and |α| ≤ ≈30°**,
about 1.5 sr, or ~26 % of the common FOV. Inside it, B_eff ≥ 0.69·B. The
low-observability directions (|β| > 50°) therefore **cannot be validated** with
this data.

Means over common-visible directions in each |β| band:

| abs β | B_eff (mm) | Intersection angle 0.5 / 1 / 2 / 4 m (°) | Native epipolar px/rad (min cam, 848×800) | σ_r at 2 m for 1 mrad (mm) | σ_r at 2 m for 0.3 px half-res (mm) | Default-view oversampling vs half-res native |
|---|---|---|---|---|---|---|
| 0–10° | 63.7 | 7.26 / 3.64 / 1.82 / 0.91 | 323 | 63 | 118 | 1.5× |
| 20–30° | 57.9 | 6.63 / 3.32 / 1.66 / 0.83 | 325 | 69 | 129 | 1.8× |
| 40–50° | 45.3 | 5.22 / 2.60 / 1.30 / 0.65 | 326 | 89 | 165 | 2.65× (21 % of band in view) |
| 50–60° | 36.9 | 4.26 / 2.12 / 1.06 / 0.53 | 321 | 109 | 206 | not in view |
| 60–70° | 27.4 | 3.17 / 1.57 / 0.79 / 0.39 | 308 | 148 | 294 | not in view |
| 70–80° | 17.3 | 2.01 / 0.99 / 0.50 / 0.25 | 279 | 239 | 541 | not in view |
| 80–90° | 9.1 | 1.05 / 0.52 / 0.26 / 0.13 | 221 | 455 | 1324 | not in view |

Notes on the table:

- The exact σ_r = |P − b|²·σ_θ/(B·cosβ) is about r²·σ_θ/B_eff.
- **Double penalty toward the baseline.** Off-axis toward the baseline, the
  epipolar direction is the KB4 *radial* direction, which is compressed. At
  β ≈ 80° the native density is 182 px/rad, against 285 on axis. Toward α
  (up/down) the epipolar direction is tangential and denser, about 385 px/rad
  at 80°. Areal density stays within 65k–95k px/sr.
- **The default pinhole wastes most of its periphery.** It oversamples the
  epipolar direction 1.4× on axis and 2.4–2.7× near 45° relative to the
  half-res input.

Maps are in `private/d10/geometry-2/*.png` and `.npz`: effective baseline, σ_r,
density, px/sr, intersection angle and oversampling.

## 2. Virtual views: single 90° vs uniform vs observability-aware

Families compared:

- **P424:** the default single 90° view.
- **Uniform:**
  - E0 is a spherical-epipolar lat-long view (uniform β and α steps of 1/k rad).
  - T0W is the same view as 3×3 overlapping tiles.
- **Observability-aware:**
  - E1 is the equal-σ warp. dβ/du ∝ cosβ, so predicted σ_r is independent of
    β at fixed range, and the disparity range in pixels is constant.
  - E−1 is the utility warp, coarser where B_eff is small.
- Each E view is one image with D + 5 margin columns both sides, counted in its
  cost. NARROW = |β| ≤ 47°, |α| ≤ 45°; W = ±72°.

Paired S_core, held-out office1-7, with office1-5 in brackets. Relative
differences are vs P424.

| View | Cost ×P424 | Wall ms | S_core coverage | med\|dZ\| mm | σδ mrad | Paired rel σδ | Paired rel med\|dZ\| |
|---|---|---|---|---|---|---|---|
| P424 (default 90°) | 1.00 | 45 | 0.879 (0.819) | 223 (209) | 1.93 (2.55) | — | — |
| E0_k200 uniform | 0.75 | 39 | 0.940 (0.896) | 223 (203) | 2.12 (2.64) | +6.2 % (0.0 %) | +3.1 % (−1.8 %) |
| E1_k200 equal-σ | 0.83 | 47 | 0.923 (0.884) | 216 (202) | 1.95 (2.58) | −0.1 % (−1.6 %) | 0.0 % (−2.3 %) |
| E−1_k200 utility | 0.68 | 36 | 0.956 (0.906) | 222 (206) | 2.24 (2.75) | +10.5 % (+2.8 %) | +0.3 % (−2.3 %) |
| E0W_k200 wide ±72° | 1.71 | 92 | 0.942 (0.897) | 223 (203) | 2.11 (2.64) | +5.9 % (−0.1 %) | +3.0 % (−1.8 %) |
| E1W_k200 wide | 2.41 | 152 | 0.927 (0.886) | 217 (203) | 1.96 (2.59) | −0.1 % (−1.5 %) | +0.2 % (−2.2 %) |
| T0W_k200 3×3 tiles | 2.47 | 117 | 0.927 (0.887) | 212 (203) | 2.08 (2.62) | +5.7 % (−0.2 %) | −1.1 % (−1.4 %) |
| P212 (product low) | 0.25 | 12 | 0.782 (0.775) | 255 (229) | 3.06 (3.32) | +52 % (+20 %) | −0.7 % (−4.0 %) |

### Coverage by direction (S_core, held-out)

| View | 0–10° | 30–40° | 40–50° |
|---|---|---|---|
| P424 | 0.94 | 0.88 | **0.48** (left band) |
| E0_k200 | 0.95 | 0.93 | 0.97 |
| E1_k200 | 0.95 | 0.89 | 0.96 |

In σδ by |β| band, E1 is finer than E0 at 30–50° (held-out 1.75 / 1.48 vs
2.01 / 1.63 mrad) and identical at the centre. This is the direction the
geometry predicts, but in aggregate it only matches P424, which samples the
periphery even more densely.

**Separating "same region counted twice" from real gain.** In the 3×3 tiles,
summed valid tile pixels exceed the deduplicated valid rays by **1.24–1.25×**.
This inflation is pure double counting. Deduplicated, T0W equals the single
E0W image in accuracy, at 1.45× its cost (tile margins).

Where the coverage gains over P424 come from:

- the margins (left band, |β| 40–50°);
- near range (0.3–0.5 m: 0.48 → 0.85 on office1-5). The pinhole's peripheral
  oversampling pushes the true disparity beyond 32 there.

Neither comes from observability adaptation.

**Wide directional coverage (accuracy unmeasured, no reference).** Valid
solid-angle fraction in the 50–72° bands:

| View | office1-7 | office1-5 |
|---|---|---|
| E0W | 0.89–0.93 | 0.83–0.86 |
| E1W | 0.79–0.88 | 0.67–0.77 |
| E−1W | 0.82–0.94 | 0.80–0.89 |

The geometry predicts 1.7–4.6× larger σ_r there than at the centre.

## 3. Adaptive compute: Pareto on held-out (frozen protocol)

Cost is in M px·D; cells are σδ in mrad / med|dZ| in mm / S_core coverage.
Held-out office1-7:

| k (px/rad) | E0 uniform | E1 equal-σ | E−1 utility |
|---|---|---|---|
| 100 | 0.52: 3.13 / 264 / 0.986 | 0.58: 2.93 / 219 / 0.975 | 0.48: 3.23 / 230 / 0.991 |
| 142.5 | 2.21: 2.39 / 236 / 0.968 | 2.44: 2.23 / 218 / 0.954 | 2.03: 2.59 / 221 / 0.980 |
| 200 | 4.06: 2.12 / 223 / 0.940 | 4.51: 1.95 / 216 / 0.923 | 3.70: 2.24 / 222 / 0.956 |
| 285 | 12.34: 1.93 / 219 / 0.886 | 13.72: 1.82 / 220 / 0.869 | 11.25: 2.07 / 218 / 0.907 |

On office1-5, σδ at the same k:

| Family | k = 100 | 142.5 | 200 | 285 |
|---|---|---|---|---|
| E0 | 3.38 | 2.84 | 2.64 | 2.52 |
| E1 | 3.23 | 2.73 | 2.58 | 2.42 |
| E−1 | 3.73 | 3.05 | 2.75 | 2.61 |

The default P424 point is 5.43: 1.93 / 223 / 0.879 (office1-5: 2.55 / 209 / 0.819).

**Frozen W1/W2 outcome.** The only held-out win is W1 for E1_k200 vs
E0_k285, replicated on office1-5:

| Run | Paired rel σδ (95 % CI) | Paired rel med\|dZ\| (95 % CI) |
|---|---|---|
| held-out | −2.6 % [−5.0, −0.3] | −5.7 % [−8.3, −3.0] |
| office1-5 | −3.2 % | −2.8 % |

E1_k200 achieves this at 1/2.74 of the cost. Because the rule needs ≥ 2
distinct k, **the RESEARCH_CANDIDATE condition is not met**. E1_k142.5 vs
E0_k285 won only on office1-5 (held-out σδ +9 %). No E−1 configuration won
anywhere.

### EXPLORATORY cost-matched check (post hoc; cannot change the verdict)

Each adaptive view is compared with a uniform E0 view of the same D and a k
chosen to match its cost (±0.3 %). Paired S_core, with 500-resample frame
bootstrap 95 % CIs. Columns are held-out office1-7, then office1-5 in brackets.

| Pair | Coverage X / U | Rel σδ | Rel med\|dZ\| |
|---|---|---|---|
| E1_k100 vs E0_k106 | 0.975 / 0.984 | −6.1 % [−10.8, −1.3] (−1.5 % [−5.2, +2.6]) | −13.8 % [−21.4, −6.1] (−3.5 %) |
| E1_k142.5 vs E0_k150.5 | 0.954 / 0.965 | −4.3 % [−8.1, −0.5] (−2.3 % [−4.6, +0.1]) | −7.9 % (−3.0 %) |
| E1_k200 vs E0_k212 | 0.923 / 0.932 | −5.2 % [−7.5, −3.5] (−0.5 % [−1.9, +0.8]) | −1.9 % (+0.8 %) |
| E1_k285 vs E0_k302 (D48) | 0.869 / 0.874 | −3.9 % [−5.1, −2.5] (−2.7 % [−3.8, −1.7]) | +0.8 % (−0.1 %) |
| E−1 vs E0 (4 pairs) | ±1.2 pp | +3.0 to +5.8 % (+2.8 to +9.4 %), worse | −9.5 to +0.3 % (+0.4 to +1.9 %) |

Reading the check:

- The equal-σ warp lowers angular spread in the direction predicted by
  geometry on both runs. Its coverage is 0.3–1.1 pp lower, and wall time is
  10–20 % higher at equal cost proxy (remap/range trigonometry).
- The effect is **small and not consistent**: 4–6 % held-out, 0.5–2.7 % on the
  calibration run, which is below a "meaningful" 5 %.
- The utility rule is consistently worse at 35–50°.
- **Confound.** With a uniform α step, the equal-σ warp is exactly
  *conformal*. Its benefit cannot be separated from isotropic sampling, which is
  a known property of Mercator-type projections and not an observability effect.

### Other adaptive knobs

| Knob | Status | Detail |
|---|---|---|
| Disparity range | **No room** | SGBM needs D in multiples of 16. Inside the evaluable cone, B·cosβ/(r_min·step) never crosses a 16 boundary (cos 47° = 0.68). The equal-σ warp already makes the needed range uniform in pixels. Savings exist only beyond \|β\| ≈ 60° (D 32 → 16 at k = 200), where accuracy cannot be checked. |
| Matching effort | NOT_TESTED | |
| Processing frequency | NOT_TESTED | 64 sparse samples, no dense temporal evaluation. |
| Map insertion and cloud density | Tested | See section 5. |

## 4. Boundary quality (no smoothing)

The reference edge mask follows R1. Cells are invalid rate / near-bleeding
(est < 0.9·ref) at distance-to-edge 0–1 px, then 1–3 px. Held-out:

| View | 0–1 px | 1–3 px | > 6 px near-bleed | Thickness bin |
|---|---|---|---|---|
| P424 | 0.12 / 0.131 | 0.11 / 0.084 | 0.044 | > 6 px |
| E0_k200 | 0.03 / 0.135 | 0.03 / 0.088 | 0.056 | 3–6 px |
| E1_k200 | 0.04 / 0.132 | 0.04 / 0.086 | 0.051 | 3–6 px |
| E−1_k200 | 0.03 / 0.141 | 0.03 / 0.093 | 0.061 | 3–6 px |
| Fusion (mean / IV / best) | 0.02 / 0.137–0.139 | 0.02 / 0.093–0.095 | 0.055–0.058 | 3–6 px |

On office1-5, P424 edge near-bleeding is 0.156 and E1_k200 is 0.160. Median
|dZ| at edges is 197–206 mm for all views.

**No adaptive or fusion boundary benefit.** The new views only lower invalid
rates (margins).

The "thickness" rule depends on the far-from-edge rate. P424's > 6 px rate
includes many invalid pixels, so its thickness bin is not comparable. The
far-bleeding metric (est > 1.1·ref, 0.37–0.60) is dominated by the known
global far bias, so it does not discriminate between views. This is a protocol
limitation, recorded as is.

Confidence-filtered insertion lowers edge bleeding only with the matcher score.
At P424 25 % retention, edge near-bleeding is 0.081 held-out and 0.115 on
office1-5, against 0.13 and 0.16 at full retention. The geometric score raises
it, to 0.17–0.22.

## 5. Fusion of overlapping views

Fusion views are P424, E0_k200, PH+30 and PH−30. PH±30 are pinholes pitched
±30° about the baseline. Rays with ≥ 2 views:

| Run | Rays with ≥ 2 views | Share of S_core |
|---|---|---|
| held-out | 2.48 M | 91 % |
| office1-5 | 2.28 M | 86 % |

On these rays:

| Method | Held-out σδ | Held-out med\|dZ\| | office1-5 σδ | office1-5 med\|dZ\| |
|---|---|---|---|---|
| Simple mean (inverse range) | **1.83** | 229 | **2.45** | 204 |
| Best confidence (min combined σ) | 2.02 | 227 | 2.61 | 210 |
| Uncertainty-weighted (geometry σ × g) | 1.84 | 229 | 2.46 | 205 |
| P424 alone (cov 0.96 / 0.94) | 1.90 | 221 | 2.51 | 207 |
| E0_k200 alone | 2.04 | 225 | 2.55 | 203 |

Findings:

- **Uncertainty weighting is no better than the simple average.** Best-confidence
  selection is the worst method.
- Fusion lowers σδ by 2–4 % against the best single view, but costs 3.75× P424.
  Paired vs P424 on S_core: −6.6 % σδ / +2.6 % med|dZ| held-out, and
  −5.8 % / −2.2 % on office1-5. Held-out fails the 2 % median-error condition.
- Fused clouds gain voxel recall (0.79 vs 0.76) but lose precision (0.41 vs 0.45).
- PH−30's median error is much larger than PH+30's (305 vs 173 mm), but the two
  see different scene content (different S_core subsets), so this is not a
  directional bias claim.

The g table was fitted on office1-5 and applied unchanged to office1-7. It
rises monotonically with LR residual: 0.63–1.17 at |d + dr| < 0.25 px, and
2.4–3.4 at 1–1.5 px.

## Insertion confidence and point cloud / voxel quality

**Sparsification.** P424, held-out, retain 25 %: med|dZ| mm / σδ.

| Score | med\|dZ\| | σδ |
|---|---|---|
| geometric σ_r | 71 | 1.74 |
| direction only (s_epi / cosβ) | 161 | 1.84 |
| matcher g | 175 | **1.45** |
| combined | 73 | 1.65 |
| random | 224 | 1.92 |

- The geometric score is dominated by r², so it keeps near points. It lowers
  metric error but not angular error; at 25 %, σδ is worse than random on
  office1-5 (3.10 vs 2.54).
- **The direction-only observability factor carries almost no ranking
  information inside the reference cone.** For E0_k200 it increases median
  error, because it keeps central, far directions.

**Voxels** (0.08 m, Z ≤ 4 m, reference-supported pixels, 1-voxel tolerance). Cells are
precision / recall, held-out then office1-5.

| Configuration | Held-out | office1-5 |
|---|---|---|
| P424 | 0.451 / 0.755 | 0.468 / 0.823 |
| E1_k200 | 0.460 / 0.773 | 0.460 / 0.841 |
| P424 random 50 % | 0.472 / 0.736 | — |
| P424 combined-σ 50 % | **0.724 / 0.392** (false occupied 565 vs 4,088 per frame) | 0.742 / 0.506 |
| P424 direction-only 50 % | 0.419 / 0.345 (worse than random) | — |

This is a point-cloud voxel proxy, not an OctoMap integration.

## 6. GPU relevance (EXPLORATORY, CONTENDED)

`cuda_stereo.py` was not in main when this work started (`private-revision-39`). It reached
main later (`private-revision-38`), and the worktree was fast-forwarded to `private-revision-36`. None
of the files the CPU experiments depend on changed, and eval-4 was run before
the fast-forward.

The backend kernels were then used **read-only** by
`experiments/directional_cuda.py`:

- CPU remap with each view's own tables, including margins;
- GPU census 9×7 + 8-path SGM + winners + 3×3 median, at the backend's frozen
  defaults (cubin `stereo.sm86.cubin`, sha256 `15913b7c…777f`);
- CPU validity (backend LR convention, 1 px) and view-geometry range.

Views were run one after another. This is **not a single batched launch**. The
run took 6 min 12 s, with 124 MiB of device buffers for 5 views (well under
1.5 GiB).

The GPU was **CONTENDED**. Foreign utilisation was 38–41 % with 2.3 GiB in use
before the run, and 83–90 % with 5.2 GiB after it. Median SGM event times per
view were 2.5–3.5 ms on office1-5 and 9–12 ms on office1-7 for the same views.
The 3× difference is contention, so **no speed claim** is made.

GPU SGM is a different matcher from SGBM. On P424 its σδ is 20–27 % higher than
CPU SGBM, with 8 pp lower coverage. Paired S_core results (office1-7, then
office1-5 in brackets):

| Pair (GPU SGM) | Rel σδ (95 % CI) | Rel med\|dZ\| |
|---|---|---|
| E1_k200 vs E0_k200 | −2.3 % [−3.3, −1.4] (−0.6 % [−1.2, +0.5]) | +0.9 % (0.0 %) |
| E1_k200 vs E0_k212 (cost-matched) | −2.0 % [−2.8, −0.7] (−1.6 % [−2.5, −0.8]) | −0.6 % (−0.1 %) |
| E−1_k200 vs E0_k200 | +0.6 % (+1.2 %) | +2.1 % (−0.3 %) |
| E1_k200 vs P424 (both GPU) | −3.7 % (−2.9 %) | −4.2 % (−2.0 %) |

**The ordering is matcher-robust** (equal-σ ≥ uniform ≥ utility), but the
cost-matched equal-σ gain with GPU SGM is only ≈ 2 %.

Batching design (not implemented):

- The remap tables are fixed per calibration.
- E-type views share D = 32 at k ≤ 200, so they can be stacked into one
  [views × H × (W + 2·pad) × D] cost volume, with one census and one set of
  path launches.
- For E1_k200 that is 447×314×32 int16 ≈ 9 MB per view.
- This would need view-indexed kernel variants in `stereo.cu`, a Platform-GPU
  change outside this worker's scope.

GPU speed does not change any accuracy criterion.

## Verdict and justification

**ENGINEERING_BENEFIT_ONLY.**

1. **RESEARCH_CANDIDATE is not met.** It needed replicated held-out W1/W2 wins
   at ≥ 2 cost levels; only one (k = 200) occurred. Cost-matched (exploratory),
   the equal-σ warp gains 4–6 % σδ held-out but only 0.5–2.7 % on the
   calibration run. Its gain is confounded with conformal sampling, and its
   coverage is slightly lower. The utility rule is worse.
   - The low-observability directions where adaptation should matter most
     (|β| > 50°) lie outside the D435 reference.
   - Inside the evaluable cone B_eff varies by only ×0.69–1, so the direction
     signal is weak next to range (Z²), texture and the common calibration
     offset.
   - Disparity-range adaptation has no room at SGBM's granularity of 16, and
     direction-only confidence is uninformative.
   - With the GPU census/SGM matcher the ordering is the same, but the
     cost-matched gain is only ≈ 2 %.
2. **The engineering benefit is real but not novel.** E1_k200 qualifies under
   the "extra coverage at no S_core loss" and "lower cost" clauses:
   - single spherical-epipolar view with margins, 0.83× the default cost;
   - S_core coverage +4.4 pp held-out (+6.5 pp on office1-5);
   - paired accuracy within −2.3 to 0 %.

   It also removes the left-band and near-range losses. The uniform E0_k200 is
   cheaper still (0.75×), but held-out σδ is +6 %. A wide ±72° view adds valid
   directional coverage whose accuracy is unmeasured. Spherical/epipolar
   rectification and conformal warps are prior art.
3. Product integration is a Lead decision. Nothing in `StereoDepth` was changed.

## Limits

- One T265 unit, one office environment, 2×32 frames.
- D435 is a reference with its own bias. OptiTrack is used only to
  motion-correct it at evaluation time. The T265 firmware pose was not used.
- The reference covers ~26 % of the common FOV, so the low-observability
  periphery has only geometric predictions and coverage, with no accuracy.
- The R1 constant offset (≈ −2.1 to −3.0 mrad median δ) dominates med|dZ| for
  every view. σδ is the more sensitive metric.
- Wall times come from a shared WSL CPU with a single OpenCV thread; the cost
  proxy is the primary efficiency measure. There is no Nano result. The only GPU
  result is the contended, exploratory matcher-robustness check, with no speed claim.
- R1's office1-7 baseline was public before registration. The exploratory
  cost-matched run was designed after seeing the frozen outcomes.
- Thresholds were not tuned after outcomes. The boundary far-bleeding and
  thickness metrics turned out non-discriminative, and they are reported as
  frozen.
