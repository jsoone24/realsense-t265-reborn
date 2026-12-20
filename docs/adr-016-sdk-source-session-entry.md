# ADR-016: one SDKSource session per instance

2026-10-03. Accepted after an actual SDK software-bag failure.

The wrapper retained stop_event/finished/queues/timing/counters after close but
__enter__ created another context/device. Existing synthetic bag first entry
produced12frames, same-instance reuse silently0. Nested entry could also replace
owner attributes while callbacks belonged to the first session.

A short locked entry flag rejects repeated/nested/closed entry before native
context creation. A failed attempt consumes the instance. Create another
SDKSource for a new session; old owned values/calibration/counters remain
inspectable. Close remains idempotent and its stop/close/notification/options/
owner-release order is unchanged. The entry mutex is not held during SDK calls
or callback dispatch. Native sensor start/stop APIs are unchanged.

Implicitly resetting stale queues/timing/epoch/state would discard provenance
and make failed/nested ownership ambiguous. This source wrapper is deliberately
one session; it is not a new firmware/SDK lifecycle implementation.

Before:software bag12→0 and2unit guards FAIL. After:2guards PASS; actual SDK
active/closed entry rejection and three fresh12-frame sessions PASS, owners
released/calibration identical. Core86tests PASS. Integrated ROS90tests/0skips
PASS under2GiB/30s Lead address-space ceiling; original1GiB allocation failure
retained. WSL/software only; no new live/Nano/calibration/reset/root validation.

[Evidence](../reports/sdk-source-session.md).
