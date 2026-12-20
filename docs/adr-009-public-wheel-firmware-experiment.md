# ADR009 — Public encoder data through the actual T265 firmware

Date: 2026-10-02. Physical encoder equipment is unavailable. This does not
prevent a firmware experiment using a publicly recorded robot run. OpenLORIS
Office supplies native T265 Y8 stereo, uncalibrated gyro/accel, encoder-derived
body-frame linear velocity, timestamps, camera/IMU calibration, static sensor
transforms and independent OptiTrack ground truth in the same ROS1 bag.

Use the first six seconds of Office1-1, obtained with indexed HTTP ranges from
the official author's pinned Hugging Face mirror. Convert only the four raw
streams to a verified SDK bag. Keep encoder measurements and ground truth in
separate files. Neither recorded T265 poses nor odometry poses enter the raw
bag or the wheel velocity adapter. Original image `header.seq` is exposure in
microseconds, not a frame number. IMU source sequence continuity is audited
separately before assigning SDK counters.

The dataset camera differs from the attached camera. Feeding those images with
the attached camera's factory calibration would invalidate the experiment.
Apply the source camera/IMU intrinsics and sensor transforms through volatile
DEV_SET APIs, with a saved original snapshot, firmware readback and restoration.
Do not call EEPROM `write_calibration`, firmware update or factory reset. A
normal runtime device reset after restoration clears the temporary wheel
configuration. This can discard the runtime's learned map and requires the
distinct device-calibration approval defined in AGENTS.md.

Source sensor transforms do not specify the original firmware's pose gauge.
Choose the attached camera's original pose-to-left-camera transform as a
virtual gauge, then transform every source sensor, encoder extrinsic and ground
truth consistently into that gauge. This is a coordinate choice, not an
estimated trajectory alignment or a claim about an unavailable source factory
body transform.

Inspection of v2.50.0 found the motion-intrinsics setter always rejected both
gyro and accel: it mixed enum types and used an impossible disjunction. Other
setters ignored firmware response errors and retained stale host calibration
snapshots. Patch0009 corrects the predicate, checks transport/firmware status,
requires a closed sensor, and refreshes cached intrinsics/extrinsics from actual
firmware reads. Patch0010 rejects truncated/invalid wheel configuration and
non-finite velocity, and returns USB transport failures. The firmware does not
acknowledge wheel configuration, so a successful API call proves transport
only. Existing public APIs and ABI remain intact.

Run two repetitions of each arm on the same actual Nano/T265: raw-only and the
same raw plus real `/odom.twist.linear` velocities. Load identical wheel
configuration for both arms and suppress map preservation, mapping,
relocalization, pose jumping and dynamic calibration during each comparison.
Do not load recorded maps. Check raw echo hashes/counts and common timestamps;
all returned pose frames must be newly produced by physical firmware.

The first completed comparison lacked inter-arm resets and raw-after-wheel
also changed, leaving firmware history/carryover confounded. With distinct
human approval, restore original calibration/options and reset between arms,
check fresh device identity/original calibration, then reapply source settings.
There are three inter-arm resets and one final reset in a complete four-arm
trial. Option parents must be enabled first/disabled last; the experiment reuses
the same public ordered option/rollback helpers as SDKSource. Unavailable
dependent getters after mapping is disabled are reported as unavailable.

The wheel API has no timestamp argument: firmware stamps packets on receipt.
Pace the 20Hz encoder samples against raw echo time and report scheduling and
USB-call timing. This is an approximation with an explicit timing limitation,
not proof of exact original firmware clock synchronization. All-zero source
wheel covariance is unknown; the positive variance is the declared SDK example
value, not a measured covariance.

Compare new trajectories with independent mocap using SE(3) ATE without scale
fitting and one-second translational/rotational RPE. Also compare first-pose
aligned raw-versus-wheel differences against within-arm repeats. The
predeclared effect gate is each paired difference greater than
`max(1mm, 3 * maximum within-arm repeat difference)`. With two repetitions this
is a pilot heuristic, not a significance test. Detecting firmware response and
improving ground-truth accuracy are separate conclusions.

Completed real-encoder trials at two documented weights produced exact raw
echoes/new firmware poses and independent GT metrics, but did not pass that
effect gate. Keep this result. A separate synthetic zero-velocity control uses
original encoder timestamps solely to probe response; it must never appear as
actual encoder fusion success. Its large but variable pose differences also
failed the same conservative repeat gate. Do not tune the gate after outcomes.

Intermittent raw failures and a timeout remain preserved. First observed counter
and timestamp anomalies are now distinguished, callback measurement state is
locked, and private native logs/stage progress/stalled-call stacks are bounded.
The final control passed capture/recovery; that does not demonstrate the cause
or long-run elimination of earlier failures.

Bound the remote experiment to120s/1GiB, with an inner capture timeout leaving
time for restoration, fresh live capture and independent calibration readback.
Only one process owns the camera; use the existing board identity and shared
locks. Keep images, source-derived bags, device calibration and trajectories
private. Publish code, provenance and aggregate measurements only.

[Current evidence and limits](../reports/openloris-wheel-pilot.md).
