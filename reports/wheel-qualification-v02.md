# Wheel fusion qualification (v0.2 R2) — analysis of frozen firmware arms

Analysis date: 2026-10-04 (UTC). Scope: **analysis only** of the already captured
physical Nano/T265 four-arm outputs (raw-1, wheel-1, raw-2, wheel-2) for Office1-5
(first 45 s) and Office1-7 (first 35 s), with OpenLORIS OptiTrack mocap as the only
ground truth. No firmware trial, no rerun of any pilot, no change to the frozen
gate or its results. [JSON](wheel-qualification-v02.json).

The frozen v0.1 baselines are unchanged: Office1-7 PASS_REPEAT_PILOT, Office1-5
NOT_ESTABLISHED, Office1-6 INVALID (duplicate wheel-2 pose timestamp; failed
replacement), overall SCENE-DEPENDENT. Office1-6 contributes only descriptive
wheel-timing and encoder audits here; it has no fused-minus-raw outcome.

## Pre-registered plan (written before any segment-level outcome was computed)

The plan was saved as `experiments/wheel_qualification_v02_protocol.json`
(SHA256 `6df3d7da621e0e98e60f52958bba7495347f4ae27306d67e4872c8217b002b84`,
hash recorded 2026-10-04T02:36:03Z in private evidence before the first analysis
run). Known beforehand: only the frozen whole-run results and per-arm confidence
category counts.

- Grid identical to the frozen evaluator (50 Hz, confidence>=2, 0.75 s warmup,
  25 ms GT gap, frozen `T_base_pose`). Per start time: 1 s translational RPE per arm.
- Segments: non-overlapping 2 s windows; value = RMS of 1 s RPE starting inside.
- Outcome `D = mean(wheel-1, wheel-2) - mean(raw-1, raw-2)` (negative = wheel helps).
  Repeat noise per segment: `raw-2 - raw-1`, `wheel-2 - wheel-1`.
- **Exploratory** segment gate (new, not frozen): both paired differences have the
  same sign and `|D| > 3 x max(|repeat noise|, 0.5 mm)`.
- 16 conditions (motion from mocap, encoder-vs-mocap residual/scale, wheel send
  jitter, image Laplacian variance/GFTT corners/intensity/saturation, exposure,
  raw-arm confidence-3 fraction, raw-arm 1 s scale error).
- Spearman correlation per run and pooled (within-run ranks); within-run
  circular-shift permutation p (2000, seed 20261004); Bonferroni 0.05/16:
  SUPPORTED needs pooled p<0.0031 and same sign in both runs, SUGGESTIVE p<0.05
  and same sign, otherwise NO_EVIDENCE. Stratified means with bootstrap 95% CI.
- Hypotheses H1 scale error, H2 straight vs turning, H3 jitter not associated,
  H4 encoder residual reduces benefit, H5 low confidence/texture increases benefit.

Sanity check: the recomputed whole-run 1 s translation RPE equals the frozen values
(Office1-5 14.050/12.074/14.049/14.118 mm; Office1-7 19.950/13.204/19.964/12.993 mm
for raw-1/wheel-1/raw-2/wheel-2).

## Results (MEASURED; two runs in one Office environment)

Repeat variability against the effect:

| Run | Segments | Mean D (mm), 95% CI | RMS repeat noise (mm) | abs(mean D) / noise | Exploratory gate help / harm / none |
|---|---:|---|---:|---:|---|
| Office1-5 | 22 | -0.73 [-2.70, +1.17] | 4.69 | 0.16 | 2 / 1 / 19 |
| Office1-7 | 16 | -4.13 [-8.38, +0.18] | 0.38 | 10.9 | 8 / 4 / 4 |

Raw-only arms are almost deterministic between repeats (segment differences
≤0.09 mm). In Office1-5 the two wheel arms differ by up to 9.4 mm per segment, so
the run-to-run variation of fused output is larger than the effect there. In
Office1-7 both wheel arms agree within 1.3 mm and the effect is concentrated:
segments 16.8–26.8 s improve by 9.4–18.3 mm each, while 28.8–30.8 s worsen by
11.6 and 5.1 mm, and 6.8/10.8 s worsen by 4.5/3.4 mm.

Pre-registered condition tests (negative rho: larger condition, more benefit):

| Condition | rho 1-5 | rho 1-7 | Pooled | p | Label |
|---|---:|---:|---:|---:|---|
| Encoder-vs-mocap forward residual RMS | +0.46 | +0.39 | +0.43 | 0.0005 | **SUPPORTED** (larger residual, less benefit / harm) |
| Encoder scale ratio (encoder/mocap) | -0.45 | -0.55 | -0.49 | 0.016 | SUGGESTIVE (closer to 1, more benefit) |
| Raw 1 s scale error (H1) | -0.13 | -0.75 | -0.39 | 0.078 | NO_EVIDENCE under the rule |
| Mocap speed | -0.07 | -0.63 | -0.31 | 0.13 | NO_EVIDENCE |
| Mocap p90 acceleration | +0.37 | +0.23 | +0.31 | 0.056 | NO_EVIDENCE |
| Mocap lateral speed | +0.39 | +0.18 | +0.30 | 0.09 | NO_EVIDENCE |
| Yaw rate / stop fraction | +0.11/+0.02 | -0.17/+0.54 | -0.01/+0.24 | 0.97/0.21 | NO_EVIDENCE |
| Wheel send jitter / USB completion max | -0.43/-0.01 | +0.13/-0.46 | -0.19/-0.20 | 0.25/0.31 | NO_EVIDENCE |
| Image Laplacian var / GFTT corners | -0.08/-0.11 | -0.33/-0.63 | -0.19/-0.33 | 0.46/0.12 | NO_EVIDENCE |
| Image intensity / saturation | -0.13/-0.14 | -0.12/+0.47 | -0.13/+0.12 | 0.39/0.61 | NO_EVIDENCE |
| Raw confidence-3 fraction | +0.11 | -0.21 | -0.03 | 0.93 | NO_EVIDENCE |
| Exposure | constant | constant | — | — | Confounded with run (30 ms in 1-5, 10 ms in 1-7) |

Stratified mean D (mm, bootstrap 95% CI): straight -2.90 [-5.63, -0.35] (n=29)
vs turning +0.19 [-3.44, +3.97] (n=9, only 2 in Office1-7); speed top tertile
(≥0.228 m/s) -5.30 [-9.21, -1.79] (n=13, Office1-5 alone -1.02 [-2.98, +0.82]);
moving -2.93 [-6.11, +0.16]; stops>20% -0.85 [-3.35, +1.02]. Confidence-3
strata are degenerate (pooled median fraction 1.0; Office1-5 is almost always 3). The strata were not
tested against each other; turning is underpowered.

Mechanism observation: whole-run raw 1 s displacement scale is +8.0% in Office1-7
(wheel arms +3.7%) and -1.1% in Office1-5 (wheel arms -0.3%/-1.6%). The encoder
reads 7–15% low versus mocap (scale ratio 0.932 Office1-5, 0.858 Office1-7, 0.850
Office1-6). **POST-HOC EXPLORATORY** (defined after seeing segments, not
pre-registered): the gap `|raw scale error| - |encoder scale ratio - 1|` gives
rho -0.46/-0.71, pooled -0.56, circular p 0.013. Segments with a positive gap
have mean D -7.9 mm [-13.4, -2.1] (n=10); the rest +0.1 mm [-2.1, +2.2] (n=21).
This is a hypothesis for the next experiment, not a result.

Wheel input timing (descriptive): encoder period 50.0 ms (p99 51.0 ms); host
send lateness p95 0.55/0.42 ms, max 3.46/1.63 ms; USB completion lateness p95
5.8/5.4 ms, max 9.5/7.7 ms (Office1-5/1-7; Office1-6 within the same range).
Exploratory cross-correlation of encoder forward velocity with mocap gives a best
lag of -105 ms (Office1-5) and -145 ms (Office1-7): the encoder value is delayed
relative to mocap by about one to three encoder periods. Since the firmware stamps
wheel packets on receipt, that delay reaches the firmware uncompensated. Its effect
on fusion is not separated from scale error.

Declared wheel variance 4.445e-5 (m/s)^2 is about 46–94 times smaller than the
encoder-minus-mocap forward residual variance (0.0020 / 0.0042 (m/s)^2). The residual
also contains mocap differentiation, clock and calibration error, so it is not wheel
covariance. Variance sensitivity can only use the Office1-1 6 s pilot (variance
4.4e-3 and 4.4e-5, both NOT_ESTABLISHED). **Sensitivity to declared variance and
wheel calibration is INSUFFICIENT_DATA**; no new trial was run.

## Qualification statement

- **Expected to help (measured in one run, mechanism suggestive):** when the raw
  T265 VIO has a metric scale error over 1 s windows that exceeds the encoder's
  own scale error, during steady forward motion (Office1-7 16.8–26.8 s: raw scale
  +9.7–14%, 0.20–0.34 m/s, encoder residual ≤0.047 m/s in five of six segments,
  0.162 m/s in one). There the gain is 9–18 mm per 2 s segment, about 35–440 times
  the per-segment repeat noise. The scale-gap rule is post-hoc.
- **Less benefit or harm (pre-registered SUPPORTED):** when the encoder disagrees
  with mocap more strongly (higher forward residual, scale ratio 0.59–0.77, likely
  slip or turning/scale error) while raw VIO is already metric-accurate
  (Office1-7 28.8–30.8 s and low-speed 6.8/10.8 s).
- **No evidence (either way):** turning vs straight (underpowered), yaw rate,
  stops, acceleration, image texture/blur/intensity proxies, tracker confidence,
  exposure (confounded with run), host/USB send jitter within the observed
  ≤10 ms range. In Office1-5 (raw scale -1%), the average effect is below wheel
  arm run-to-run variation.
- **Invalid when:** firmware pose timestamps are duplicated or non-increasing
  (Office1-6), raw echo counts/hashes mismatch, encoder samples are missing, or
  restoration/reset checks fail. These are the frozen validity rules.
- **Not a general accuracy claim:** two runs, one environment, two repeats.
  General improvement remains NOT_ESTABLISHED.

## Data needed to confirm

1. More scenes/runs with a pre-declared spread of raw VIO scale error and encoder
   slip, scored with independent GT. OpenLORIS non-Office scenes have encoder data
   and offline LiDAR GT, which carries its own uncertainty.
2. At least 5 repeats per arm, because fused arms vary between repeats (Office1-5).
3. Pre-declared A/B arms for encoder scale calibration fitted on a separate run,
   encoder latency compensation (about 100–150 ms), and a variance sweep of 3–4
   values. Each one needs new firmware trials and separate approval.
4. Turning-heavy segments, to test H2 with adequate power.

## Limits

Segments are autocorrelated. Circular-shift p values reduce this but are still
approximate, and 38 segments come from two runs only. Image proxies are only
whole-image statistics: they cannot separate visual causes. Mocap-derived
velocity and encoder lag share clock assumptions. No claim about turning,
lighting or texture causality, firmware internals or latency mechanism is made.

## Reproduce

```sh
bash private/v02-research/run.sh 900 tools/wheel_qualification_v02.py --output private/v02-research/<new>
bash private/v02-research/run.sh 300 tools/wheel_qualification_v02.py \
  --output private/v02-research/<new>-posthoc.json --posthoc-from private/v02-research/<new>/result.json
```

`run.sh` sets `PYTHONPATH=<worktree>/src:<project>/build/native`,
`OPENBLAS_NUM_THREADS=1`, `ulimit -v 4194304` and a timeout, then uses the project
`.venv` Python. The run took 101 s on one CPU thread, read only the shared cache and
wrote only to worktree `private/`. There were no downloads and no device access.
