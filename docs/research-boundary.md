# Platform (A) vs research (B/C/D) boundary — v0.2

Decided by the user 2026-10-04. A (this repo) is the T265 sensing platform. Research
algorithm development is owned by one research repo per line: **B** depth (new depth
estimation, boundary refinement, uncertainty, photometric ensemble, temporal refinement,
insertion policies), **C** pose integrity / failure detection, **D** view selection and
active motion. Nothing was deleted and no default changed in this split. A keeps frozen
copies until the receiving repo confirms reproduction; afterwards only a verified,
specific version may come back to A as an optional backend. A never depends on a
research repo's main branch or another project's private paths.

Classification is by actual call path (checked with grep on 2026-10-04), not file name.

| File(s) | Runtime use | Decision | Owner |
|---|---|---|---|
| `sdk.py`, `sources.py`, `model.py`, `recording.py`, `geometry.py`, `depth.py` (StereoDepth), `mapping.py` (OctomapMapper + `select_points` hook), `live.py`, `ros_live.py`, `ros.py`, `stream.py`, `viewer.py`, `pipeline.py` | live mapper / replay / ROS | **keep** (A product) | A |
| `verification.py` (GeometricVerifier, InspectionPolicy, ExtraComputeBudget) | `pipeline.run` (default policy `none`) | **keep, fixed baseline** | A; new integrity research → C |
| `cuda_depth.py`, `cuda_stereo.py`, `native/*.cu` | optional backends, not default | **keep** (A GPU acceleration, item 5) | A |
| `depth_quality.py` (BoundaryAwareStereoDepth, boundary filters) + `tests/test_depth_quality.py` | none (opt-in; experiments/tests only) | **frozen baseline in A** (2/16 pre-registered PASS, small effect; not default) | B |
| `map_quality.py`: `depth_tolerance`, `reproject` (generic geometry) | none | frozen in A; candidate generic utilities | A (if adopted later) |
| `map_quality.py`: `temporal_confirm`, `VoxelConfirm`, `PolicyMapper` + `tests/test_map_quality.py` | none (opt-in research mapper) | **frozen in A**, algorithm development → B (D8: no policy passed) | B |
| `experiments/depth_quality_v02*.py`, `temporal_fusion_d4*.py`, `octomap_quality_d8.py`, `map_quality_common.py`, `map_policy_runtime.py` | experiments | frozen historical; handed over | B |
| `experiments/depth_accuracy_strata.py` | D435 agreement evaluator | keep (sensor characterization tool); copy handed over | A + B copy |
| D6 deep-stereo code (worktree only) | — | **not merged**; in B package; report kept in A | B |
| D10 directional observability (worker running) | — | goes to B package when finished; report kept in A if it is characterization | B |
| `experiments/integrity_v02_*.py`, `research_integrity_*.py`, `research_synthetic_diagnosis*` | experiments | frozen historical; handed over | C |
| wheel tools/experiments (`tools/wheel_*`, `t265_wheel_loopback.py`) | firmware feature validation | keep (A: original T265 wheel API) | A |
| Reports `depth-accuracy-v02`, `depth-quality-v02`, `deep-stereo-reference`, `v02-map-quality`, `wheel-qualification-v02`, `integrity-v02` | docs | **keep** as sensor characterization / historical baselines | A |

Handover packages (code, tests, protocols, schemas, source hashes, git state, known
failures, read-only data paths; no large data): `private/handover/B-depth/20261004-v02/`
and `private/handover/C-integrity/20261004-v02/`, built by `tools/make_handover.py`.
No D package yet: A has no view-selection/active-motion code.

Interfaces A must provide to B/C/D: see [research-interface.md](research-interface.md).
