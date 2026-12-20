# ADR-006: release SDK callbacks before interpreter shutdown

Date2026-10-02. A real Nano Python capture/record/depth/map session printed its
computed result but exited139. The supervisor correctly recorded FAIL_REAL_HW.
The preceding native C++ three-cycle stream test exited normally. This motivated
checking lifetime and interpreter boundaries independently.

`SDKSource` registered bound methods and a closure capturing itself with native
callbacks. Those C++ callback holders are outside Python's cycle collector:
Source owns device/playback, which owns callback, which owns Source. `close()`
stopped/closed streams but retained device/context/playback. The same lifetime
defect was independently reproduced on WSL with an existing synthetic bag:
after context exit, deleting the source and running GC still left its weakref alive.

Register weak method callbacks and release native owners explicitly during
`close()`. Owned stereo arrays, calibration and measurement counters remain usable
after closure; native device handles are only available inside the source context.
Late notifications after stop are ignored. No forced process exit or ignored
crash masks cleanup failures.

The WSL weakref probe changed retained=true to false.35 unit tests and the actual
synthetic SDK12-pair/pose/IMU/extrinsics regression passed, including a native
source-release assertion. The corresponding Nano rerun is recorded in
reports/nano-live.json with its actual process exit; calculation output alone is
not a clean-shutdown result. This establishes a corrected lifetime defect. It
does not establish that this was the initial exit139's cause.

The next session exited134 when its postflight **system** Python inherited
PYTHONHOME/PYTHONPATH from the isolated Noble interpreter. It reported missing
`encodings` during Py_Initialize, after the main application had returned under
`set -e`. The USB probe now unsets those variables for that child only, and a
separate application-exit marker distinguishes processing shutdown from postflight
failures. No system Python configuration changes. The initial139 lacks a native
stack and is not assigned a definitive cause.

Raw before/after evidence: private/diagnostics/sdk-source-lifetime-{before,after}.json,
private/diagnostics/sdk-lifetime-{unit-tests.txt,integration.json}, and
private/nano-live/python-edge-1/.

The final real Nano regression also passed17processing tests, native C++/Python
synthetic SDK replay and the weakref release assertion. Evidence:
private/nano-final/20261002T070033Z/. The repaired live workflow and its postflight
both exited0 in private/nano-live/python-edge-clean-env/.
