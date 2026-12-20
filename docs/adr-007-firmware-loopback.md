# ADR007 — Restore raw-input firmware loopback

Date: 2026-10-02. Decision: implement the missing host forwarding inside the
isolated v2.50.0 compatibility backend, keeping the public `rs2::tm2` API.

The v2.50.0 `tm2_sensor::pass_frames_to_fw` body was entirely commented out.
Enabling its loopback API therefore did not forward recorded samples to the
tracker. Ordinary SDK bag playback works independently and cannot verify this
feature. We compared the [v2.50.0 source](https://raw.githubusercontent.com/realsenseai/librealsense/v2.50.0/src/tm2/tm-device.cpp)
with the [v2.25.0 forwarding implementation](https://raw.githubusercontent.com/realsenseai/librealsense/v2.25.0/src/tm2/tm-device.cpp)
and its [libtm SendFrame implementation](https://raw.githubusercontent.com/realsenseai/librealsense/v2.25.0/third-party/libtm/libtm/src/Device.cpp).
These primary sources were inspected on 2026-10-02.

Patch0008 separates bounded little-endian DEV_SAMPLE encoding from USB access.
It forwards tightly packed Y8 fisheye and float32 gyro/accel samples, validates
profiles against the physical device, and requires both cameras and both IMUs.
Recorded pose is excluded: firmware must produce its own pose. Packet length,
counter width, finite values and timestamp domains are checked before transfer.
Transfer/encoding failures raise hardware-error notifications. The original
libtm video metadata length includes pixel bytes despite the protocol comment;
we preserve the implementation's wire format and test independent literal
golden packets. This is a host repair, with no firmware replacement, calibration
write or EEPROM command.

The first hardware trial exposed a second defect: feeding GLOBAL_TIME host
timestamps directly into firmware produced approximately twice the host epoch
in returned pose, and live pose did not recover afterward. Raw-image checksum
agreement alone was insufficient. A shared timeline now anchors all recorded
streams to DEV_GET_TIME at each start, preserving their relative offsets and
using a monotonic elapsed clock for arrival times. Mixed timestamp domains are
rejected. The corrected trial followed one explicitly approved normal SDK
volatile runtime reset to clear the state left by the failed trial.

The actual original Nano passed local recording → host reference → firmware
loopback → live recovery. Each firmware image count, byte count and FNV1a64
checksum matched the reference; raw IMU counts matched and 891 new pose frames
were produced. Recovery received all five live streams, including 906 pose
frames, with clean shutdown. [Measured evidence](../reports/nano-firmware-loopback.md)
includes failed attempts and limits. The checksum is an agreement check, not a
cryptographic proof or pose-accuracy measurement.

WSL host/Viewer builds, five CTests, codec ASan/UBSan, Python38 tests, actual bag
replay and SDK Python replay passed. The ARM64 build and actual Nano packet,
C++/Python SDK tests passed. Physical WSL firmware-loopback execution is
NOT_TESTED because the camera is currently on Nano. Only full five-stream,
same-camera bags were tested; arbitrary external bags, missing input streams,
long playback and deterministic pose equivalence remain unverified. Cleanup
disables loopback after stopping/closing sensors and then checks live recovery.
