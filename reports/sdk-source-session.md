# SDKSource session ownership repair

Actual existing synthetic SDK bag first entry12frames, same-instance reuse0
without exception. New unit guards2FAIL before repair are retained.
The wrapper now rejects repeated/nested/closed entry before context creation
and requests a fresh SDKSource for the next session. Close stays idempotent;
old values/counters remain owned. Native cleanup order and SDK/TM2 code unchanged.

After:two guards PASS; actual SDK active rejection preserves original owners,
closed entry rejected, three fresh sessions each12frames with identical
calibration and released owners. Core86tests/0skips PASS; software check0.483s
under30s/1GiB. Final ROS90tests/0skips PASS under2GiB Lead ceiling; original1GiB
allocation failure retained. No new live/Nano/calibration/reset/root claim.

Private commands/before failures:private/core-audit/source-entry-20261003.
[Source/bag hashes](sdk-source-session.json),
[decision](../docs/adr-016-sdk-source-session-entry.md).
