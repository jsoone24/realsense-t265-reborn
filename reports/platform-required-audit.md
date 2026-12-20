# Platform required-gate audit

M2 원문에는 wheel의 보편적 정확도 개선이나 실물 encoder 로봇을 필수 통과 조건으로 지정한 문장이 없습니다. 현재 full-parity NOT_ESTABLISHED 이유만으로는 구체적인 미구현 필수 원기능이 식별되지 않습니다. 이 감사는 Lead의 최종 완료 결정을 대신하지 않습니다.

PLAN.md:21–24, SPEC.md:29–45 및72–80을 그대로 JSON에 보존했습니다. 현대 upstream 전체 이식 대신 이유와 ABI/회귀 경계를 기록한 독립 backend 선택은 허용됩니다. 다른 장치·kernel의 미측정 범위는 기능 삭제나 코드 실패와 구분해야 합니다.

| Requirement | Status | Evidence / next action |
|---|---|---|
| M2-modern-host-choice | VERIFIED | ADR002 selects maintained isolated2.50 backend on GCC13/Python3.12, plus separate2.58.4 patched replay. A full upstream TM2 forward-port is not the only permitted option; no modern-SDK live T265 support is claimed. |
| M2-original-matrix-and-implemented-APIs | VERIFIED | Current matrix separately exposes implementation/support and real-hardware coverage. Raw WSL map import/static set-get-remove and five streams, Nano live event epoch+restore, actual raw-only/wheel firmware input establish named API behavior within declared scopes. No explicit removed/unimplemented required original feature was found by this audit. Wheel generalized benefit remains SCENE-DEPENDENT, not universal PASS. |
| M2-full-unqualified-parity-claim | INSUFFICIENT_EVIDENCE | The current broad NOT_ESTABLISHED reason points to Office5 inconclusive/Office6 invalid and absent physical encoder robot. These do not by themselves identify an unimplemented original function: Office7 actual encoder packets change new firmware poses under the fixed rule and improve both repeats. Full parity across every physical/kernel/scene remains unproven, but its negation is not a concrete code defect or mandatory universal improvement gate. This audit does not automatically declare M2 globally complete. |
| M2-Cpp-Python-examples | VERIFIED | Existing current independent fresh packages run extracted C++ find_package and isolated -I -S Python depth/map consumers. Actual stream Python examples also have prior WSL raw evidence. SDK-free synthetic package consumption proves independent API installation, not current desktop hardware. |
| M2-ABI-coexistence-policy | VERIFIED | Legacy and current SDK have distinct prefixes and explicit wrapper LD_LIBRARY_PATH/PYTHONPATH; ADR prohibits loading both public librealsense symbol sets in one process and selects neutral-record interchange. Extracted core native library has no SDK dependency or RPATH. Concurrent mixed-SDK same-process support is not claimed. |
| M2-pinned-repro-install | VERIFIED | Two independently fresh build directories at identical private-revision-52 and epoch1791030039 have equal20 packaged sources,21 payload files, native hash and complete deb hash. Current45445 report-only changes preserve every packaged source hash. Both existing consumers require no project checkout source path; NumPy/OpenCV and distro dynamic libraries remain external. Historical package has different provenance and is not same-input failure. |
| M2-maintainable-patch-adapter | VERIFIED | Selected backend/adapter boundary and patch provenance are explicit. Current source matches audited package/ROS payload. No future-maintenance guarantee inferred. SourceSession/native lifecycle evidence is post-cohort; old invalid arm remains invalid. |
| ROS2-Jazzy-selected-replay | VERIFIED | Actual localhost two-process replay provides pose/depth/meta/clock; calibrated replay verifies every byte including NaN plus rectified CameraInfo/header/projection/time mapping for3 frames with sender0 and cleanup. Calibrated source hashes equal current. Task budget335/300 overrun remains separate failure and must not be concealed. |
| connection-coldboot-cable-reconnect-coverage | INSUFFICIENT_EVIDENCE | Existing matrix has WSL live repeated start/stop/virtual reattach and Nano recovery. Automatic cold-boot/re-enumeration and physical cable reconnect remain NOT_TESTED. These are named coverage limits, not an established software failure. Per-kernel coverage cannot be promoted to all hardware paths. |
| native-desktop-othercamera-physical-encoder | OPTIONAL | Native desktop camera, other unowned RealSense camera, and physical encoder robot are separately unmeasured targets. Actual Linux ARM64 Nano and WSL paths do not establish native desktop hardware. SPEC requires explicit support levels; no text makes an absent robot mandatory after actual public-data fusion experiment. |
| live-robotTF-long-soak-public-release | OPTIONAL | Live robot TF/clock integration, universal long soak and public release/license selection are not added M2 gates. Provenance/license inventory remains required; licensing owner choice still pending before public release. |

Selected raw checks: 21/21. Fresh package source count 20, payload21; complete deb 354154ed750f4737d59fc6667df116021fca0ecf2ca20c2672df9c06d8f543de. Native 35a8b28445e0d7664eb78a821a4e8370be49869827225bd1c67256b6e720f21a.

WSL map import/static node 원본은 set/get/remove 모두 true, 다섯 스트림 수신을 기록합니다. Nano preserve-restart-2 원본은 두 stage에서 notification1·epoch1·원옵션 복원·clean shutdown을 기록합니다. Office7은 recorded pose0, 네 arm raw echo, 각 wheel arm 실제 encoder689개, 새 firmware pose6780개와 고정 규칙·ATE/RPE 반복 개선을 기록합니다. Office5 inconclusive와 Office6 invalid는 그대로 유지하며 cohort는 SCENE-DEPENDENT입니다.

ROS calibrated DDS 원본: depth/CameraInfo/meta/clock 각3개, frame당98304바이트와 projection/calibration/time 검증, sender0·정리 완료. live TF/clock는 미검증이고 해당 작업335/300초 초과도 별도 실패로 보존합니다. 기존 ROS 문서의 CameraInfo 미제공 문장은 현재 구현/증거와 맞지 않아 Lead 문서 정리가 필요합니다.

자동 coldboot/re-enumeration 및 물리 cable 재연결은 matrix의 NOT_TESTED 범위입니다. 코드 결함을 재현한 것은 아닙니다. 실제 지원 경로의 완료를 막는지 Lead가 원문에 따라 판단해야 하며, 전체 장면 개선·native desktop·robotTF·long soak·공개 release를 새 필수로 추가하지 않습니다.

실험을 재실행하지 않았습니다. 원본 결과·소스 해시·서로 다른 fresh build 디렉터리·동일 commit/config/ABI·21 payload·실제 consumer 조건을 대조했습니다. 완전 독립 의존성, cross-host/ARM 패키지, OS 설치, native desktop 카메라 성공을 주장하지 않습니다.

Exact paths, SHA-256, original clauses, individual checks and safe next actions: platform-required-audit.json.
