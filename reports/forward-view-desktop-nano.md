# Actual Nano CPU comparison after forward-view repair

The same32 frozen Office1-7 stereo pairs, spanning33.465s, were processed by
the current public StereoDepth/ResizedSource APIs on WSL and the original Nano.
Two profiles each ran three times. Entire depth and validity-array SHA256 values,
calibration/input-selection/source hashes and valid fractions match across
all six corresponding runs. This is CPU consistency/performance PASS, not
absolute depth/map accuracy or a new wheel firmware trial.

The previously staged1,412,137,504B pose-free raw bag was read on Nano; no original
images or GT were transferred again. Only39,069B of code/selection metadata
were deployed. Both hosts rehashed the complete converted bag and required
all raw stream counts plus exact selected pixels/times/exposure. Four recorded
profiles contain zero pose profiles. The published calibration explicitly
declares the base frame; no camera-to-pose transform was guessed and no pose
was provided to stereo. SDKSource's requirement for a declared pose transform
was not weakened.

| Profile | Valid fraction | WSL median with resize(ms),3 repeats | Nano median with resize(ms),3 repeats | Output equality |
|---|---|---|---|---|
|212×200|68.98%|7.674/7.585/7.669|53.686/53.675/53.564|depth+validity all match|
|424×400|76.31%|30.841/30.896/31.189|229.278/228.926/228.645|depth+validity all match|

The32 samples are spread through a long input, not an end-to-end live streaming
rate. Processing times exclude bag hashing/decoding and output writing; full
benchmark executions were6.14s WSL/35.27s Nano. Remote orchestration took38.64s,
within120s/1GiB. New Nano peakRSS was not separately measured; a1GiB address-space
cap is a bound, not a memory-performance measurement. Nano's existing isolated
Noble Python3.12/NumPy1.26.4/OpenCV4.10.0 and legacy SDK/runtime were reused.
Kernel/BSP/full OS support is unchanged. Backend is CPU SGBM/native CPU Z;
these times are not30fps, GPU acceleration or sensor-to-output latency.

There was no camera initialization/firmware loopback/calibration/reset or OS
change. Existing cached source remains available. The scoped SSH close request
returned0; its immediate socket check raced asynchronous removal. That original
check is retained, and after the master exited a separate check confirmed the
socket absent. No other chat/session was changed.

WSL80 tests/skip0 PASS after source-calibration helper extraction. The first
[reference comparison](openloris-depth-reference.md) keeps its original code
hashes; a shared helper now supplies exactly the same source geometry. Sensor
differences remain large and absolute accuracy NOT_ESTABLISHED. Wheel remains
SCENE-DEPENDENT with unchanged scores/gates; recorded processing success is not
wheel-fusion success.

Code: experiments/openloris_raw_depth_replay.py. Private evidence:
depth-reference/{office1-7-wsl-raw-replay-1,cached-raw-processing-1,
nano-cache-preflight-1.json}. [Aggregates and hashes](forward-view-desktop-nano.json).
