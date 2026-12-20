# ADR013 - Native notification callback lifecycle under Python

Date2026-10-03. Corrected camera-free reproductions of replacing and deleting a
software sensor with queued Python notifications timed out124: native dispatcher
stop/join can wait for a callback that needs the GIL while the caller owns it.
Initial schedule-dependent passes, an immediate weak-reference assertion failure,
post-clear enqueue timeouts and nondiagnostic GDB runs are retained. They do not
establish the exact cause of the earlier physical inter-arm teardown hang.

Python patch0004 releases the GIL for notification setter and software enqueue,
and adds clear_notifications_callback(), which replaces the Python callback
with a native no-op. SDKSource and loopback clear notifications after stop/close
before destruction/reset. Do not use an empty Python lambda as clearing: it
still needs the GIL. Public C/C++ ABI and firmware protocol are unchanged.
Older external Python modules without this helper keep the weak-callback
fallback and are not promised this native lifecycle repair.

A controlled entered/release-event fixture exercises active and queued callback
replacement/clearing, post-clear delivery, registration again and old callback
release after owner teardown. Three fresh WSL processes passed; current staged
bindings and actual Nano synthetic SDK regression passed. Physical final
release/reset/live recovery passed in the subsequent long raw-only arm. These
are narrow lifetime/cleanup observations, not an indefinite stability claim.
Private evidence: diagnostics/notification-release; nano-sdk/20261003T051420Z
and20261003T055214Z. Raw native logs/device identifiers remain private.


Long-series trial28 later stalled specifically at final native device release,
after calibration/options restoration and normal reset. The70s inner timer
terminated it137; saved independent5s live and factory readback both passed.
The notification repair therefore does not establish complete native teardown
reliability. Python device-destruction/GIL and native reset/USB cleanup remain
candidates; no native C++ stalled stack proves either. Keep the failure and do
not select its raw/wheel measurements into a completed comparison.

Post-cohort update: a controlled physical pending-frame/device-GIL mechanism
is now native-stack-proved and repaired with explicit GIL-yielded owner release.
It does not prove trial28's exact historical cause. Synthetic notification input
strings also needed ownership. [ADR014](adr-014-native-owned-handle-release.md).
