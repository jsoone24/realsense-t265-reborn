# Actual same-host calibrated ROS replay delivery

2026-10-03. Baseprivate-revision-55.
PASS_LOCALHOST_CALIBRATED_DDS, first trial, retries0. Domain221 reserved for this
worker; LOCALHOST discovery/no static peers/FastDDS; no live device input.

Subscriber started first; existing sender ran neutral3-frame recording with
--frames3 --wait-subscribers5. Actual receipt: depth3,CameraInfo3,metadata3,/clock3.
Every98,304-byte32FC1 depth image matches the independently computed expected
frame byte-for-byte, including invalid NaN payload. CameraInfo whole-message
equality covers header,size,K,D,R,P,ROI/binning. Metadata equality covers source
calibration/projection hash, original sensor clock/time, declared mapping,
rectification matrix and absent robot TF/covariance. Relative Clock stamps
0,33333333,66666667ns match corresponding frames; message ordering retained.

Actual backend opencv-sgbm-cpu/native-depth-cpu. Probe 1.439501s,
senderexit0, receiverexit0. Limits: experiment45s, outertimeout60s,
AS2GiB per process,1compute worker,evidence16MiB; receipt-to-return deadline300s.
Sender ended/reaped normally, no TERM/KILL; subscriber node destroyed and
context shutdown verified. No unrelated processes/services were touched.
Final evidence 4,329B.

Input manifest SHA256 059575c4d6588e4980d3d30b3a574ab9e6a23f15f9b5c9e70f85d2e2539611c9.
ROS source SHA256 740e3e905b22a922ef3f031d5e75e0482266409ce7ad294e02ec7f77d0236f43.
Sender source SHA256 611c096d5657c0e16b90817725279047765ea8ef59d1ee930d5ac279e47ed32d.
Result SHA256 cebee0a2d7ad93f3fb2746cce9cb1b8c6588cbfc93acba94a2c67f0b9662da69.
Raw private result/log and exact command/source/per-frame hashes are indexed
by reports/ros-calibrated-dds.json. Original3-frame input, calibrated sender,
core/SDK/hardware and previous reports remained immutable.

This closes the new sender branch's same-host DDS content/cleanup coverage.
FastDDS can use intra-host shared memory; no packet-route capture or LAN
qualification is claimed. This is not a latency benchmark, live hardware-clock
synchronization, robot TF, native Ubuntu/Nano or depth/tracking-accuracy result.
No download, root/OS/service/global environment, camera/Nano/SSH or remote
Git/main operation occurred. Lead review/integration remains separate.

Lead budget reconciliation: this300s task returned/committed after335s
(14:36:20→14:41:55UTC), an OVERrun of35s. Functional1.4395s trial PASS does not
make the whole task budget PASS. Worker stopped further work; original snapshot
is retained at commitprivate-revision-53. Lead verified
source/input/result hashes before import. See [required audit](v01-required-audit.md).

The compute worker limit applies to OpenCV/BLAS/OMP; ROS/FastDDS runtime threads are separate.
