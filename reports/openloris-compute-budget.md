# Public real-image optional compute budgets and reference recovery

Executed2026-10-03 KST on WSL Ubuntu24.04 CPU. The experiments completed;
quality/general adaptive-policy benefit did not pass. This is independent
recorded processing after the [physical wheel A/B](openloris-wheel-pilot.md).

## Input, protocol and costs

The identical39-pair neutral recording from the public Office6s window contains
actual images and newly computed raw-only T265 firmware poses. The first8 clean
pairs price work;31 are held out from pricing. Independent Office OptiTrack labels
are used offline only, after one fixed first-clean-pose SE3 alignment without
scale/refitting. Good/bad position threshold is0.1m. Faults are synthetic host
translations: four0.18m jumps and0.02m-per-test-frame drift. Algorithms never read
these labels or GT. This short within-sequence split is not scene generalization.

Base depth/check reference is212×200/32disparities; optional depth is424×400/32.
OctoMap uses0.12m voxels/512points/20,000nodes. Four inspection policies reuse
validation settings: fixed4/phase2, rule motion0.08m or confidence<=1, always,
none. A separate base uses zero optional work. None spends the optional budget
on extra depth. All policies use the same coarse references.

The primary51 runs took62.119s, RSS108,036KiB. First8 clean p95×1.5 estimates:
depth86.470ms/check5.967ms. Optional ceilings670.140/2010.421ms cover two fractions
and two repeats. The first51-run attempt53.534s/RSS108,676KiB is preserved, including
the misleading setup-duration field, later renamed to include GT/pricing.

Actual native actions, including failures, and selector cost spend the optional
budget. Base depth/resize/map/export/reference update are excluded from that
charge. Per-frame processing timing ends after mapping, before reference update;
the measured entire experiment runtime also includes setup and exports. Common
optional ceilings do not mean equal complete resource use or sensor latency.
No observed overrun in these runs is not a hard-deadline guarantee.

## Failed reference state and bounded repair

Retaining only the last unchecked/PASS reference let repeated failed checks
expire it beyond one second. Subsequent comparisons stayed UNAVAILABLE/
invalid-time-gap forever. Three fresh-process clean diagnostics reproduce an
identical decision-pattern hash. The saved source/measurements remain private.

The shared public helper now reseeds only a fresh same-clock/epoch reference
after an actual forward expired-gap check. That failed observation stays excluded.
No pose correction is performed. Epoch, reverse-time and stale-pose guards remain.
[ADR011](../docs/adr-011-verification-reference-recovery.md) records the design.

A15-run post-change audit used the same recording, frozen prices and lower ceiling,
taking10.825s/RSS109,108KiB. The table compares repeat0 at670.140ms. Map counts
are pose-position labels, not occupied-map truth. REJECT and UNAVAILABLE are
shown separately; every reseeded observation is excluded.

| Scenario/policy | Before bad/good integrated | After bad/good integrated | Before REJECT/UNAVAILABLE | After REJECT/UNAVAILABLE | After reference reseeds |
|---|---|---|---|---|---|
|clean/base|0/31|0/31|0/0|0/0|0|
|clean/fixed|0/23|0/22|7/1|7/1|0|
|clean/rule|0/31|0/31|0/0|0/0|0|
|clean/always|0/2|0/2|2/27|8/21|3|
|synthetic_jumps/none|4/27|3/27|0/0|0/0|0|
|synthetic_jumps/fixed|3/20|3/19|7/1|7/1|0|
|synthetic_jumps/rule|0/10|0/19|2/19|4/7|1|
|synthetic_jumps/always|0/2|0/2|2/27|8/21|3|
|synthetic_drift/rule|25/6|24/6|0/0|0/0|0|
|synthetic_drift/always|0/1|0/1|2/28|9/21|3|


Clean labels total0bad/31good, jump4bad/27good, drift25bad/6good. After-change
fixed clean/jump and none jump/drift, rule jump/drift each have one capacity
exclusion; these are not detections. The jump rule retains19good versus10 before,
with bad integration0 and unavailable19→7. This is bounded availability recovery.
Always still retains only2/31 clean observations; unavailable27→21 and reject2→8.
A good position label does not prove perfect depth, orientation, timing or features.

Optional high-depth actions and their measured costs changed across executions.
Do not claim a software speedup or fair global-resource win. Without independent
depth/map truth, a higher valid-depth fraction means coverage only. Low-resolution
quality remains a problem. Rule inspection never triggers on gradual drift;
its24/25 bad integrations after are reduced only by one capacity reset.

## Verification and decision

WSL66 tests/skip0 and actual Nano30 CPU tests/skip0 pass; Nano also passes C++
synthetic five-stream replay3cycles and Python12samples/stream/aligned pose/native
release, exit0. No camera/calibration/reset/OS/root/BSP changes in this recheck.
The temporary SSH master was closed and the cooperating chat notified.

H1: limited abrupt synthetic-fault evidence. H2: complete-budget/accuracy benefit
not established. H3: coarse check selection still loses useful input and drift
fails. H4/RL: no justification, not started. Initial R0–R3 experiments now include
real texture and optional-budget negative results; natural failures, independent
depth/map truth and scene-level generalization remain untested.

Evidence: [numerical aggregates](openloris-compute-budget.json),
private/openloris-geometric/{compute-budget-1,compute-budget-2-label-fixed,
reference-recovery-audit-1,clean-reference-probe-{1,2,3}.json},
private/nano-final/20261003T025448Z/. Source snapshots and before/after hashes are
retained; the old result must not be attributed to current repaired sources.

Attribution: Xuesong Shi et al., [OpenLORIS-Scene](https://lifelong-robotic-vision.github.io/dataset/scene.html),
Office1-1 at HF revisioncbc03108723d08322b23d0338680bffa9404cce9, CC-BY-ND4.0.
Only code/numerical aggregates are included. Source/derived images, maps, poses,
calibration and identifiers remain ignored/private.


The later [long natural comparison](openloris-long-compute-budget.md) uses
the repaired90° view, two longer runs and common inclusive online processing
ceilings. It records a negative geometric-selection result, an overrun and
GT gaps. The short measurements above remain historical extra-work budgets.
