# Initial protocol and claim boundaries

Fixed before the first pilot: experiments/pilot_config.json. Validation texture
seed11, held-out seeds21/22/23; all are the same planar scene family, not diverse
real-world sequences. Sixty192×128 stereo pairs per sequence,160px focal length,
0.1m baseline,2m plane,0.003m/frame horizontal translation. Synthetic pose errors
of0.18m at six specified frames are independent of current stereo generation.
No synthetic scene emulates proprietary T265 firmware.

Every policy consumes the same recorded pixels, calibration and poses. None,
fixed(period4), rule(confidence<=1 or relative translation>0.08m), always use
the same SGBM/OctoMap settings. Fixed/rule have a15-inspection cap; always is an
uncapped quality/cost point. Feature extraction, forward/backward LK, reprojection,
policy, mapping and processing times are included; offline HTML is excluded and
measured separately. No test-set parameter search is performed.

The initial pilot used fixed phase0. A follow-up searched all four periodic
phases on validation seed11 only, minimizing bad acceptance, then good rejection,
then phase index. It selected phase2 before re-running held-out textures.
The scene family and other thresholds were unchanged. Invocation caps
are NOT equal measured milliseconds; we report actual check and total times.
This pilot tests basic selectivity and failure cases, not H2's full equal-wall-time
depth-versus-verification allocation. No absolute real-pose or map-accuracy metric
is available. `bad_integrated` counts intentionally corrupted input poses accepted
by mapping; it is not a direct measurement of occupied-voxel accuracy. Good-input
coverage and unnecessary rejection are reported separately.

Challenge seed31 accumulates0.02m pose error each frame. Such small per-step
residuals may pass while global error grows. An image-consistency pass never
becomes a proof of correct absolute localization. A signalled pose epoch change
must reset mapping; an unsignalled jump is only a candidate consistency failure.

The subsequent [optional-compute pilot](../../reports/compute-budget-pilot.md)
uses experiments/budget_config.json, the same fixed sequence split and
validation-only cost pricing. It compares additional high-resolution depth and
checks under common optional admission ceilings, accounting actual action cost
and overruns. This is a bounded synthetic cost pilot; it does not satisfy the
independent real-data gate or equal complete-pipeline latency. Its drift challenge
also fails every policy. No learning was started.

The [public real-image recorded pilot](../../reports/openloris-geometric-pilot.md)
now uses39 actual Office stereo pairs and newly generated physical firmware
poses with independent OptiTrack labels. Earlier validation settings remain
fixed; all four policies process identical inputs. Host pose jumps/drift are
explicitly synthetic. Map-capacity exclusions are counted separately from
geometric rejections. It adds real texture/pose-reference evidence, not natural
failure modes, depth/map accuracy or equal total-resource benefit.

Next generalization gate: repeated real T265 recordings with independently measured
geometry/poses, multiple scene types, controlled texture/occlusion/time offsets,
sequence-level split, repeated matched wall-time budgets including additional
depth actions. Internal confidence is not ground truth or covariance. Long
training, data publication and RL remain out of this pilot.

The [real-image optional-budget pilot](../../reports/openloris-compute-budget.md)
prices depth/check actions on8 clean Office pairs and compares the remaining31
at two common optional ceilings, four inspection policies and two repeats.
Base has zero optional work; none spends available work on higher-resolution
depth. All checks keep212×200 reference observations and fixed validation
settings. Actual action failures/spending/denials, geometric REJECT, UNAVAILABLE
and map-capacity exclusions are separate. These are within-sequence cost and
behavior pilots, not scene-disjoint generalization or matched whole-wall-time.

The measured reference-expiry defect was repaired and audited with identical
input and frozen prices over15 runs. Replacing the expired reference leaves that
frame excluded. Rule good-input retention improves for injected jumps, but clean
always inspection still retains2/31 and gradual drift remains a failure. Different
actual action counts prevent a speedup claim. H1 is limited to injected abrupt
faults; H2/H3 are insufficient/negative at this coarse configuration. Do not tune
this held-out window or enter RL from these results. Independent depth/map truth
and natural fault cases remain the next evidence gate.
