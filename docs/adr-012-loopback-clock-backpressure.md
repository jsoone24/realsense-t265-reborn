# ADR012 - First-forward clock and lossless loopback delivery

Date2026-10-03. Preserve DEV_SAMPLE wire ABI and original vendor firmware.
DEV_GET_TIME occurs before DEV_START/file preparation; anchoring raw timestamp
origin there makes input stale while wheel timestamps are assigned on receipt.
Patch0008 anchors the shared source timeline at the first actual forward and
preserves all later/cross-stream source intervals. A75ms-delay packet fixture
fails before the correction and passes after it; mixed/invalid clocks remain
rejected. A measured raw6s partial arm passed echo with setup12.6002ms, but later
native teardown timed out137, so that trial has no complete A/B result.

A longer Office1-5 trial then lost gyro counter88 at0.444s. Upstream playback
uses real-time per-stream dispatchers of size1 and discards queued work under
pressure. Loopback now sets its private playback to non-real-time (blocking
backpressure) and paces each USB forward by the original source timeline using
a steady clock. Arrival time is measured after pacing. This prevents input
queue drops; it does not claim disk/USB deadline guarantees or hide late input.
Ordinary user playback remains unchanged. Full physical raw echo count/hash,
clock spread and wheel USB timing gates remain mandatory for every arm.

Native synthetic slow-callback fixture reproduced11/80 real-time frames versus
80/80 contiguous frames with lossless source pacing. WSL and ARM64 SDK/Viewer
builds passed. The first patched45s physical raw-only arm passed capture,
restoration/reset and independent live recovery. Final series outcomes remain
separate from this transport repair; preserve all invalid attempts.

Reuse patch0008 instead of a later overlapping diff to keep forward/reverse
idempotence checks useful. Snapshots and before/after failures stay private.
Large staged inputs are hashed once, then a private certificate binds SHA256
to dev/inode/size/mtime/ctime; every invocation checks that identity plus small
metadata hashes. Changed bytes or replacement inodes are rejected before
camera access. Firmware echo hashes/counts remain required; this optimization
is not firmware-input acceptance proof. Split file extraction/read-only setup
from camera arms to retain120s/1GiB bounds.
