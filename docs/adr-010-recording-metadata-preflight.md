# ADR010: reject invalid record metadata before mutation

Date:2026-10-03; observed while converting public images and newly generated
physical T265 firmware poses through the existing neutral recording API.

`numpy.searchsorted` returns a NumPy integer. The converter placed it in
`Pose.sequence`, which the JSON encoder cannot serialize. `Recorder.append`
previously wrote an NPZ and appended metadata to its in-memory list before
encoding the journal entry. Encoding then failed, and `__exit__` tried to encode
the same invalid list into the manifest and failed again. A rejected frame could
therefore poison an otherwise valid prefix and mask the original error. The
first failed conversion is preserved in ignored private evidence.

The converter now uses an explicit Python `int` at the association boundary.
The reusable Recorder separately validates all metadata with finite JSON
encoding **before** payload/state mutation. The JSON roundtrip also owns nested
metadata before native compression releases the GIL. After writing a payload,
its metadata enters the in-memory committed list only after the journal write.
The file format and calibration/image-hash contracts are unchanged. Unsupported
metadata raises a clear `ValueError`; arbitrary Python objects and NumPy integer
metadata are not silently coerced.

Two regressions reproduce a valid prefix followed by unsupported pose/frame
metadata. One verifies explicit partial recovery and no orphan NPZ; the other
catches rejection, corrects the metadata and continues the same recording.
Firmware-pose association also verifies JSON serialization, stale-clock gating
and confidence gating. Current conversion of all39 real-image pairs matches the
earlier successful manifest hash exactly. WSL64 tests/skip0 and actual Nano28
CPU tests/skip0 plus synthetic C++/Python SDK regression pass.

This prevents the demonstrated serialization failure from corrupting the valid
prefix. It does not promise fsync/power-loss durability, remove orphan files
after arbitrary disk I/O failures, or make recording thread-safe. Calibration
changes, clock discontinuities and frame budgets retain their existing gates.
No camera/reset/calibration/OS action is added to recording.

Evidence and bounded-policy conclusions:
[recorded pilot](../reports/openloris-geometric-pilot.md),
`private/openloris-geometric/regression-prefix.log`,
`private/openloris-geometric/neutral-current-recorder/`,
`private/nano-final/20261003T013258Z/result.json`.
