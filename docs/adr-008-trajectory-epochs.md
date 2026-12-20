# ADR008 — Preserve world-frame epochs in exports and the offline GUI

Date: 2026-10-02. The mapper already clears its local map at an accepted pose
epoch change. The trajectory export and GUI nevertheless dropped epochs,
connecting positions from unrelated coordinate systems on the same map.

A four-frame synthetic recording with an explicit10m world-frame change
reproduced this defect: the old GUI connected x=0.000/0.003 to10.006/10.009 while
the mapper correctly reset. This is a coordinate interpretation defect, not
evidence of a10m tracking error or a known transform between the epochs.

Keep the first four trajectory columns and append `pose_epoch`. Summaries expose
`map_epoch` and `trajectory_epoch_counts`. The same reusable renderer now
displays only trajectory positions belonging to the displayed map's epoch.
If a known map epoch has no trajectory epoch metadata, hide that path rather
than guess an alignment. Separate line segments alone would still overlay
unrelated worlds. Legacy renderer calls with no epoch information remain an
explicit unknown-epoch snapshot. No map alignment or pose correction is added.

Synthetic recording → replay → CSV → map/HTML assertions passed. The generated
HTML rendered in existing Edge with a separate temporary profile, and its
pixels were reviewed: only epoch1 appears in the3D scene. WSL47 tests and actual
Nano24 CPU tests passed without skips; the latter needs no optional GUI package.

A new Nano live pilot locally recorded90 resized stereo pairs, replayed exact
epoch metadata and processed depth/OctoMap. All poses were epoch0 and no firmware
relocalization notification arrived. Therefore this run does not verify an
actual live event through the whole downstream pipeline. The older successful
SDK notification/epoch trials remain separate evidence. Do not reinterpret this
unobserved-event gate as either an observed event or a processing failure.

[Measured scope and limits](../reports/trajectory-epochs.md). Raw synthetic and
Nano diagnostic results remain in `private/`.
