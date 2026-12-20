# Current full recording/depth/map comparison

The corrected centered90° forward-view public pipeline passes on WSL and the
original Nano using the same frozen32 Office1-7 pairs and prior new raw-only
physical firmware poses. Both hosts freshly record and exactly replay the input,
then run edge/none at212×200 and424×400, three repeats each. Product source,
calibration, input and corresponding depth/validity/trajectory/sorted-map hashes
match. This closes the current full pipeline/RSS evidence gap.

| Profile | WSL median with resize | Nano median with resize | Mean valid fraction | Integrated / exported occupied cells |
|---|---:|---:|---:|---:|
| 212×200 | 10.790–11.097ms | 79.278–79.555ms | 0.689836 | 29 /1250, all repeats |
| 424×400 | 36.368–36.931ms | 272.842–273.330ms | 0.763055 | 28 /1165, all repeats |

Whole neutral-input process high-water RSS: WSL212,448KiB, Nano210,144KiB.
Whole executions:8.220/51.277s; Nano deployment/execution62.998s, controller66.588s.
These are CPU results including retained input and both profiles. They are not
per-profile RAM savings, sensor latency, sustained30fps or accuracy. The smaller
profile reduces computation and changes coverage/map behavior. Capacity reset
excludes3/4 insertions; those exclusions are not geometric detections.

WSL first verifies the full pose-free1.412GB cached SDK bag hash, four raw-stream
counts/order, selected source pixels/timestamps/exposure and exact neutral replay.
Raw-mode WSL RSS237,548KiB has a different scope. Its first import-shadow failure
is retained; an experiment-only import fix preceded successful execution.

The first Nano cached-SDK attempt exits before SDK initialization: prior /tmp
runtime, SDK and raw input are absent. Its0.090s failed execution remains failed.
A separate neutral-boundary protocol transfers116,336,640B of already verified
runtime, current code and28,005,435B of public selected input. It downloads0B and
uses no new SDK/camera/GT/wheel input. Original pixel and firmware-pose values,
calibration, selection and thresholds are unchanged. Both new-mode host results
use the same source and input hashes.

Strict identity and shared locks,60s transfer,120s remote runtime,1GiB process
address-space, one compute thread and64MiB output bounds are retained. The first
disk estimate omitted the extracted nested runtime archive; the corrected
conservative estimate495,852,850B remains below the512MiB free-space preflight.
Actual disk peak is unmeasured. Both new owned scratch directories were deleted;
control-exit0/socket absence verified. Master PTY wrapper exit1 is retained.

No product/TM2/calibration/reset/root/OS changes or new wheel cohort.
Wheel stays SCENE-DEPENDENT; the synthetic3mm FAIL and integrity
NOT_ESTABLISHED are unchanged. Both600s audit workers exceeded their deadline
and were interrupted. Platform's uncommitted report was reviewed against raw
evidence; Research's partial messages are not a completed report.

Exact command, input/source/result hashes, timings, limits and all preserved
failures: [machine-readable report](current-pipeline-desktop-nano.json).
Re-run with a fresh private output using the experiment CLI:

    experiments/openloris_pipeline_replay.py --recording RECORDING
    --record-manifest-sha256 SHA --metadata METADATA --output OUTPUT

Metadata connects the frozen original selection to the verified new physical
firmware capture; it is kept private with the recording.
