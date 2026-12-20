# ADR 001: isolated, patched T265 baseline

Date: 2026-10-02. Scope: Ubuntu 24.04 WSL x86_64. Status: baseline build tested;
USB streaming still blocked. This decision does not finish modern SDK support.

Use v2.50.0 (`c94410a420b74e5fb6a414bd12215c05ddd82b69`) in a private source,
build and install prefix. Preserve TM2 and vendor firmware 0.2.0.951. Keep the
existing Viewer and all public SDK declarations. No firmware is checked in.

Observed issues and narrow repairs:

1. Upstream network detection silently disables TM2 offline. An explicit
   local firmware cache now bypasses only the connectivity probe, retaining
   the upstream expected firmware hashes.
2. GCC 13 compilation with update checks disabled exposed a missing cstdint
   include in the HTTP helper. Add the header; retain its implementation.
3. Three programs crashed during SDK initialization inside the sandbox;
   enumeration and a synthetic recording test worked outside it. Source
   inspection found failed libusb initialization continuing into enumeration,
   and negative list counts assigned to size_t. Throw on these two failures,
   cleaning up a successfully initialized context. Inject failures in tests.
   The sandbox itself prohibits ptrace, so the exact sandbox crash stack is
   unobserved; the unsafe source paths and injected failures are separate evidence.
4. An opt-in `T265_REBORN_CONFIG_FILE` keeps Viewer settings in private/ without
   redirecting HOME or changing the normal upstream default for other users.
5. Synthetic software motion/pose streams omitted extrinsics registration before
   callbacks, unlike video. Register them as well; a5stream recorder/playback
   regression and Python calibration/alignment checks now pass.

An additional experimental patch splits the unchanged official boot image into
64KiB transfers only when `T265_REBORN_CHUNKED_BOOT` is present. Its upload
succeeded where the single bulk URB failed, but WSL runtime attachment remains
blocked. It is opt-in and is not a general USB fix or a firmware replacement.

An earlier ccache failure was a build-environment issue: disable ccache instead
of writing to a user-wide cache. Build logs preserve the failed attempts.

`scripts/stage_legacy.py` stages only the selected tested binaries and public
headers. It is a local runtime prefix, not a complete upstream development
package export. `scripts/run_legacy.sh` selects its library directory explicitly.
Do not combine different librealsense ABIs in one process.

Validation: build/CLI, restricted initialization, SDK synthetic .bag roundtrip,
live streams, and GUI display are tracked separately in STATUS.md. No SDK
source-level repair is called a hardware test.
