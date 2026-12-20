# ADR014 - Explicit native owner release while yielding Python's GIL

A physical pending-frame control reproduced final-device destruction deadlock:
tm2_sensor::dispose waits for its dispatcher while the active Python callback
needs the caller's GIL. Stop/close alone did not synchronize that pending frame.
Native GDB15.1 stacks establish this control; the original long-series incident
had no native stalled stack and is not retrospectively assigned the same cause.

Add release_native() to patched device/sensor/context bindings with GIL release.
Invalidate only the owned wrapper and preserve other aliases. SDKSource retains
owned sensors, stops/closes, clears notifications and restores options before
releasing sensor/playback/device/context. Loopback uses the same helper inside
watched stages. External unpatched bindings remain usable without this guarantee.
Do not concurrently access the same wrapper during its explicit release.

A synthetic notification fixture separately exposed const-char setter lifetime
errors. Extend patch0004 to own input strings and build the C payload during
injection, preserving Python property names and public C/C++ ABI. Keep all
failed fixtures; never weaken payload assertions to manufacture a pass.

WSL/ARM builds and73unit tests/skip0 pass. Actual Nano synthetic regression and
the matched physical pending-frame control pass, followed by independent5s live
and factory calibration readback. SDK C++ core is byte-identical to the frozen
wheel cohort; no reset/calibration write/firmware change in that control.
[Lifecycle evidence](../reports/native-handle-lifecycle.md) records hashes,
source changes, debugger failures and historical attribution limits.
Final SDKSource integration also checks actual queried sensors are retained and
invalidated after close; the missing-registration regression fails before repair
and passes after it on WSL and actual Nano. The unpatched failure is retained.

Frozen wheel weights, input, OptiTrack metrics and classification are unchanged.
No post-repair accuracy A/B or long soak was performed. Broader stability remains
unverified.
