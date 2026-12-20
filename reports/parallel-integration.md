# Parallel worker integration and Lead validation

Opt-in CMake Python installation fixes an installed-consumer gap. Lead reviewed
Platform commitprivate-revision-58 and used
cherry-pick --no-commit before the final Lead commit. Research's six new files
were copied unchanged and hash-checked. Separate branches/worktrees, read-only
cache, no T265/Nano access or core/TM2/SDK patch changes.

Product regression84tests/0skips PASS; doctor exit0, four install-contract cases
PASS. Fresh build/CTest/stage/.deb extraction/Python/C++ consumers PASS in11.267s,
3,550,017B output. Python -I -S imports t265 sources/native from extracted prefix:
3frames,2m depth,44OctoMap cells,3record/replay frames; SDK absent. NumPy/OpenCV
remain external dependencies from existing read-only venv site. No OS install.

Worker and Lead used distinct fresh CMake build/stage paths with equal source
hashes/head, resolved libraries/toolchain and SOURCE_DATE_EPOCH.
Both123,058B .deb hashes:ee34ec37a3997134aef04bd6a7457bbc47b50e36d1bb819257b5c259d3f6f199.
Native hash:35a8b28445e0d7664eb78a821a4e8370be49869827225bd1c67256b6e720f21a.
All21payload hashes match. Two-build reproducibility on this WSL host is added
to the worker's earlier same-stage archive repeat. Its independent-build
NOT_TESTED field remains a historical snapshot. Cross-host/architecture,
self-contained dependencies, dpkg install and formal redistribution unqualified.

Pose-free stereo-depth VO ran on cached44s/33.6s Office1-5/7 images. First-pose
ATE86.39/50.81mm and1sRPE11.15/8.94mm are measured feasibility, not integrity.
Office1-5 full-SE3 ATE favors firmware instead; timestamp association sets
differ slightly. Shared sensors/calibration allow correlated error.
Local0.1m/5degree gate alarms0 and misses138/71 global position labels.
Post-result cumulative analysis has34good/3unlabelled alarms inOffice1-5 and
misses9bad labels inOffice1-7. Frames correlated; no natural tracking outage,
independent holdout or broad benefit established.

Lead quality checks reproduce2PASS/1FAIL,exit1. Synthetic expected57mm versus
61.65mm gives4.65mm endpoint error, failing the unchanged3mm bound. No skip,
expectedFailure, tuning or monitor adoption. Standalone research quality remains
separate from product regression; config/algorithm/trajectory/measurement hashes
join preserved evidence.

Research reported initial20min coordination overrun to approximately22min during
report repair/cleanup, then stopped without commit. Each measurement under120s/
1GiB, evidence617,215B does not erase overall overrun. Original wrong Debian
dependency metadata, research report errors and Lead aggregation/checker errors
are retained. No new download, camera, root/OS/driver/service change.

v0.1 is not declared complete. Installed-consumer scope is verified; full parity
remains conservatively NOT_ESTABLISHED, frozen wheel SCENE-DEPENDENT.
Universal wheel improvement, optional soak, RL, full Nano Noble boot and public
release are not new required gates. R0–R3 can finish with negative results;
absolute depth/map and broad integrity claims stay open.

Worker report private paths resolve against their original checkouts:
private/worker-worktrees/platform-repro and
private/worker-worktrees/research-integrity. Lead evidence is under
private/integration/parallel-workers-20261003; exact commands, artifact/source
hashes and joins are in the paired JSON.

Next: Lead audits concrete remaining core/lifecycle contracts; no passed-cohort
repeat. Research needs synthetic-error diagnosis and a predeclared holdout/
uncertainty protocol before monitor adoption. Live ROS clock/TF and native
Ubuntu device claims require their actual environment. Private packaging
does not qualify licensing or system dependency installation.

[Platform snapshot](platform-reproducibility.md),
[Research snapshot](research-integrity.md), [Lead joins](parallel-integration.json).
