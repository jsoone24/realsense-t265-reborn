# ADR-005: preserve WinUSB while the WSL SDK owns collection

Date: 2026-10-02. Status: experimental implementation, bounded live stream check passed.

## Evidence and decision

The installed usbipd-win5.3.0 runtime attachment path removes/restarts the device
and switches its driver. T265 repeatedly disappeared into boot identity during
that transition. A source-pinned diagnostic skipping only the explicit port-cycle
call still failed. The exact firmware/Configuration Manager interaction remains
unproven; more identical attach attempts do not establish a fix.

Keep Windows' existing WinUSB driver and forward raw USB control, bulk and
interrupt requests to WSL's vhci through USB/IP. Windows uses libusb async I/O and
stdio pipes; the only listener is WSL127.0.0.1:3241. The actual SDK, application
callbacks, processing and original Viewer remain WSL processes. This requires a
small physical-host helper, not Windows-native core development or a Windows SDK
frame source. ISO and arbitrary devices are rejected.

The reviewed pyusbip implementation has incompatible cancellation, speed mapping
and Windows event-loop behavior. The protocol and backend are separate, small
modules following the Linux wire specification. Nine protocol regressions cover
framing, unlink races, partial disconnect, overflow and resource bounds.

## Measurements and failure recovery

The first WSL live observation received all five streams but lost roughly half
the video/IMU sequences and reordered pose timestamps. Bulk completion intervals
clustered around46–49ms. Disabling TCP Nagle batching restored pose/gyro/accel to
approximately200/200/64Hz without observed gaps. Fisheye subsequently failed under
both the bridge and the independent official Windows SDK. One SDK volatile runtime
reset recovered it; this was not a calibration reset or permanent firmware flash.

The recovered TCP_NODELAY run passed three five-second WSL cycles: each image
stream150frames per cycle, every stream sequence gaps0, reordering0, nonfinite0,
and all three stops/closes succeeded. See reports/wsl-winusb-transport.json for
counts, rates, raw-measurement hash and exact source hashes. Because the camera
state also needed recovery, do not present the image result as a reset-free A/B.

The original Viewer falsely warned about missing udev rules because it only
recognized two filenames. Patch0007 verifies actual read/write access to every
enumerated T265's USB node before accepting a custom filename. Unknown/inaccessible
nodes, playback and other enumerated devices retain upstream checking. This does
not install broad rules or change USB node permissions.

## Limits and operation

Root kernel attach/detach, duration and device exclusivity follow the user's
approval. The supervisor and worker have deadlines; a session stop file ends the
transport. The detach helper identifies only its recorded virtual port. No
service, Windows firewall, driver installation, task scheduler or remote listener
is enabled. Recordings/logs/identifiers remain in ignored private storage.

Current results do not prove uninterrupted long capture, cold boot automation,
all original T265 functions, camera accuracy or Nano live compatibility.

The initial temporary Python3.9 helper was replaced with official embedded
CPython3.14.8 (12,601,679 bytes), pinned by SHA256 in
dependencies-windows-usbip.lock.json. The executable and DLL Authenticode signatures
were valid PSF signatures. The new interpreter passed the actual descriptor probe
and three five-second WSL cycles:150 images per eye in every cycle, all stream
gaps/reordering/nonfinite counts0, clean detach and worker exit0. No system Python
installation or PATH change was made. The separate historical Windows SDK reference
still uses its compatible diagnostic-only3.9 interpreter. Library notices are
pinned in the dependency manifest. See the [current license scope](../THIRD_PARTY_NOTICES.md).
