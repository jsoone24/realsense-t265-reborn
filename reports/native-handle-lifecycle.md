# Native Python owner release

Post-cohort controlled repair2026-10-03: **PASS_CONTROLLED_NATIVE_FIX**.
This is lifecycle validation, not another wheel accuracy trial.

A physical T265 frame callback was held through sensor stop/close, then made
ready while the Python owner held the GIL and destroyed its final device wrapper.
Native stacks show rs2_delete_device -> tm2 destructor -> tm2_sensor::dispose ->
dispatcher::stop waiting for the active callback in PyEval_RestoreThread under
frame_source::invoke_callback. The controlled unpatched release stalled. One
ordinary5s live/reset/release did not reproduce it; that pass was not a repair.

Patch0005 adds release_native() to device/sensor/context. SDKSource and loopback
stop/close, clear notifications and restore options, then release owned wrappers
with the GIL yielded. Independent aliases remain valid and release is idempotent.
C/C++ ABI, firmware and core SDK binary are unchanged. External unpatched bindings
retain their weak-callback fallback without this specific teardown guarantee.

The matched fixed physical control completed one pending frame and device
release72.602ms. Fresh5s C++ live received left/right149 each,gyro997,accel320,
pose899, gaps/reordering/nonfinite0, clean shutdown. Independent original
calibration readback matched. Reset0/calibration writes0.

Software ownership regression failed three completion assertions. Exception
instrumentation exposed invalid UTF in delayed synthetic notification text;
notification clearing alone did not fix it. Source audit found const-char setters
into temporary pybind11 string casters. Patch0004 now owns synthetic input strings
and builds the C payload during on_notification. Heap churn, delayed exact text,
active/queued clear/replace and ownership regressions pass on WSL and actual Nano.
Failed fixtures and corrected interpretations remain private. Live vendor
notification input is unchanged.

WSL/ARM builds,73unit tests/skip0, native replay/notification/ownership regressions
and actual Nano SDK regression pass. Final SDK archive13,995,273B; full byte/hash and
stage provenance are in [JSON evidence](native-handle-lifecycle.json).

Final integration review found missing SDKSource sensor registration. The actual
synthetic replay assertion fails before repair; registering each queried sensor
makes ownership/invalidation assertions pass on WSL and actual Nano with12frames.
Both versions and their results are retained. This adds no physical wheel trial.

Stock GDB8.1 failed CFI op45; its partial stack was not sufficient. This matches
the [GNU AArch64 fix](https://sourceware.org/pipermail/gdb-cvs/2019-May/045370.html).
An existing Noble GDB15.1 package was hash-verified and privately staged. No OS
installation, root, driver or BSP change. For manual loader execution preserve
loader symbols and add Python executable symbols after stopping; replacing the
main symbols obscured libraries, and that failed diagnosis is retained.

The historical long-series trial28 had no native C++ stalled stack, so its exact
cause is not retrospectively proved. No long teardown soak or new wheel A/B was
run after this repair. Office1-6 stays INVALID and the frozen classification stays
SCENE-DEPENDENT. [Long series](openloris-wheel-series.md).
