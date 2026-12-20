# ADR011: expire geometric references without admitting unchecked observations

Date:2026-10-03 KST. Implemented and measured; no device state change.

## Observed defect

The low-resolution OpenLORIS optional-compute pilot retained only the last
unchecked/PASS reference. After consecutive REJECT or insufficient-track results,
its age exceeded GeometricVerifier's one-second limit. Every subsequent check
returned UNAVAILABLE/invalid-time-gap while keeping the same expired reference.
This made a temporary observation failure an absorbing state.

The primary51-run measurement and three fresh-process clean diagnostics retained
two mapped observations and27 UNAVAILABLE checks under always inspection.
The diagnostics had an identical decision-pattern SHA256. This establishes the
reference-age failure sequence; it does not establish the causes of earlier
firmware capture failures or of the low-resolution residual rejections.

## Change and contract

The public `verification.update_verification_reference()` is shared by pipeline
and optional-compute experiments. A current pose within15ms may become the
reference after an unchecked/PASS observation. A failed observation normally
retains the reference. The exception is an actual UNAVAILABLE/invalid-time-gap
with a forward gap greater than one second, the same clock and pose epoch, and
a fresh current pose: it reseeds the reference for the next comparison.

Reseeding does **not** insert that observation into the map or change its failed
decision. Mapping happens first with the original acceptance gate. CSV exposes
`reference_reseeded`; summaries count `reference_reseeds`. New-clock/epoch,
reverse-time, stale-pose and other failure reasons do not take this exception.
The inspection policy may still admit later unchecked observations; reseeding does not force a check. Existing epoch/map reset behavior is unchanged. No pose is estimated, corrected,
aligned or declared absolutely accurate by this helper.

## Actual verification

WSL66 unit tests/skip0 pass, including a greater-than-one-second gap that is
excluded/reseeded before the next actual successful comparison, and guards for
clock, epoch, stale/reverse time and insufficient tracks. Actual Nano30 CPU
tests/skip0, C++ synthetic five-stream replay3cycles and Python12 samples per
stream/aligned pose/native object release also pass, execution exit0.

The same39-pair recording and frozen validation prices were used in a bounded
15-run post-change audit. In the jump scenario, rule inspection retained19/27
pose-label-good observations versus10/27 before, with zero bad integrations.
Its UNAVAILABLE count fell19→7; one fresh reference was seeded and remained
excluded. Capacity exclusion1 is separate from the check outcome. Every
reseeded CSV row remains nonintegrated.

Always inspection on clean input still integrates only2/31 observations;
UNAVAILABLE falls27→21 while residual REJECT rises2→8. Availability recovery
alone does not repair coarse-depth/feature quality. The drift scenario remains
unhelpful. Different actual optional action counts and execution costs prevent
a software-speedup or fair total-resource benefit claim.

## Limits and next evidence

A fresh seed may itself have an incorrect pose. Relative image consistency
cannot detect every global offset or accumulating drift. A recent seed is not a
trusted localization anchor. Repeated low-detail checks can still be unavailable
or reject useful observations. Do not count UNAVAILABLE as error detection.

Keep the defect regression and report before/after evidence; do not retune on
this held-out window. New quality claims require independent geometry/map truth,
natural failures and sequence-level validation. RL remains unjustified.

Evidence: [recorded compute report](../reports/openloris-compute-budget.md),
private/openloris-geometric/{compute-budget-1,compute-budget-2-label-fixed,
reference-recovery-audit-1,clean-reference-probe-{1,2,3}.json},
private/nano-final/20261003T025448Z/.
