# ADR-017: tolerate small pose reversals; restart live sessions after stalls

Date 2026-10-04. Status: implemented; hardware re-soak pending.

## Evidence
Soak #2 (`private/winusb-transport/v02-soak-2`) ran on the WSL USB/IP path while other
projects kept host load near 40. Within 110 s the SDK delivered poses with 160 gaps
over 10 ms (max 644 ms) and six backward timestamps. `SDKSource` treated every backward
pose as a reset: six epochs, five map clears; then video stopped and the mapper ended
on the 20 s stereo timeout although the device stayed attached. Soak #1 at load ~5 had
no epoch change.

## Decision
- `SDKSource._pose_time_decision`: a same-domain pose less than 0.5 s older than the
  latest one is a late delivery: drop it and count `pose_reordered_dropped` /
  `pose_reorder_max_s`. A larger reversal or a clock-domain change still starts a new
  epoch, now with the magnitude in the discontinuity reason. Relocalization
  notifications and device removal are unchanged. Under `global_time` a firmware reset
  does not move host-synchronized time backwards, so resets are not hidden by this rule.
- `examples/live_mapper.py --restart-on-stall N`: after a stream stall (timeout without
  device removal) close the session and open a new `SDKSource` (one instance per
  session); each session starts a new map. Device removal still ends the process so the
  trial supervisor can re-attach.

## Limits
The 0.5 s tolerance is a design bound, not fitted to data. Dropping late poses loses
them for consumers; counts are reported. Map continuity across restarts is not provided.
The underlying WSL bridge sensitivity to host load is not fixed by this change.
Regression: `test_small_pose_reversal_is_dropped_not_a_new_epoch`, full unittest, SDK
synthetic checks (entry, python, notifications, native release, backpressure).

## Addendum (same day): clock source and stall recovery
Soak #3b showed the reversals were 0.53 s backward steps of SDK `global_time` after +644 ms
forward jumps, caused by the TM2 device→host offset estimator over USB/IP (see
reports/v02-reliability.md); device sequences were regular. `SDKSource(global_time=False)`
now takes `FRAME_TIMESTAMP` metadata (domain `device_hardware`) and ClockMapper maps it to
host time; a 20 s live probe had no reversal or loss. Default stays the SDK's global_time
for v0.1 compatibility. Video stalls under load left the device video-dead until an SDK
reset or replug, so reopening a session (`--restart-on-stall`) is insufficient there;
`run_wsl_live_trial.py --reset-on-stall N` performs approved reset recovery instead.
