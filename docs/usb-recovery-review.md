# USB recovery review — 2026-10-02

The user requested another approval prompt and a path requiring fewer physical
actions. Core development remains in WSL. This review identifies a Windows
reference measurement as the next discriminator, not as restored WSL support.

## New direct evidence

- Installed usbipd is5.3.0, commit aa3db8b82c4cb5071fd31bc54211606c70886912.
  Its CLI supports auto-attach, but automation of retries is not a reset fix.
- Windows SetupAPI recorded the previous approved force-bind at10:46:28 KST.
  Installing the NULL driver removed/restarted the runtime device. The following
  VBoxUSB installation marked a **non-present** T265 for reinstall. Both SetupAPI
  calls returned success. Therefore the earlier process exit0 did not prove a
  working forced driver on the present runtime device.
- Current narrow PnP inspection reports boot03e7:2150 present, WinUSB,
  problem code0, no device upper/lower filters. The absent8087:0b37 runtime node
  still records WinUSB. This does not rule out hub/host-controller behavior.
- The ordinary Windows process exit-code control returned37 as requested.
  No evidence currently supports blaming the original wrapper for a false0.
- WSL-launched PowerShell inherited PATHEXT=.CPL, causing native pipeline calls
  to be interpreted as document launches. Direct subprocess invocation avoided
  it; no global environment setting was changed. Diagnostic encoding errors
  are not T265 failures.

Raw evidence stays in private/diagnostics/t265-setupapi-sections.txt,
usb-recovery-pnp-review.json, windows-process-exit-review.json and
usbipd-help-review.json. Source snapshots/hashes are in
private/research/usbipd-review/.

## Source interpretation and alternatives

[usbipd5.3.0 DriverTools](https://github.com/dorssel/usbipd-win/blob/aa3db8b82c4cb5071fd31bc54211606c70886912/Usbipd/DriverTools.cs)
installs a NULL driver, waits500ms, then selects VBoxUSB. The
[attach path](https://github.com/dorssel/usbipd-win/blob/aa3db8b82c4cb5071fd31bc54211606c70886912/Usbipd/ConnectedClient.cs)
also restarts the device before claiming it. Together with SetupAPI, this supports
a disappearance during driver switching; it does not prove the exact electrical,
hub, firmware or OS cause. Repeating the same force command is not a new experiment.

The maintainer describes soft unplug/replug incompatibilities in
[issue448](https://github.com/dorssel/usbipd-win/issues/448), and says forced binding
can require reboot in [issue1144](https://github.com/dorssel/usbipd-win/issues/1144).
That is a possible later controlled experiment, not proof that reboot will fix
this T265. The4.4.0 IsForced reporting bug in
[issue1160](https://github.com/dorssel/usbipd-win/issues/1160) was fixed in4.4.1;
it does not explain the present5.3.0 PnP findings.

Normal bind is persistent and later attach does not need elevation according to
[Microsoft's WSL USB guide](https://learn.microsoft.com/en-us/windows/wsl/connect-usb).
Existing approved bind/attach operations can be orchestrated without asking the
user to type commands. Persistent AutoBind policy, scheduled tasks, open network
services and a new driver installation are unnecessary for the proposed test.
Physical cable movement and a genuine UAC prompt cannot be performed by a script
on the user's behalf. No approval mechanism will be bypassed.

## Prepared reference probe

Official pyrealsense2 2.50.0.3812 and embedded Python3.9.13 were extracted only to
.deps/windows-diagnostic:32,780,801 compressed bytes,88,352,105 extracted bytes.
The wheel SHA matches PyPI metadata. The Python ZIP matches the publisher's MD5;
the observed SHA is pinned separately. Python executable/DLL Authenticode both
validate as Python Software Foundation. The legacy interpreter is isolated for
this version-matched diagnostic and is not the modern product Python path.

Camera-free import/version/type construction passed on actual Windows:
private/windows-reference/20261002T035200Z/result.json. No context or device query
was used. Initial missing executable permission and __version__ API mismatch
were corrected before the live approval request.

```bash
python3 -B scripts/fetch_dependencies.py --manifest dependencies-windows-diagnostic.lock.json --extract
chmod u+x .deps/windows-diagnostic/python/python.exe
python3 -B scripts/run_windows_diagnostic.py  # no camera access
# Only after the requested Windows reference scope is approved:
python3 -B scripts/run_windows_diagnostic.py --run --seconds 10
python3 -B scripts/run_windows_diagnostic.py --run --record --seconds 5
```

The launcher uses the same private collector lock as WSL collection and rejects
an already-forwarded or ambiguous camera. The live test records counts/timestamps,
finite pose/IMU fields and cleanup outcomes for the five original streams.
It has a55s in-process watchdog and70s outer deadline. The optional bag stops
after five seconds or a256MiB threshold; buffered finalization may exceed that
threshold slightly. Sensor data, SDK logs and identifiers stay in ignored private/.
No OS installation, driver mutation, persistent firmware write or reboot is
performed. A Windows pass is only a reference measurement. WSL live access and
original feature parity still require their own verification.

## Approved execution and outcome

The user approved the Windows diagnostic and private recording. All five actual
streams passed the10s presence/ordering/finite-field/cleanup probe. A real SDK bag
then replayed in WSL C++/Python and through depth/mapping; unmodified2.58.4 also
replayed all five streams once. None of these is WSL live USB support.

The SDK bag path lost pose/IMU sequences during acquisition. A bounded RAM-copy
comparison had zero observed gaps, then wrote203,520,000 image bytes after stopping
the sensors. The raw events were imported with hashes into the public neutral API.
Commands for the diagnostic alternative, under the same explicit short-recording scope:

```bash
python3 -B scripts/run_windows_diagnostic.py --run --buffered-record --seconds 5 --sdk-log-level warning
scripts/python_legacy.sh examples/import_buffered.py --source private/windows-reference/RUN --output private/neutral-RUN
```

See reports/windows-reference.json and ADR-004 for measurements and the separate
SDK repeated-playback repair. The user could not confirm the60s Viewer window;
window creation/exit must not be reported as visual confirmation.

## Direct WSL recovery follow-up

The user visually confirmed both fisheye images and pose/trajectory from the
original Viewer's actual five-second recording. Live USB is still separate.
The displayed missing-udev warning checks only two upstream filenames. The
installed T265-only owner/mode rule has a different name and matches the approved
content; actual node access will be measured after attachment. Installing broad
RealSense rules is not justified by the warning alone.

The installed source's [RestartingDevice implementation](https://github.com/dorssel/usbipd-win/blob/aa3db8b82c4cb5071fd31bc54211606c70886912/Usbipd/RestartingDevice.cs)
always cycles the port after Configuration Manager removal, including forced
bind attachment. The current upstream source retains that cycle (checked
2026-10-02). The focused diagnostic patch in patches/usbipd leaves the remove/setup
sequence intact and selectively omits only the runtime T265 port cycle.

Local build and CLI version checks passed. Service/firewall changes require the
separately requested approval; successful compilation does not resolve USB. The
existing service's firewall rule matches its installed executable, so the local
diagnostic needs its own temporary rule restricted to its executable, TCP3240
and the two endpoints of the current WSL virtual network.

The live diagnostic **failed**: boot attachment succeeded, the corrected opt-in
chunk transfer sent all9,323,648 bytes, and the runtime log recorded skipped port
cycle. Nevertheless, claim failed with FileNotFoundException and the device
returned to boot identity. Thus, that single call is not a sufficient fix. The
first launcher used a misspelled chunking variable; its failed full-image attempts
are retained separately and are not the controlled result.

## Driver-preserving transport candidate

The next candidate keeps the existing WinUSB driver. A bounded Windows libusb
worker handles raw USB requests; WSL talks USB/IP to it through local stdio pipes
and a loopback-only listener. The SDK and Viewer remain WSL processes. No Windows
SDK frame bridge, Windows listener, service change or firewall rule is required.

Actual boot and runtime descriptor reads passed with libusb1 3.4.0's Windows
wheel (141,212 bytes, SHA256
`b7dcc1f324a895af6aac708bc5513a17373f97349cc2ab8a277519c788bd18ca`).
The wheel was selected from official PyPI metadata and extracted locally only.
Actual runtime USB/IP DEVLIST, IMPORT and18-byte control-read over stdio passed;
both workers closed with exit0. The physical runtime exposes four bulk and two
interrupt endpoints.

[jwise/pyusbip](https://github.com/jwise/pyusbip/tree/439c49414808cccd6a29f458fe0ab92b00917ec8)
was reviewed but not executed or copied into the product. Its source has missing
UNLINK transmission, wrong errno/status mapping, no Windows event loop and a
SuperSpeed-to-high-speed workaround. These conflict with the needs here. The
small protocol implementation follows the [Linux wire specification](https://docs.kernel.org/usb/usbip_protocol.html)
and separates framing/resource ownership from the Windows libusb backend.
Nine tests cover cancellation races, bounded lengths/queue, control packets,
server header fields, partial disconnect and libusb-to-Linux speed enum mapping.
The first approved180s kernel trial registered runtime8087:0b37 on a WSL
SuperSpeed virtual port. Thirteen descriptor/control requests completed without
rejections or event-loop errors. The worker exited0 and the virtual port was empty
after the deadline; the explicit detach check returned Already detached.
Streaming and live Viewer were **NOT_TESTED** before that deadline. Kernel
enumeration is not a streaming result. Evidence:
private/winusb-transport/wsl-live-trial-1/.

The bounded orchestrator below connects, verifies actual user access to the USB
node, runs three five-second WSL stream cycles, opens the original Viewer only
after a successful probe, and detaches in its cleanup path. Running it needs
explicit approval for its root attach/detach and duration. It changes no Windows
driver, service or firewall rule. A stop file in the session directory stops the
transport. Viewer image/pose visibility requires human confirmation.

```bash
python3 -B scripts/fetch_dependencies.py --manifest dependencies-windows-usbip.lock.json --offline
python3 -B scripts/run_wsl_live_trial.py --session private/winusb-transport/NEW_SESSION
# Only within an approved root attach/detach and duration scope:
python3 -B scripts/run_wsl_live_trial.py --run --seconds 180 --session private/winusb-transport/NEW_SESSION
```

The first diagnostic reused the embedded reference interpreter. The transport
now has its own official Python3.14.8 local ZIP, pinned separately in
dependencies-windows-usbip.lock.json; actual three-cycle regression passed. The
old3.9 runtime remains limited to the separate historical Windows SDK probe.
The Windows library wheel carries LGPL-2.1-or-later notices; no wheel, interpreter,
sensor recording or vendor runtime image is committed.

## Live recovery result

Three five-second WSL cycles passed after TCP_NODELAY and one SDK volatile runtime
restart: each eye150frames per cycle, all five streams with zero observed sequence
gaps/reordering/nonfinite values, normal stop/close. The user confirmed continuous
live images and pose in the original Viewer with both earlier warnings absent.
The180s supervisor closed the Viewer and detached its virtual port; Windows
workers exited0. During the session5,226,636,719 raw protocol bytes passed from
the host. Those bytes were not saved as image recordings.

The failed states and the separate Windows video-failure/recovery comparison
remain in the report. This establishes bounded WSL operation, not long stability
or every original feature. See ADR-005 and reports/wsl-winusb-transport.json.
