> Historical report. For current terms, see the [license scope](../THIRD_PARTY_NOTICES.md).

# Current payload independent fresh-build qualification

2026-10-04 KST. Fixed source private-revision-52;
SOURCE_DATE_EPOCH1791030039. PASS_SAME_HOST_INDEPENDENT_CURRENT_BUILD.

Worker and Lead independently ran unchanged scripts/package_platform.py in two
distinct fresh build/stage/extract directories. Same measured source hashes,
CMake flags,CPython3.12/x86_64 ABI,architecture,epoch,resolved ELF dependency
hashes and control bytes all match. This is not only repacking one stage.
Fresh builds,CTest,extraction and actual -I -S Python/C++ consumers PASS on both.

Full.deb SHA256 354154ed750f4737d59fc6667df116021fca0ecf2ca20c2672df9c06d8f543de, 123,732B.
Native SHA256 35a8b28445e0d7664eb78a821a4e8370be49869827225bd1c67256b6e720f21a. All21 extracted payload hashes match exactly;
both manifest SHA256 39d615de79253b4d7ba9a8ca13d0da91c35a7db05498474ccedef8539fb86196.
Packaged SDKSource hash72f5fd49849efc66775188b022d0d1390251128c505f7e14fe278ca8a8f37ac0,
ROS hash740e3e905b22a922ef3f031d5e75e0482266409ce7ad294e02ec7f77d0236f43.
All20 packaging input source hashes are checked against actual current files.

Worker11.749862s / Lead11.378602s. Worker output3,563,386B.
Existing per-run420s/build240s/2GiB AS per child/2buildworkers/256MiB output
limits remain unchanged; no new download/source or shared-cache mutation.
NumPy1.26.4/OpenCV4.10.0 external dependency provider remains the existing
read-only project venv. Fresh t265 package/native/depth/mapping imports come
only from extracted prefix; no editable .pth,SDK module or library is loaded.
Three2m synthetic depth/Recorder replay frames and44 occupied OctoMap cells,
plus extracted C++ find_package consumer PASS. These are functional consumers,
not camera support or performance/accuracy improvement.

Historical package cc81fdae... under recorded HEADprivate-revision-57 differs only in
provenance.source_head; actual packaging source/native and20 other payloads
already match current. Classified DIFFERENT_PROVENANCE_INPUT, not a same-input
reproducibility failure. The original literal strict-byte mismatch is preserved.
Its measured SDK/ROS files already differed from that HEAD's Git blobs, so
source_head alone must not be treated as the full working-tree snapshot.
No artifact/source/provenance normalization or retry converted that mismatch
to equality. The two new fixed-c122 builds provide the qualified result.

Full commands, source/dependency/input/result/payload hashes, per-step exits and
comparison evidence are in reports/platform-current-repro.json. Worker evidence
private/package-current-2; Lead evidence
private/integration/current-package-repro-20261004/package-lead.
600s receipt-to-return budget includes report/commit; result is prepared with
time reserved for return. Only this report pair is added; source is unchanged.

Scope: same host/toolchain/dependencies/fixed commit, Ubuntu24.04 WSL amd64.
Cross-host builds,self-contained dependencies,OS install transactions,ARM64
packages,native Ubuntu cameras and public license clearance are not established.
No hardware/Nano/SSH/root/OS/service/global environment or main/remote operation.
Project license remains unresolved; candidate qualification is not a release.
