# ADR-004: validate real recording loss and repeated playback

Date: 2026-10-02. Baseline librealsense2.50.0, isolated modern host build.

The first actual Windows SDK bag replayed correctly once but emitted each event
2x/3x on subsequent seek/open cycles. A three-cycle synthetic regression reproduced
12/24/36 frames for every stream. At EOF the reader resets the view but caches
stream topics; seek restores them before open adds overlapping queries. Patch0006
excludes already-added connections when retaining existing topics. The same
synthetic test now yields12/12/12 and the real five-stream file has identical
counts across all three cycles. Existing four CTests and Python replay pass.

The Windows official SDK bag recorder also logged frame allocation failures.
Three bounded observations retained pose/IMU sequence gaps. The queue was already
256; reducing debug logging did not remove the gaps. This does not establish the
exact disk/dispatcher bottleneck, but it prevents treating recorder presence as
lossless acquisition. Raw failed measurements remain private.

For the approved short diagnostic, `--buffered-record --seconds 5` copies images
and events into RAM (256MiB image cap,10000-event cap) and writes them after sensors
stop. Its actual observation captured150 image pairs,904 pose,1002 gyro,322 accel
with zero observed sequence gaps. This is neither an unlimited capture service
nor a replacement for WSL live USB. `examples/import_buffered.py` checks hashes
and imports via the existing public neutral data/recording APIs. Raw high-rate
events remain private; the neutral format still contains stereo-aligned poses.

Actual recording input also exposed the full-resolution CPU cost. Explicit
`ResizedSource` uses area downsampling with pixel-center-correct intrinsics,
unchanged metric extrinsics/distortion, and distinct calibration hashes. A ray
and known-plane metric-depth regression passes. The real full/half-size comparison
changes image detail and mapping budgets together; it is not accuracy parity.

Evidence: reports/windows-reference.json; private/diagnostics/sdk-restart-before.txt,
sdk-restart-after.txt,ctest-sdk-restart-fixed.txt,sdk-restart-python.txt,
resized-source-tests.txt. Both real record families stay in private/windows-reference/.
