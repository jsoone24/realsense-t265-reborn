# Original Nano direct T265 validation

Measured2026-10-02, after the user moved T265 from the desktop to Nano USB-A.
Existing user permissions allowed access. Normal SDK initialization changed the
boot identity at480Mbps into runtime8087:0b37 at5000Mbps. No root, udev, OS/BSP,
power setting or permanent firmware change was used.

ARM64 SDK2.50.0 completed three five-second cycles. Each eye produced148/149/149
frames, gyro997/997/998, accel320/320/319 and pose892/899/900. Every observed gap,
reordering and nonfinite count was zero; all stops/closes succeeded. Image cadence
was about29.92fps. This is collection rate, not depth processing speed.

The common Python API collected60pose-aligned pairs, skipping15initial pairs
before alignment. Queue drops0, callback maximum2.82ms, owned images81,408,000B.
After closing the sensor, Nano wrote a47,487,941B neutral record and processed it.

| CPU processing |424×400 edge |212×200 edge |
|---|---:|---:|
| Frames |60 |60 |
| Median including resize |242.59ms |66.85ms |
| Processing p95, excluding resize |244.84ms |67.40ms |
| Mean valid depth fraction |0.23561 |0.39072 |
| Integrated frames |60 |60 |
| Occupied cells exported |921 |1802 |

Both use CPU SGBM, native CPU geometry and OctoMap. Smaller images ran about3.63x
faster in this scene, while map/validity changed. Higher validity or more occupied
cells do not establish better depth or preserved accuracy. The small variant is
about15processed frames/s, not30fps. Process high-water RSS across all variants
reached161,508KiB; it is not a per-profile RAM reduction. Capture and processing
were sequential. WSL/Nano factory-calibration values differed by at most4.66e-10;
this serialization/numerical comparison is not a calibration-accuracy measurement.

The fixed policy tried7of30pairs, each taking about17.1–17.8ms. All seven returned
UNAVAILABLE for insufficient tracked features; the conservative gate integrated
23frames. These were not seven detected pose errors. Textured, independently
grounded sequences are needed to assess benefit.

The first combined session exited139 after producing results; the next exited134
in system-Python postflight. Both remain FAIL_REAL_HW. Investigation reproduced a
separate SDK callback ownership leak on WSL and fixed it. The final run separates
Python environments and releases native owners explicitly. Application and full
session exited0, with the camera still accessible. The initial139's exact cause
is unproven. [Lifecycle analysis](../docs/adr-006-sdk-callback-lifetime.md).

This uses isolated Noble libraries on stock Nano kernel/BSP, not whole-system
Ubuntu24.04 boot or stereo GPU acceleration. Recordings/maps remain in Nano private
scratch; only numerical metadata was retrieved. [Exact hashes/results](nano-live.json).
