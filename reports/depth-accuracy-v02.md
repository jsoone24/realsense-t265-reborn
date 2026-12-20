# R1: stereo depth error strata against the D435 reference (v0.2)

Date: 2026-10-04. Worker: Research-Depth (separate worktree, WSL x86 CPU only).
Status: **MEASURED SENSOR AGREEMENT**. Absolute depth accuracy is still
**NOT_ESTABLISHED**. The v0.1 numbers and judgements are not changed. This
experiment re-runs the v0.1 pipeline as its baseline and reproduces the v0.1
aggregates exactly (for example office1-7 424×400: 222.47 mm median abs,
767.57 mm RMSE, +181.25 mm median signed, 2,411,008 common pixels).

## Inputs, protocol, commands

- Inputs (read-only, shared): the existing 64 native D435 reference frames,
  `private/depth-reference/office1-{5,7}-reference-2-header-alias`
  (result.json SHA-256 `73c48f76…2b00` and `bb46566e…61a2`). Their source
  calibration hashes are `de7c65e7…bcbc` and `97463bfc…45c5`. Nothing was
  downloaded and no camera, USB, Nano or SSH was used.
- The matcher is unchanged: OpenCV 4.10 SGBM, 32 disparities, block 5, LR check,
  8 m maximum Z and a 90° vertical forward view. Profiles are 212×200 (f=100 px)
  and 424×400 (f=200 px), with B=63.98 mm. The minimum measurable Z at 32
  disparities is 0.20 m and 0.40 m. A 1 px disparity is Z=6.4 m and 12.8 m.
- The protocol was pre-registered before any stratified result:
  `private/depth-accuracy-v02/protocol.json` (sha256 `f604624f…b6`). It fixes
  the bins, the texture and edge definitions, and a split: diagnosis = office1-5,
  held-out = office1-7. An addendum, `protocol-addendum-1.json` (`7a229b8c…ce6`),
  was written after the baseline strata of both runs had been seen, but before
  any counterfactual was computed.
- Command (bounded with `ulimit -v 4 GiB`, `timeout 900`,
  `OPENBLAS_NUM_THREADS=1`):
  `private/depth-accuracy-v02/run-strata.sh strata-3`, which runs
  `python -B experiments/depth_accuracy_strata.py --reference office1-5=… --reference office1-7=… --protocol private/depth-accuracy-v02/protocol.json --output private/depth-accuracy-v02/strata-3`.
  It took 32.5 s with a peak RSS of 445,548 KiB and exit 0. The private result
  sha256 is `f6bc087f…c788`, and the script sha256 is `01996c58…aad2`. The
  public projection is [depth-accuracy-v02.json](depth-accuracy-v02.json): the
  same numbers with per-sample rows removed.
- Definitions:
  - **Error** = stereo Z − motion-corrected D435 Z.
  - **Coverage** = the stereo-valid fraction of D435-supported pixels.
  - **Δd** = fB/Z_stereo − fB/Z_D435, in profile pixels.
  - **Robust σ** = 1.4826·MAD.
  - **Textured** = mean Sobel gradient over a 5×5 window on the rectified left
    image, ≥ 8 grey/px.
  - **Edge** = a 5×5 reference window with a hole or a depth range > 10 % of Z.

## Main tables

Overall results. Cells are median signed / median abs / robust σ in mm; then
coverage, within 10 %, median Δd and robust σ_d in px.

| Run | Profile | Subset | Ref px | Coverage | Signed | Abs | σ | ≤10 % | Δd | σ_d |
|---|---|---|---|---|---|---|---|---|---|---|
| office1-5 | 212×200 | all | 710,558 | 0.745 | 161 | 237 | 261 | 0.407 | −0.30 | 0.41 |
| office1-5 | 212×200 | edge | 255,184 | 0.786 | 129 | 242 | 292 | 0.397 | −0.26 | 0.47 |
| office1-5 | 212×200 | textured non-edge | 97,589 | 0.781 | 179 | 206 | 221 | 0.495 | −0.29 | 0.27 |
| office1-7 | 212×200 | all | 706,522 | 0.766 | 200 | 260 | 256 | 0.367 | −0.38 | 0.38 |
| office1-7 | 212×200 | edge | 234,790 | 0.758 | 144 | 238 | 280 | 0.401 | −0.28 | 0.42 |
| office1-7 | 212×200 | textured non-edge | 93,066 | 0.826 | 181 | 198 | 186 | 0.429 | −0.40 | 0.27 |
| office1-5 | 424×400 | all | 2,795,002 | 0.795 | 142 | 210 | 224 | 0.439 | −0.58 | 0.65 |
| office1-5 | 424×400 | edge | 461,827 | 0.811 | 91 | 204 | 262 | 0.451 | −0.42 | 0.85 |
| office1-5 | 424×400 | textured non-edge | 334,106 | 0.944 | 184 | 205 | 213 | 0.477 | −0.60 | 0.36 |
| office1-7 | 424×400 | all | 2,785,783 | 0.865 | 181 | 222 | 208 | 0.407 | −0.70 | 0.49 |
| office1-7 | 424×400 | edge | 432,899 | 0.838 | 113 | 199 | 234 | 0.464 | −0.51 | 0.67 |
| office1-7 | 424×400 | textured non-edge | 354,606 | 0.961 | 172 | 180 | 171 | 0.487 | −0.68 | 0.30 |

### Distance bins

Distance, **textured non-edge** pixels. Each cell is signed mm / abs mm /
coverage / Δd px.

| Ref Z (m) | o1-5 212 | o1-7 212 | o1-5 424 | o1-7 424 |
|---|---|---|---|---|
| 0.3–0.5 | 15 / 15 / 0.12 / −0.46 | 14 / 14 / 0.60 / −0.47 | 13 / 16 / 0.85 / −0.79 | 14 / 14 / 0.99 / −0.83 |
| 0.5–0.75 | 18 / 20 / 0.56 / −0.28 | 36 / 36 / 0.52 / −0.57 | 19 / 20 / 0.95 / −0.57 | 29 / 29 / 0.93 / −0.80 |
| 0.75–1 | 67 / 67 / 0.60 / −0.51 | 73 / 73 / 0.52 / −0.50 | 48 / 50 / 0.91 / −0.79 | 52 / 53 / 0.91 / −0.82 |
| 1–1.5 | 89 / 96 / 0.74 / −0.33 | 118 / 118 / 0.77 / −0.46 | 80 / 87 / 0.95 / −0.62 | 87 / 89 / 0.95 / −0.72 |
| 1.5–2 | 217 / 222 / 0.77 / −0.37 | 244 / 246 / 0.97 / −0.41 | 172 / 177 / 0.94 / −0.64 | 186 / 188 / 0.98 / −0.68 |
| 2–3 | 287 / 300 / 0.84 / −0.25 | 368 / 377 / 0.97 / −0.34 | 286 / 299 / 0.96 / −0.54 | 320 / 324 / 0.99 / −0.63 |
| 3–4 | 221 / 318 / 0.85 / −0.13 | 264 / 404 / 0.88 / −0.14 | 661 / 692 / 0.94 / −0.60 | 687 / 714 / 0.95 / −0.62 |
| 4–6 | 1310 / 1477 / 0.96 / −0.36 | 1307 / 1330 / 0.95 / −0.38 | 1055 / 1280 / 0.95 / −0.60 | 438 / 595 / 0.94 / −0.30 |

Bin sizes: 0.3–0.5 m has 498–1,094 pixels and 4–6 m has 558–7,330. All other
bins have ≥ 3,976 pixels. Full counts are in the JSON.

Distance, **all** reference pixels. Each cell is signed mm / abs mm / coverage /
Δd px.

| Ref Z (m) | o1-5 212 | o1-7 212 | o1-5 424 | o1-7 424 |
|---|---|---|---|---|
| 0.3–0.5 | 616 / 616 / 0.26 / −10.21 | 27 / 27 / 0.46 / −1.14 | 30 / 31 / 0.48 / −1.89 | 20 / 20 / 0.56 / −1.12 |
| 0.5–0.75 | 33 / 36 / 0.43 / −0.49 | 56 / 59 / 0.41 / −0.73 | 24 / 27 / 0.67 / −0.73 | 39 / 40 / 0.81 / −1.01 |
| 0.75–1 | 92 / 94 / 0.59 / −0.67 | 82 / 83 / 0.52 / −0.58 | 56 / 60 / 0.74 / −0.88 | 56 / 56 / 0.85 / −0.85 |
| 1–1.5 | 127 / 139 / 0.67 / −0.45 | 134 / 142 / 0.64 / −0.51 | 94 / 108 / 0.76 / −0.69 | 108 / 117 / 0.82 / −0.83 |
| 1.5–2 | 202 / 233 / 0.77 / −0.35 | 268 / 279 / 0.87 / −0.47 | 165 / 189 / 0.84 / −0.62 | 217 / 226 / 0.88 / −0.79 |
| 2–3 | 265 / 356 / 0.85 / −0.24 | 333 / 375 / 0.84 / −0.31 | 263 / 336 / 0.82 / −0.52 | 300 / 324 / 0.89 / −0.61 |
| 3–4 | 106 / 374 / 0.84 / −0.06 | 50 / 357 / 0.84 / −0.03 | 457 / 676 / 0.82 / −0.44 | 482 / 665 / 0.89 / −0.45 |
| 4–6 | −728 / 1452 / 0.84 / +0.28 | −1036 / 1124 / 0.99 / +0.50 | −902 / 1407 / 0.82 / +0.70 | −986 / 1098 / 0.95 / +0.94 |
| 6–8 | −3758 / 3758 / 0.93 / +1.08 | – / – / 0.00 / – | −3402 / 3402 / 0.84 / +1.88 | – / – / 0.00 / – |

### Field-of-view position

Radial angle from the rectified optical axis, all pixels. Each cell is signed mm
/ abs mm / coverage / Δd px.

| Angle | o1-5 212 | o1-7 212 | o1-5 424 | o1-7 424 |
|---|---|---|---|---|
| 0–10° | 187 / 230 / 1.00 / −0.25 | 225 / 278 / 1.00 / −0.29 | 227 / 272 / 0.93 / −0.54 | 253 / 310 / 0.97 / −0.66 |
| 10–20° | 184 / 258 / 0.98 / −0.27 | 176 / 283 / 0.98 / −0.26 | 198 / 267 / 0.88 / −0.56 | 207 / 294 / 0.94 / −0.57 |
| 20–30° | 176 / 266 / 0.97 / −0.31 | 201 / 258 / 0.98 / −0.36 | 170 / 260 / 0.86 / −0.61 | 207 / 251 / 0.92 / −0.67 |
| 30–40° | 140 / 210 / 0.85 / −0.32 | 204 / 242 / 0.88 / −0.47 | 124 / 182 / 0.83 / −0.60 | 170 / 196 / 0.91 / −0.78 |
| 40–50° | 79 / 160 / 0.13 / −0.27 | 262 / 300 / 0.12 / −0.57 | 73 / 126 / 0.59 / −0.56 | 118 / 150 / 0.65 / −0.78 |

The image has no pixels beyond 55.5°. Restricted to textured non-edge pixels at
1–3 m, Δd stays between −0.24 and −0.33 px at 212×200 (office1-5) and between
−0.55 and −0.69 px at 424×400 (both runs) across all angle bins. The 3×3 grid
tables are in the JSON.

### Texture

Texture, non-edge pixels at 1–3 m. Each cell is signed mm / abs mm / coverage /
Δd px.

| Gradient (grey/px) | o1-5 212 | o1-7 212 | o1-5 424 | o1-7 424 |
|---|---|---|---|---|
| 0–4 | 210 / 258 / 0.74 / −0.37 | 308 / 318 / 0.77 / −0.51 | 168 / 219 / 0.76 / −0.65 | 232 / 247 / 0.84 / −0.82 |
| 4–8 | 185 / 207 / 0.73 / −0.32 | 240 / 250 / 0.83 / −0.40 | 165 / 178 / 0.93 / −0.60 | 176 / 180 / 0.94 / −0.69 |
| 8–16 | 199 / 209 / 0.75 / −0.32 | 224 / 230 / 0.90 / −0.42 | 168 / 180 / 0.94 / −0.60 | 179 / 183 / 0.97 / −0.68 |
| 16–32 | 187 / 204 / 0.87 / −0.30 | 198 / 201 / 0.90 / −0.39 | 162 / 177 / 0.96 / −0.56 | 171 / 174 / 0.98 / −0.67 |
| 32–64 | 134 / 144 / 0.90 / −0.32 | 160 / 160 / 0.89 / −0.39 | 140 / 150 / 0.94 / −0.65 | 152 / 156 / 0.98 / −0.61 |

At 424×400, robust σ_d is 0.74 px (office1-5) and 0.54 px (office1-7) at
gradient < 4. It is 0.28–0.39 px at gradient ≥ 4.

## Systematic vs random decomposition

1. **The rectification geometry checks out without the reference.** Forward and
   backward LK tracks between the rectified left and right images give a median
   vertical residual of −0.06 to +0.004 px. The median |dy| is 0.11–0.16 px.
   There are 3,213–7,653 tracks per run and profile. A quick native-resolution
   (f=400) check on office1-5 gave a median dy of −0.01 px for the published
   rotation, and +3.45 px if the stereo rotation is transposed. The published
   extrinsic direction is therefore correct, and no wrong-sign rotation is
   present. Other parts were inspected: the depth conversion offset (cx_l−cx_r
   = 0), the resize pixel-centre K, the metric baseline (63.98 mm, matching
   |t|) and the OptiTrack frame (gt_map→base_link, consistent with the
   evaluator). No code defect was found.
2. **The dominant systematic error is a near-constant negative disparity
   offset.** It appears in every sample. Per-sample p10–p90 at 424×400 is −0.75
   to −0.52 px (office1-5) and −0.86 to −0.61 px (office1-7). On textured
   non-edge pixels it is −0.60 px (office1-5) and −0.68 px (office1-7) at
   424×400, and −0.29 px and −0.40 px at 212×200. In angle units this is about
   −2.9 to −3.4 mrad (≈0.17–0.19°) at both resolutions. The offset scales with
   focal length, so it is geometric (calibration) rather than a fixed matcher
   pixel effect.
   - **Fit comparison.** At 0.5–4 m, a pure Z² term (ΔZ = k·Z²) gives a robust
     residual of 0.081 m (office1-7) and 0.129 m (office1-5) at 424×400. A pure
     scale term gives 0.121 m and 0.162 m, and a constant offset gives 0.202 m
     and 0.244 m.
   - **Affine fit.** In the disparity domain, Δd = a + b·d_ref gives
     a = −0.53 px and b = −0.009 to −0.018 at 424×400. The scale (focal or
     baseline mismatch) component is small, about 1–2 %.
   - **No image-position dependence.** Tilt terms are ≤ 0.07 rad·m⁻¹ and
     inconsistent between runs, and there is no radial trend. So there is no
     evidence of a rigid D435↔T265 misregistration or a KB4 distortion-model
     error toward the FOV edge.
3. **A held-out test shows the offset is reproducible. This is a counterfactual,
   not a fix, and was not adopted.** A single constant offset was frozen from
   office1-5 and applied unchanged to held-out office1-7. Each cell is median
   abs / median signed / within 10 %; coverage is unchanged.

   | office1-7 profile | Baseline, all | Δ fitted to D435 on o1-5, all | Baseline, textured non-edge | Δ fitted to D435, textured non-edge | Δ from D435-free motion stereo on o1-5, textured non-edge |
   |---|---|---|---|---|---|
   | 212×200 | 260 / +200 / 0.367 | 152 / +37 / 0.577 (Δ=−0.287 px) | 198 / +181 / 0.429 | 89 / +38 / 0.736 | 144 / +116 / 0.584 (Δ=−0.105 px) |
   | 424×400 | 222 / +181 / 0.407 | 87 / +19 / 0.714 (Δ=−0.599 px) | 180 / +172 / 0.487 | 48 / +14 / 0.908 | 88 / +74 / 0.799 (Δ=−0.330 px) |

   The constant offset explains most of the D435 disagreement on another
   sequence. It is a correction fitted to the reference (or dependent on
   OptiTrack), and it cannot be distributed as a calibration default.
4. **Attribution between T265 and D435 is partly resolved.** A check that does
   not use D435 or SGBM triangulated left-camera features across about 0.2 m
   of OptiTrack-measured motion. Its gates were fixed in code before results:
   parallax ≥ 2°, reprojection ≤ 1 px, forward-backward LK ≤ 0.3 px. It gives:
   - stereo − motion = −0.33 / −0.43 px at 424×400 (1,144 / 1,076 points,
     23 / 19 samples), and −0.11 / −0.24 px at 212×200;
   - D435 − motion = +0.14 / +0.13 px at 424×400, and +0.15 / +0.10 px at
     212×200.

   So roughly half to two-thirds of the offset is on the T265 stereo side
   (a T265 calibration offset of about 1.6–2.1 mrad). The rest appears as D435
   reading nearer than motion stereo, by about 0.13 px in 424×400 units, which
   is about +2 % Z at 2 m. Uncertainty is large. Per-point robust σ is
   0.55–0.79 px. The stereo−motion difference also depends on distance (−0.45
   to −0.53 px at 1–2 m and −0.09 to −0.21 px at 2–4 m at 424×400), so motion
   stereo has its own scale or selection error. Possible T265 causes are a
   per-unit stereo extrinsic yaw, or a native cx error of about 0.5 px. These
   cannot be separated without a target. **No code-level cause → no fix
   implemented.**
5. **The matcher alone has periodic pixel locking.** Real rectified textures
   were shifted ±d/2 with known subpixel disparities, with no calibration
   involved. Median error ranges from −0.28 to +0.34 px, pulled toward the
   nearest integer: 0 at d=2, 7 and 14; +0.34 px at 5.6; −0.28 px at 20.4. It is
   identical in all runs and profiles and averages about 0 across fractional
   phases (RMS ≈ 0.20 px). It therefore adds spread, not the constant offset.
6. **Random error is far above quantization.** On textured non-edge pixels at
   1–4 m, measured σ_d is 0.20–0.41 px. Disparity quantization of 1/16 px alone
   predicts 0.018 px, and the D435 nominal noise mapped to T265 disparity is
   0.024 / 0.048 px. These D435 values are nominal (50 mm baseline, 0.08 px
   subpixel) and were not measured. In metres the measured spread matches
   σ_Z = Z²·σ_d/(fB) with σ_d ≈ 0.25–0.33 px: at 424×400, 2–3 m, the model
   predicts 117 mm and 155–210 mm is measured; at 212×200, 2–3 m, it predicts
   234 mm and 309–334 mm is measured. Pixel locking (finding 5) accounts for
   about 0.2 px of this.
7. **Several failure conditions are structural.**
   - The left image band x < 32 px has no SGBM disparity range, so coverage
     drops at 40–50° (0.12–0.13 at 212×200, 0.59–0.65 at 424×400) and in the
     left grid column.
   - At 424×400, Z < 0.40 m is outside the 32-disparity search, giving all-pixel
     coverage of 0.48–0.56 at 0.3–0.5 m.
   - Low texture (< 4 grey/px) lowers coverage to 0.72–0.84 and roughly doubles
     σ_d.
   - Depth edges pull estimates nearer (lower signed error, larger σ),
     consistent with foreground fattening.
   - Beyond 4 m (true d ≲ 3.2 px at 424×400, ≲ 1.6 px at 212×200), all-pixel
     errors flip negative (−0.7 to −3.8 m). Stereo returns foreground or
     mismatched surfaces: a far-range failure, not a bias.
   - In office1-5 at 212×200, 0.3–0.5 m, all-pixel error is +616 mm (Δd −10 px,
     coverage 0.26). This near-object failure is scene-specific; its cause was
     not isolated, and it is absent in office1-7 and on textured pixels.

## Proposed docs text ("Supported depth range and limits"; Lead to integrate)

> Depth from `StereoDepth` was compared with an independent D435 depth
> reference: 64 frames from two OpenLORIS office sequences, recorded with one
> T265 unit, using the default 90° forward view, 32 disparities, block 5 and LR
> check. These are agreement figures, not absolute accuracy. On textured
> (mean gradient ≥ 8 grey/px), non-depth-edge surfaces, the 424×400 profile
> agreed with a median |difference| of 14–53 mm at 0.4–1.0 m (coverage ≥ 0.85)
> and 87–89 mm at 1.0–1.5 m. That grows to 177–188 mm at 1.5–2 m,
> 299–324 mm at 2–3 m and about 0.7 m at 3–4 m. The 212×200 profile is
> similar or worse: 67–118 mm at 0.75–1.5 m and 222–377 mm at 1.5–3 m, with
> lower coverage.
>
> Most of the difference is a consistent bias of stereo reading farther than
> the D435. It grows roughly with Z², which matches a ≈3 mrad disparity offset
> between the two sensors. About half of it is attributable to the T265
> calibration by a D435-free check. The bias is not corrected by default.
> Random spread matches σ_Z ≈ Z²·(0.25–0.33 px)/(f·B).
>
> Recommended use: obstacle and occupancy work within about 2 m (424×400), or
> about 1.5 m (212×200). Beyond 3 m, treat depth as unreliable; beyond 4 m, as
> unsupported.
>
> Known failure conditions:
> - textureless surfaces (lower coverage, about 2× spread);
> - depth discontinuities (foreground fattening);
> - Z < 0.40 m at 424×400 (outside the 32-disparity search);
> - the left image edge (x < 32 px has no disparity range);
> - far surfaces (> 4 m), which can return large near-biased errors.
>
> These limits come from one office environment and one T265 unit. Other
> devices may have a different per-unit calibration offset.

## Limits

- One indoor environment and one T265 unit (the dataset's) were used, with 64
  frames. The bins at 0.3–0.5 m and 4–6 m are small.
- D435 is a reference with its own bias. Its noise is taken from nominal
  values, not measured.
- Motion stereo depends on OptiTrack, the base→left extrinsic and corner
  selection. It shows a distance-dependent residual, so the T265/D435 split is
  approximate.
- The counterfactual offsets are fitted to the reference (or OptiTrack-based)
  and were not adopted.
- WSL CPU only. This says nothing about Nano, CUDA or live T265 devices.
- The texture and edge thresholds were fixed in advance and are descriptive. No
  matcher parameter or threshold was changed.
- The baseline strata of office1-7 were viewed before the addendum, but the
  counterfactual outputs were not.
- Backlog only, not implemented: an optional per-device disparity-offset
  calibration (the `offset` hook already exists in `depth_from_disparity`),
  estimated with an independent target or a motion-stereo self-check.
