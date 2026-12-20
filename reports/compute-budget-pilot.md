# Optional depth versus geometric verification: measured pilot

2026-10-02, WSL Ubuntu24.04 x86_64, CPU OpenCV4.10/NumPy1.26.4/native geometry/
OctoMap1.9.7. The108 bounded runs took39.11s, maximumRSS67,376KiB. Data and
configuration hashes, action counts, spent-time ranges and overruns are in
[the JSON](compute-budget-pilot.json). **Execution PASS; general benefit unproven.**

All policies consume the same neutral recordings and96×64 base depth. Optional
actions are192×128 depth refinement or a geometric check using the same coarse
observations. No-check spends optional compute on depth; fixed/rule use their
requested checks and otherwise refine depth; always requests every available
check. A separate base-only control spends no optional compute. The rule sees
only public pose/confidence history. Independent injected labels are used only
to score acceptance. Fixed phase2 came from the earlier validation-only tuning.

Eight validation frames priced each action at p95×1.5: check2.530ms, depth8.808ms.
Both ceilings132.126/396.377ms per60-frame sequence were derived from those
validation prices before held-out evaluation. Three held-out texture seeds,
three repetitions and rotating execution order reduce simple order bias.
Running native calls cannot be preempted: every measured action spends budget,
and another task is denied when its estimate exceeds remaining time. These are
equal **optional admission ceilings**, not equal spent milliseconds or complete
pipeline latency. Decision cost is included for optional policies; map cost and
base depth are reported in total processing separately.

| Jump sequences,9 runs per row | Bad accepted /54 | Good accepted /486 | Mean checks / refinements | Optional ms | Total processing ms | Max overrun ms |
|---|---|---|---|---|---|---|
| Base only |54|486|0 /0|0|129.70|0|
|132ms, no-check |54|486|0 /26.89|125.26|260.63|0|
|132ms, fixed |44|480|10.44 /22.67|130.15|275.41|0|
|132ms, rule |12|486|4.67 /25.00|132.06|280.14|12.28|
|132ms, always |0|486|59 /1|92.73|235.43|0|
|396ms, no-check |54|486|0 /60|270.64|412.62|0|
|396ms, fixed |36|477|15 /45|259.90|417.44|0|
|396ms, rule |0|486|6 /54|285.97|440.81|0|
|396ms, always |0|486|59 /1|88.96|231.57|0|

The small-budget rule overran once when a native action cost more than its
validation estimate. It also exhausted budget before some later jump checks.
This does not pass a hard-deadline test. Always-check was cheaper in this scene
because it performs almost no depth refinements; the policies produce different
depth quality. At the large ceiling, mean valid-pixel plane MAE was0.209mm for
no-check refinement,0.238mm for rule and0.503mm for always, versus0.506mm base.
Mean valid fraction fell from0.71875 base to0.71354 with full refinement. These
tiny planar differences average valid pixels at different resolutions and do
not prove real-scene quality, complete reconstruction or map accuracy.

**Failure challenge:** every policy accepted all162/162 bad drift observations
across three repetitions, at both ceilings. A0.02m per-step injected bias remained
locally consistent even when accumulated error exceeded0.1m. Geometric PASS is
not proof of absolute localization. The earlier gradual-drift failure persists.

H1 has limited support for obvious injected jumps. H2 now has a measured
depth/check allocation comparison, but full equal-total-budget real benefit is
insufficient. H3 has no demonstrated general advantage: always is cheaper here,
the low-budget rule misses jumps, and all miss drift. H4/RL remains unjustified.
Independent real geometry/pose references and diverse scenes remain BLOCKED;
this experiment does not turn that missing evidence into a negative result.

Reproduce using the exact records from `experiments/compare_policies.py`:

```bash
timeout --signal=TERM --kill-after=3 180 .venv/bin/python -B \
  experiments/compare_compute_budget.py --record-root private/policy-pilot \
  --output private/<new-budget-pilot>
```

The script refuses output replacement and has a170s internal deadline. Source,
record/configuration hashes and actual backend are recorded. Raw CSVs are in
`private/budget-pilot-2/`. The earlier run is retained; its zero-budget baseline
accounted a tiny common decision overhead as optional cost. The corrected run
puts baseline overhead in base processing and adds the drift challenge. No
threshold or budget was tuned on held-out outcomes. Unit regressions cover
admission denial, actual-cost overruns, failed-work charging and invalid costs.

The current source was also transferred as a23,939-byte code-only archive under
the shared Nano lock. Actual Nano passed all21 processing/budget unit tests with
no skips, three C++ synthetic SDK cycles and Python12-sample-per-stream replay,
including native-source release. This45-second-limit regression returned exit0;
it did not capture camera images or measure this optional-budget pilot on Nano.
Raw evidence: `private/nano-final/20261002T095142Z/`.
