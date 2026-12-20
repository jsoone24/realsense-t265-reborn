# Hardware-free preflight

From the repository root run `python3 -B scripts/doctor.py --json`. This inventories environment hints. It cannot establish that a T265 streams, a CUDA kernel runs or a viewer displays frames. Inspect any output before sharing. Continue with the [CPU example](../README.md#try-the-cpu-pipeline). Only use the optional [hardware recipes](reproduce.md) on systems you control.

For an optional Linux USB setup, preview the two owner-only rules with `bash scripts/install_t265_rules.sh --print "$(id -un)"` as a regular user. Inspect the numeric owner and device IDs. The checked-in template cannot be installed directly. Only an authorized administrator should use the separate `--install USER` operation. It changes system rules, reloads udev and triggers both T265 USB identities. Existing different rules require manual review.
