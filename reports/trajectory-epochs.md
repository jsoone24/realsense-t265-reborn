# Trajectory epoch export and GUI verification

Evidence date:2026-10-02. WSL processing uses OpenCV SGBM/native depth CPU and
OctoMap CPU. These checks establish metadata/display behavior, not accuracy.

| Check | Result | Evidence |
|---|---|---|
| Previous cross-epoch GUI connection | FAIL, reproduced | `private/epoch-gui/before/defect.json`: x0.000/0.003 joined to10.006/10.009 despite map reset |
| Neutral recording/replay/export | PASS, synthetic | `private/epoch-gui/after/verification.json`: CSV epochs0/0/1/1; map epoch1 |
| Corrected GUI3D coordinates | PASS, synthetic | Only x10.006/10.009 in epoch1 pose trace; older coordinates hidden |
| Browser render/pixel review | PASS, synthetic | `private/epoch-gui/after/browser-render.json`; existing Edge, separate profile, local inline HTML |
| WSL Python regression | PASS |47 tests,0 skips |
| Actual Nano CPU regression | PASS |24 tests,0 skips plus existing C++/Python synthetic SDK replay; `private/nano-final/20261002T120450Z/` |
| Actual Nano90-pair recording/replay/depth/map | PASS in one epoch | `private/nano-relocalization/epoch-record-process-2/`: exact90 epoch0 poses exported/replayed; image RAM7,632,000B; record5,413,482B |
| Actual event through that90-pair pipeline | NOT_TESTED | No notification or second epoch observed; original strict gate returned exit2/FAIL; raw result is preserved |
| First attempt SSH connection | BLOCKED before collection | `private/nano-relocalization/epoch-record-process-1/`; a newly authenticated session then passed identity/USB checks |

The Nano90-pair processing median was62.638ms, p9565.252ms, mean valid fraction
0.09547, with90 integrated frames and1,446 exported occupied cells. Backend:
`opencv-sgbm-cpu/native-depth-cpu + octomap-cpu`. Resize occurred during capture;
these numbers are later sequential offline processing, excluding capture,
decoding/export and GUI. They do not establish sustained30fps or end-to-end
latency. The same-camera record and maps stay on Nano, with only metadata
returned. No OS/driver/firmware/EEPROM change was performed.

The live pilot runner now distinguishes an unobserved-event `NOT_TESTED` gate
from a real metadata/depth/map `FAIL`. It still returns nonzero when the required
event condition is unmet. This reporting repair was not used to relabel the
earlier raw result or claim a new live event. The synthetic epoch assertions and
previous actual SDK notifications cover separate parts of the path.
