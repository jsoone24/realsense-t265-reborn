# Temporary T265 USB/IP diagnostic

This patch applies to usbipd-win v5.3.0, commit
`aa3db8b82c4cb5071fd31bc54211606c70886912` (accessed 2026-10-02).
The affected upstream files retain their **GPL-3.0-only** notices; this is not a
license selection for the rest of realsense-t265-reborn. The local source clone,
Microsoft runtime, driver files, binaries and raw logs remain ignored.

The hypothesis is that the unconditional `IOCTL_USB_HUB_CYCLE_PORT` in
`RestartingDevice.Dispose()` destroys the T265 RAM runtime during Windows-to-WSL
handoff. This is a hypothesis until the controlled live comparison succeeds.

Only when `REBORN_T265_SKIP_PORT_CYCLE=1` is set in the diagnostic process, the
runtime T265 identity `8087:0b37` skips the port-cycle call. The existing
Configuration Manager remove/setup sequence remains. The boot identity does not
skip the call. Other diagnostics restrict exported devices to the two T265 IDs,
require an explicit listen/client IP, and stop after at most 600 seconds or when
a private stop file appears. This is not a production daemon installation.

Build was performed from WSL with SHA512-verified Microsoft .NET SDK9.0.305,
using managed self-contained Windows x64 output rather than NativeAOT. The
baseline setting must be used to distinguish port-cycle behavior from differences
in the diagnostic host itself. An actual no-cycle failure does not prove that
port cycling is unrelated, because the preceding device removal still remains.

```bash
# Use the local SDK path and project-local DOTNET_CLI_HOME / NUGET_PACKAGES.
# After restoring the repository's local dotnet tool manifest:
dotnet publish .deps/src/usbipd-win-5.3.0/Usbipd/Usbipd.csproj \
  --configuration Release --runtime win-x64 --self-contained true \
  -p:PublishAot=false -p:PublishTrimmed=false -p:TreatWarningsAsErrors=false \
  --output build/usbipd-diagnostic

# Hash manifest preparation is part of the reviewed build evidence.
python3 -B scripts/run_usbipd_diagnostic.py --mode no-port-cycle --seconds 600
# Only after explicit service/firewall approval:
python3 -B scripts/run_usbipd_diagnostic.py --run --mode no-port-cycle --seconds 600
```

The launcher checks build hashes, current WSL addresses and absence of attached
USB/IP devices. The elevated wrapper rechecks these preconditions, temporarily
stops the installed usbipd service, adds one program/address/port-restricted
firewall rule, runs the diagnostic process, removes that rule and restores the
original service. The installed executable, driver, startup configuration and
WSL kernel are not replaced. Completion and restoration require inspection of
`private/usbipd-diagnostic/RUN/session.json`; preparation is not a successful test.

Actual result: the skip-cycle trace was observed, but runtime attachment still
failed in `VBoxUsb.ClaimDeviceOnce` and the T265 returned to boot mode. See
`reports/usb-port-cycle-diagnostic.json`. Do not deploy this diagnostic as a fix.
The Configuration Manager device removal remains a candidate cause.

Windows testing also required a Windows process working directory (the WSL UNC
cwd caused the .NET host to treat `server` as an application name). SetupAPI
rejected the local clone's UNC INF path. `DriverDetails` therefore reads the
already-installed official INF after the wrapper verifies its SHA256 matches
the pinned copy. It does not install that INF. Both the original service and
firewall rule cleanup were observed at each test end.
