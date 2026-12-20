# Bootstrap validation — 2026-10-02

## Scope

Only the repository scaffold and read-only diagnostic were checked in the assistant's Linux container. This was not the user's WSL host and had no accessible T265 or Jetson Nano. No RealSense SDK was installed or built; no Viewer, stream, firmware, mapping, GPU compute or accuracy test was performed.

## Executed checks

- `python3 -B -m unittest discover -s tests -v`: **9 tests passed**. Covers WSL hint detection, allowlisted OS parsing, missing files/tools, command error/timeout, USB candidate filtering without serial output, inconclusive USB states and goal/core-file presence.
- `python3 -B scripts/doctor.py --json`: exited 0 and produced parseable JSON with `schema_version=1`, `hardware_validation=NOT_TESTED`, `is_wsl=false`, USB `UNAVAILABLE`.
- Repository text/relative-link and Git hygiene checks were run before the initial upload. No raw diagnostic output is included in the repository.

## Limitations

Tests use fixtures/mocks for failures and USB candidates. The doctor reads sysfs product metadata but does not open devices or prove SDK permissions, USB bandwidth, streaming, WSLg rendering or CUDA execution. It intentionally does not run usbipd, install packages, change drivers, or start the camera. Return code 0 means report generation succeeded, not that the development environment is ready.

No GitHub Actions workflow or recurring job is part of the scaffold. All user hardware milestones remain unverified in STATUS.md. Re-run these checks in WSL before starting M0/M1.
