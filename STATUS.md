# Verification status

The v0.2 evaluation closed on 4 October 2026. Native Ubuntu 24.04 camera testing was deferred. The Python package retains its 0.1.0 version. Research milestones and package versions are tracked separately.

## Source snapshot

The CPU build was checked on Debian 13 x86-64 with Python 3.12 and OctoMap 1.9.7. See the [build instructions](README.md#try-the-cpu-pipeline). The geometry CTest and a 30-frame synthetic replay with an offline HTML export passed. Of 130 Python tests, 123 passed. Six CUDA tests and one ROS 2 Jazzy test need separate runtimes. No real camera, Jetson or Windows driver was exercised during this review.

All 17 patch files applied to the relevant upstream source files. The shared ROS reader change also applied to 2.58.4. This checks source compatibility only.

## Historical evidence

[WSL mapper](reports/v02-live-mapper.md) · [Reliability](reports/v02-reliability.md) · [Desktop and Nano](reports/current-pipeline-desktop-nano.md) · [Limitations](docs/known-issues.md)

Reports record historical builds, paths, hashes and licensing decisions. Private host paths, branch names and revision IDs have been replaced with placeholders. Numbered revision labels only distinguish historical runs. Previous source hashes, internal commit IDs and line references describe the original experiment, not this edited snapshot. Some evidence and lab helpers are private. Do not use historical reports as permission to operate hardware or redistribute binaries.
