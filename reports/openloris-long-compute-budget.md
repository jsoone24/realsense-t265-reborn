# Long natural recordings: complete processing budgets

The bounded R2/R3 comparison completed on WSL CPU with the current90° forward
fisheye view. No repeatable geometric-selection benefit was established. This
offline experiment is separate from the frozen physical wheel cohort, whose
classification remains **SCENE-DEPENDENT**.

## Frozen input and protocol

Reuse public Office1-5 and Office1-7 raw images and newly generated physical
raw-only T265 firmware poses from the completed long wheel cohort. No camera,
SDK device initialization, calibration write/reset, new data download, pose
perturbation or training occurs. The public neutral Recorder/RecordingSource
and depth/verification/OctoMap APIs are shared with the application.

Five-Hz observations (every sixth30Hz pair) yield221/169 pairs spanning
43.998/33.599s. Confidence>=2, maximum pose age15ms, actual maxima6.710/2.504ms;
no pose-association rejection. Each first8 clean pairs prices work. The remaining
213/161 pairs span42.398/31.999s. Two repeats and two fixed budget multipliers
(1.25/2.0), five policies per run:40 comparisons. Policy order rotates between
repeats/ceilings; it is not a fresh firmware-pose repeat.

Inherited settings remain unchanged: base212×200, extra depth424×400,
32disparities, residual2px, fixed period4/phase2, rule motion0.08m or confidence<=1,
OctoMap0.12m/512points/20,000nodes. No scene-specific tuning or parameter sweep.
The zero-extra base complements none/fixed/rule/always. None spends eligible
extra compute on high-resolution depth; always checks after its first frame.
Every policy retains the same coarse verification reference.

OptiTrack is offline only. One first-clean-pose SE3 alignment is fixed without
scale/refitting; position-error label remains>0.1m. Labels are not orientation,
depth or occupied-map truth, and do not identify a causal firmware fault.
Office1-5 labels138bad/72good/3unavailable; Office1-7 labels71bad/90good.

## GT gaps and failed first attempt

The first Office1-5 attempt stopped before pricing/policy comparison because
an all-label-valid precondition failed. Its result/code/logs are retained.
Three GT brackets exceed the unchanged25ms bound (137.5/283.3/33.334ms).
Office1-7 has no invalid bracket. Both original first alignment poses are valid.

The subsequent protocol keeps every algorithm observation and marks those
three offline labels unavailable. They are neither good nor bad, never input
filters or fabricated interpolation. No association threshold changed. The
mask declaration was saved before any policy outcome was measured.

## Inclusive online costs

Admission prices use first8 clean p95×1.5 only. Complete-base estimates
17.731/18.658ms include native image resize/copies, base depth, policy/admission,
mapping and reference update. Actual optional work and the remaining tail are
charged once in the inclusive frame timer. A conservative complete-base price
also reserves the tail when admitting extra work.

Common per-sequence online ceilings are4,720.969/7,553.550ms and
3,754.913/6,007.862ms. These are equal allowances across policies, not equal
consumed milliseconds. Mandatory work cannot be treated as free: processing
stops a suffix if the next estimated complete observation cannot fit.

Hash/load/decode, calibration/backend construction, GT/pricing and CSV/report
export remain outside the online timer. Whole executions and RSS include them
separately. Native calls are nonpreemptive. Office1-7 fixed/repeat0/high-ceiling
exceeds its ceiling by16.568ms: measured, retained, invalid for matched-budget
claims. The other39 arms show no measured overrun; this is not a real-time
deadline guarantee. No retries or price changes were used to obtain a green arm.

Two completed executions took97.785/77.613s, peakRSS407,248/332,508KiB,
within each120s/1GiB bound. Neutral conversion outputs totaled366,763,639B,
within the declared1GiB disk budget. Source/derived media stay private.

## Observed outcomes

The table uses the lower ceiling. Each repeated value is repeat0/repeat1.
Bad/good counts are integrated observations, not occupied-map correctness.
Every one of the1,770 executed checks returns PASS; REJECT/UNAVAILABLE0.
No geometric check detects the absolute position-error labels here.

| Run/policy | Processed pairs | Bad integrated | Good integrated | Checks |
|---|---:|---:|---:|---:|
|Office1-5 base|213/213|119/119|67/67|0/0|
|Office1-5 none|105/103|56/54|36/36|0/0|
|Office1-5 fixed|126/125|67/67|41/41|31/31|
|Office1-5 rule|107/106|57/56|36/36|0/0|
|Office1-5 always|213/213|119/119|67/67|212/212|
|Office1-7 base|161/161|64/64|86/86|0/0|
|Office1-7 none|85/81|0/0|79/76|0/0|
|Office1-7 fixed|103/93|12/3|83/83|25/23|
|Office1-7 rule|84/84|0/0|78/78|0/0|
|Office1-7 always|161/161|65/65|85/85|160/160|

Zero bad integration in some low-budget Office1-7 runs means the later71 bad
observations were never processed; it is not error detection. At the higher
ceiling, rule performs0/2 checks and processes101/127 frames as costs vary.
Report prefix length and bad/good budget drops before interpreting counts.
The first always frame uses extra depth because no prior reference exists;
later differences in capacity-reset placement are not geometric detections.
Base/always capacity resets24 and11 observations per run.

Across repeated checks, median residuals for good/bad labels are0.286/0.225px
(Office1-5) and0.078/0.324px (Office1-7); maximum checked medians remain<1.049px.
The fixed2px rule never rejects them. These repetitions are correlated samples,
not an independent population or a threshold-selection set. Lowering the
threshold after seeing this distribution is not part of this experiment.

## Research decision and limits

H1: no support for detecting these long natural first-pose-aligned position
errors; earlier synthetic-jump evidence remains separate. Local consistency
can coexist with accumulated global error. Depth/calibration/pose alignment and
initial-pose noise are candidate explanations; this experiment does not isolate
their causal contributions.

H2: no repeatable improvement attributable to checks under common inclusive
online processing ceilings. Absolute depth/map accuracy remains unestablished;
the separate D435 comparison is sensor agreement, not map truth. Budget drops
and map resets cannot supply a quality claim.

H3: the inherited motion/confidence rule provides no demonstrated selection
advantage here; always adds work without rejecting labelled position errors.
H4/RL has no entry evidence and remains unstarted.

Two Office runs are one environment. No broad scene generalization, new Nano
long-policy performance, power, hardware fusion or sensor-to-output latency
claim. R2/R3 now include an executed negative long natural result rather than
only the historical short-window extra-work budget. The unchanged wheel
SCENE-DEPENDENT conclusion is recorded in its own report.

Evidence: [numerical aggregates](openloris-long-compute-budget.json),
experiments/openloris_long_budget_config.json,
private/openloris-geometric/long-total-budget/{pre-label-mask-source,
office1-5-comparison,gt-bracket-audit.json,gt-label-mask-protocol.json,
office1-5/7-neutral,office1-5/7-comparison-label-mask}/.
WSL84 tests/skip0 pass, including failed-arm admission and duplicate-clock
preservation. This tool extension does not change native/firmware/depth code.

Attribution: Xuesong Shi et al., [OpenLORIS-Scene](https://lifelong-robotic-vision.github.io/dataset/scene.html),
Office1-5/7 at mirror revisioncbc03108723d08322b23d0338680bffa9404cce9,
CC-BY-ND4.0. Only code/numerical aggregates are committed.
