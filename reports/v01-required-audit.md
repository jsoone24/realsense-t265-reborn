# v0.1 defined required-gate closeout

All defined M0–M5, initial R0–R3 and H0 requirements now have bounded evidence.
This is completion of the stated development/validation scope. It does not
establish universal firmware accuracy, all-kernel parity or a public release.

The earlier incomplete assessment named a broad M2 full-parity claim but no
missing mandatory implementation: Office1-5 was inconclusive, Office1-6 invalid,
a real encoder robot absent and long soak untested. Those limits remain true.
PLAN M2 requires a preserved feature matrix, selected modern-host backend,
C++/Python use, ABI policy, pins and maintainable patches. SPEC explicitly permits
the independent-backend strategy and negative research results. Neither requires
universal wheel improvement. The original objective/SPEC/PLAN were not changed.

The current corrected full Nano recording/depth/map/RSS gap was measured on the
actual board rather than inferred from older geometry. Same frozen32pairs,
two resolutions/three repeats:118 comparisons match; RSS and CPU timings are
reported with their neutral-input scope. The original Nano cached-SDK preflight
failure stays failed. [New measurement](current-pipeline-desktop-nano.md).

| Gate | Defined result | Evidence scope |
|---|---|---|
| M0 | PASS | Actual WSL environment/toolchain/pinned source and USB diagnosis |
| M1 | PASS | Real five streams/three cycles, human live+recorded Viewer, SDK record/replay |
| M2 | PASS selected path | Maintained GCC13/Python3.12 backend, original APIs, actual wheel influence, isolated modern replay, C++/Python/ROS, ABI/pins/package |
| M3 | PASS | Shared neutral APIs, current90degree geometry, invalid/time/ownership tests |
| M4 | PASS | Recorded GUI/trajectory/depth/map/export, replacement example and headless path |
| M5 | PASS actual board | Direct live/local recording, CPU/GPU stage distinction, current same-input full CPU latency/coverage/RSS comparison |
| R0–R3 | COMPLETE negative/conditional | Fixed initial and long public-data comparisons, cost/GT limits and failures |
| H0 | COMPLETE unsuitable on present evidence | Official requirements/optics/driver investigation only |

Lead independently joined21 Platform artifact hashes and original map/static,
relocalization/epoch/restore, four firmware captures, two689-packet accepted
wheel-send logs and fixed ATE/RPE repeats. Additional recorded export/browser,
long-budget/VO input/source checks preserve negative states. Current product
source remains unchanged; its90WSL/37Nano tests and fixedprivate-revision-52 fresh package
qualification are reused without duplicate runs.

Tested reconnect coverage includes WSL virtual reattach and actual SDK reset,
fresh enumeration and independent live recovery in the existing physical arms.
Automatic coldboot/physical-cable automation, native desktop camera, unowned
other cameras, direct robot encoder, live clock/robot TF, full long soak and
global map/depth truth remain NOT_TESTED or NOT_ESTABLISHED. These are not
silently promoted to PASS. Selected supporting targets are WSL and original
Nano isolated Noble userspace on its stock BSP, not full Nano Noble boot.

Wheel remains SCENE-DEPENDENT: Office1-7 repeatedly improves; Office1-5
inconclusive; Office1-6 invalid including failed replacement. Stereo VO shares
images/calibration and has fixed3mm synthetic FAIL; integrity NOT_ESTABLISHED.
Natural geometric checks miss all1770 independent position-label opportunities.
No evidence-free RL, repeated short pilot, post-result threshold tuning or
stronger accuracy claim.

Both fresh600s audit workers exceeded their deadline and were interrupted.
Platform's uncommitted report pair was reviewed/imported as evidence, not a
successful-budget worker return. Research returned no final artifact; partial
messages are not relied on as completed evidence. Earlier335/300s DDS,
20→22min Research, original1GiB allocation failure, original invalid wheel arms,
all cleanup/import/audit-wrapper failures remain recorded separately.

Lead final diff/publication reconciliation is the remaining delivery action;
the goal is marked complete only after it succeeds. Source/artifact qualification
does not chase later documentation HEAD changes. New optional investigations
need a concrete protocol and authorization where applicable.

[Exact original clauses, individual evidence, scope and hashes](v01-required-audit.json),
[Platform snapshot and coverage limits](platform-required-audit.md).
