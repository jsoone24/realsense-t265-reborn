# Selective verification: initial result, not a localization benchmark

The pilot used one synthetic textured-plane scene family and independent injected pose errors. It evaluates whether bad input observations reach mapping. It does not evaluate real T265 absolute pose accuracy or occupied-voxel correctness. [Protocol](../docs/research/evaluation_protocol.md), [primary related work](../docs/research/related_work.md), [configuration](../experiments/pilot_config.json), [summary JSON](research-pilot.json).

Validation used texture seed11; held-out textures21/22/23 each had60 frames and six isolated18cm pose corruptions. Four periodic phases were evaluated on validation only, choosing phase2 by bad acceptance, then good rejection, then phase index. Other settings stayed fixed; test data was not used for tuning. Fixed/rule each had at most15 checks/sequence. Always-check was an uncapped cost/quality reference.

| Policy,180 held-out frames | Bad accepted /18 | Good accepted /162 | Checks | Total check ms |
|---|---|---|---|---|
| None |18|162|0|0|
| Fixed period4, tuned phase2 |12|159|45|150.61|
| Motion/confidence rule |0|162|18|59.01|
| Always |0|162|177|581.07|

The checker tracks up to160 image features with forward/backward LK and compares reprojection through previous depth and supplied poses. The rule chooses checks using only public pose/confidence history; it does not receive injected-error labels. Labels are used only for evaluation. The rule matches this obvious jump pattern, so held-out textures provide limited generalization evidence.

**Failure:** all four policies accepted54/54 challenge observations whose gradually accumulated error exceeded0.1m. Per-step bias of0.02m stayed under the local residual threshold. A locally consistent sequence can be globally wrong; a successful check must not be presented as proof of correct location. Rejected observations do not repair earlier map errors.

H1 is supported only for isolated injected jumps. H2 is insufficient: invocation caps and measured cost are not equal wall-time budgets, and this experiment did not allocate compute to additional depth actions. H3 has limited support for this known error pattern and fails the gradual-drift challenge. H4/RL is not justified; no learning or paid compute ran.

R0–R3's initial implementation/comparison/report exist. Real-sensor conclusions and the full resource-allocation hypothesis remain blocked on suitable independently grounded sequences. Real-sensor matched-resource claims require diversified scene/time-offset/occlusion cases and that independent data gate; do not begin RL because one simple rule succeeded.

A subsequent bounded synthetic [compute-allocation pilot](compute-budget-pilot.md)
now measures additional depth versus checks with common optional admission
ceilings, actual costs and overruns. It adds cost evidence while leaving the
real-data gate unchanged. Always-check was cheaper for this scene, the small
budget rule missed jumps and overran once, and every policy again missed drift.
These results do not justify RL or a general adaptive-policy advantage.

Reproduction (new output directories required): run `experiments/compare_policies.py`, then `experiments/tune_fixed_baseline.py` in the project venv. The latter reads the exact neutral records produced by the former. Each is bounded by fixed sequence counts; use `timeout 120` on the current desktop. Raw records/results are in private/policy-pilot*/. The raw-results and configuration SHA-256 are in the public JSON. Timings are short CPU measurements, not power or hard real-time guarantees.
