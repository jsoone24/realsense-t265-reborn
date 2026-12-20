# Known issues and next evidence

As of2026-10-04 KST, the defined v0.1 required gates are complete. Build, synthetic execution, actual device operation and accuracy remain separate claims. The historical failures and unmeasured broader scopes below are retained.

| Gate | Evidence | Next concrete action |
|---|---|---|
| T265 runtime USB in WSL | Standard usbipd driver transition still fails; omitting only port-cycle also failed. Existing WinUSB raw transport with TCP_NODELAY and local Python3.14.8 passed3×5s WSL streaming and human live Viewer check. | Use the bounded local transport within approval. Cold boot automation and long stability remain unverified. |
| Original feature parity | Original WSL features and Nano relocalization pass. Long actual encoder series is SCENE-DEPENDENT: Office1-7 repeat benefit, Office1-5 inconclusive, Office1-6 invalid. | Preserve failed trials and the fixed evaluation; no general wheel accuracy/parity claim. Physical encoder equipment unavailable. [Long series](../reports/openloris-wheel-series.md). |
| Public firmware capture reliability | Lossless loopback repairs callback drops; all12original long raw echoes pass. Duplicate pose time invalidates Office1-6, retry137 stays failed. A separate physical pending-frame/GIL mechanism is controlled-repaired. | Explicit owned release after stop/close/notification clearing. Exact historical cause and long soak unverified; no further cohort A/B. [Lifecycle follow-up](../reports/native-handle-lifecycle.md). |
| Live Nano T265 | Direct C++5stream3cycles and Python60-pair local recording/depth/map passed, including clean exit after lifecycle/environment fixes. | Longer simultaneous recording/processing is optional and unverified; bounded sequential workflow is documented in reports/nano-live.md. |
| Full Noble Nano OS | Our processing uses an isolated userspace on stock kernel/BSP. | Consume the other project's feature-specific verified contract. Do not infer a whole-system upgrade. |
| Research generality / complete online allocation | Current90° view, long Office1-5/7 natural new-firmware poses,40 common inclusive online budget comparisons. All1,770 actual checks PASS; one overrun arm invalid, three GT labels unavailable. | No repeatable geometric-selection benefit established. Budget suffix drops/capacity resets are not detections; whole IO/power, map truth and broad scene generalization remain untested. [Long negative result](../reports/openloris-long-compute-budget.md). |
| Geometric check scope | Historical automatic-view short pilot lost most clean inputs. Forward-view repair and long natural run give adequate tracks/all checks PASS yet miss offline absolute10cm position labels. | Preserve the historical failure and the new local/global limitation. Evaluate a pose-independent estimator as research only; do not retune thresholds from test outcomes or claim integrity from a low residual. [Long result](../reports/openloris-long-compute-budget.md), [view repair](../reports/openloris-depth-reference.md). |
| Mapping limits | Local OctoMap may reset at node budget; transient insertion memory can exceed the retained-node cap. No loop closure or retrospective correction. | Surface resets, select explicit map quality limits, measure long runs when live input exists. |
| SDK discontinuity | Synthetic buffer invalidation and actual Nano live notification/epoch0→1/post-event pose delivery PASS. | Keep recording segments separate across epochs; full downstream map/GUI behavior during a live event and natural loop-closure accuracy remain unverified. [Evidence](../reports/nano-relocalization.md). |
| Real Nano geometry checks | Seven fixed checks returned UNAVAILABLE for insufficient tracks and blocked those map insertions. | Textured input and an independent reference are required for real benefit/accuracy claims; do not count unavailability as detected error. |
| ROS integration extent | Local two-process synthetic messages passed. No robot TF/calibration tree or live clock synchronization. | Add robot-specific transforms only from measured calibration and clocks. Do not fabricate covariance. |
| Packaging / publication | Local prefix/venv recipes run; no self-contained wheel/container. | MIT applies to original code. Review upstream and binary obligations per artifact. |
| Recording metadata failure | Unsupported NumPy integer metadata previously wrote a payload and poisoned manifest close. Finite JSON preflight now rejects before mutation; prefix recovery/continued corrected recording PASS on WSL/Nano. | File format is unchanged; fsync durability and arbitrary disk-error/orphan recovery are not guaranteed. [ADR010](adr-010-recording-metadata-preflight.md). |

All long tasks have bounded timeouts. A failed or blocked test is not success. No automatic reboot, Windows login change, remote service, CI or release is enabled. User-authorized code commits/pushes are separate from runtime scripts.

Windows SDK real-time bag recording to the private WSL path shows pose/IMU allocation drops. Queue and log-level comparisons did not remove them. The bounded RAM-copy diagnostic followed by disk writes had zero observed sequence gaps. This is a five-second reference workaround, not a continuous capture service or WSL USB repair.

Direct WSL SDK recording through the new raw transport did not show these gaps in
the measured five-second capture. It replayed with exact counts under2.50.0 and
2.58.4 after the shared repeated-open fix. The short run does not establish long
recording stability. Firmware loopback is also not equivalent to host playback:
upstream2.50.0's commented forwarding body is restored by patch0008. Actual Nano
same-camera raw replay and subsequent live recovery pass; WSL physical loopback,
arbitrary bags and long playback remain unverified. [Evidence](../reports/nano-firmware-loopback.md).


Long public wheel cohort: **SCENE-DEPENDENT**, with stable effect/ATE/RPE
improvement only established in Office1-7. Office1-5 repeat gate is inconclusive;
Office1-6 is invalid due to duplicate global pose timestamps. Its one replacement
later timed out137 at Python native device destruction after reset. Independent
factory/live recovery passed, but the main trial did not complete and is not
scored. The notification GIL patch alone is not a full device teardown fix.
Post-cohort capture now rejects eligible non-increasing pose timestamps without
rewriting them. No more A/B retries or weight/gate tuning in this cohort.
[All aggregate results and failures](../reports/openloris-wheel-series.md).

Post-cohort owner release: physical pending-frame/device-GIL control and independent5s recovery/readback PASS. Synthetic input strings now owned, previous invalid-UTF/completion fixtures preserved.73unit tests/skip0 and actual Nano SDK regressions PASS. [ADR014](adr-014-native-owned-handle-release.md).

SDKSource owns one entry attempt per instance. Stale reuse used to return empty
input; construct a fresh instance for a new session. Native start/stop unchanged.
[Decision](adr-016-sdk-source-session-entry.md).
Combined ROS/full-suite1GiB AS fails a large ROI allocation;2GiB passes with
VmHWM116,092kB, not a Nano RSS claim. New calibrated publisher transport/live
clock/robot TF unverified. [Evidence](../reports/parallel-followup.md).

Closeout qualification: current SDKSource entry guard now also passes actual
Nano software-bag regression37tests/0skips and12/12/12fresh frames. New calibrated
publisher branch passes same-host DDS4topics×3messages; live clock/TF/LAN remain
unverified. The DDS worker's335s total exceeds its300s deadline; functional PASS
does not erase that overrun. M2 full parity remains unestablished, while initial
R0–R3 negative/conditional evidence is complete. Broad generality/long soak is
not a newly required gate. [Current audit](../reports/v01-required-audit.md).

Current packaging qualification: two fresh paths pinned to private-revision-52 and the same
measured20 source files/dependencies/epoch pass CTest/extracted consumers and
match all21 payload/native/deb hashes. Historical embedded-HEAD mismatch is
preserved as different provenance input, without rewriting it. Cross-host/ARM
packages, bare-metal cameras and system-install transactions remain untested.
Do not repeatedly rebuild after report-only Git HEAD changes.
[Scope and provenance](../reports/platform-current-repro.md).


Final clause audit separates defined-gate completion from unqualified parity:
no missing mandatory implementation was identified from the prior broad M2
residual. Wheel SCENE-DEPENDENT, direct robot encoder/automatic coldboot/cable
automation NOT_TESTED, integrity/global depth-map accuracy NOT_ESTABLISHED and
long-soak limits remain unchanged. Current full recorded depth/map/RSS was
measured on actual Nano using32frozen pairs; the initial missing-cache protocol
is still FAIL. Two latest600s audit workers overran and were interrupted.
[Required audit](../reports/v01-required-audit.md),
[current pipeline](../reports/current-pipeline-desktop-nano.md).
