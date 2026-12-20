# Jetson Nano 이식·경량화와 통합 사용 사례

## 2026-10-02 실물 상태

사용자 요청으로 `구축 Nano 자동 배포 시험 환경` 채팅과 협업했고,
기존 strict SSH identity·shared serial lock·고유 scratch를 사용했다.
stock4.9.337/L4T32.7.6 위에서 격리 Noble Python3.12.3/NumPy1.26.4/OpenCV4.10.0을 실행했다.
전체 Ubuntu24.04 부팅이 아니라 처리 userspace의 실물 검증이다. OS/BSP/전원 설정은 바꾸지 않았다.

| runtime 모듈 | 실제 상태 |
|---|---|
| C++ geometry, stock OpenCV4.1.1 stereo | PASS_REAL_HW, 동일30pair3회씩 |
| neutral 기록/재생·geometry·depth·OctoMap·검사/예산 정책 | PASS_REAL_HW, 최초12 tests·desktop/edge30pair각3회; UTC2026-10-03 최신28 processing/budget tests/skip0 재검증 PASS |
| WSL 실물 기록의 같은 입력 처리 | PASS_REAL_HW,30쌍424×400 CPU edge3회; 마지막 depth/validity hash·유효비율·지도셀 수 일치 |
| 선택적 GPU Z-depth 변환 | PASS_REAL_HW, sm_53 cubin/stock Driver API10020, CPU 전수 비교·복사 비용 포함 |
| stereo matching / mapping GPU | NOT_IMPLEMENTED; 실제 backend는 CPU |
| ARM64 SDK·Python3.12 입력 | PASS_REAL_HW, 합성5stream 각12개 기록·재생, intrinsics/extrinsics 수치 검증 |
| T265 live·장치 기록 | PASS_REAL_HW, 사용자 이동 후USB5000Mbps·C++5stream3회·Python60쌍 로컬기록/CPU처리/정상종료. SDK 전체 기능 parity와장기동시처리는별도 |
| 원래 firmware loopback | PASS_REAL_HW, same-camera bag raw 영상·IMU 일치/새pose891개/후속live5stream·pose906개·정상종료. 장기·임의bag·정확도는별도 |
| 재위치추정·map preservation | PASS_REAL_HW, 실제live10초/20초stop/start 각각firmware알림1회·공통API epoch0→1·post-event pose; 종료 후preservation옵션0readback. 자연loop closure/정확도·WSL이벤트시험은별도 |
| GUI | 선택적 desktop offline HTML; Nano 로컬 화면/실시간 원격 전송은 NOT_TESTED |
| ROS2 | WSL Jazzy replay PASS; Nano ROS runtime NOT_TESTED, 선택 설치 |
| Full/Modern 전체 OS 조합 | 별도 프로젝트 소관; 이 repo의 userspace 성공으로 대체하지 않음 |

CPU edge 중앙값34.26–34.28ms, desktop38.06–39.28ms. depth 유효 비율은 같고,
map 해상도/포인트는 줄였다. GPU 변환은192×128에서 더 느려 기본값을 CPU로 유지한다.
실제 수치·입력 해시·메모리 한계·실패 사례는 [보고서](../reports/desktop-nano.md)에 있다.
기존 SSH 소켓 소멸 뒤 교체된 `master-next`의 생존·동일 장치 신원을 확인해 최신
15개 처리시험과 SDK 합성 재생을 재검증했다. 소스 해시와 원시 근거는
private/nano-final/20261002T032221Z/에 있다. 각 Nano probe의 `--control-path`로
현재 승인된 소켓을 명시한다. 파일 존재만으로 접속 성공을 판정하지 않는다.
아래 내용은 남은 통합 목표와 사용 사례이며 모두 구현했다는 뜻이 아니다.

UTC2026-10-03 후속 회귀는 기록 메타데이터 실패의 정상 prefix 복구를 포함한28tests/skip0,
C++ 합성5stream3cycle과Python12샘플/stream/native수명 검사가PASS_REAL_HW/exit0다.
원시근거:private/nano-final/20261003T013258Z/. 카메라 수집·보정·reset·OS/BSP변경은없다.
별도 공개 실제 영상 정책12회는WSL CPU측정이며Nano정책성능으로확대하지않는다:
[기록 pilot](../reports/openloris-geometric-pilot.md). 우리SSH세션종료/socket부재를확인했으며,
peer 종료알림은app도구의approval policy `never` 차단으로전달되지않았다.

추가 재개에서 사용자 이동60초는5stream/gap0·정상종료였지만재위치알림은없었다.
원본SDK의휘발성map preservation을공통API에서스트리밍전에설정하고stop/start하자
실제firmware알림과epoch전환을관측했다. 부분실패옵션복원을포함해WSL44tests/skip0,
Nano23tests/skip0·합성SDK재생도PASS다. 원시실행은
private/nano-relocalization/{live-motion-1,preserve-restart-1,preserve-restart-2}/ 및
private/nano-final/20261002T112038Z/. [상세·한계](../reports/nano-relocalization.md).

이후 직접T265연결과Python 로컬 기록/depth/map이 통과했고 callback수명/child환경 오류를
수정했다([실물 보고서](../reports/nano-live.md)). 원래 firmware loopback의 빠진 host
forwarding과device시각을복원해실제Nano에서raw재생/새pose/live복귀를검증했다
([보고서](../reports/nano-firmware-loopback.md)). 최신09:51 UTC 소스회귀는현재21개
처리/예산tests·C++3cycle/Python SDK 재생이skip0·exit0이다:
private/nano-final/20261002T095142Z/. 별도10분SSH session은시험후닫혔으며상시서비스를만들지않았다.

## 1. 독립 contribution
Ubuntu24.04 호환뿐 아니라 ARM64 이식, 실제 Nano GPU 경로, 제한된 메모리와 지연에서의 처리, 선택 의존성 및 설치 재현성도 기여로 관리한다.
단순히 실행 옵션을 낮춰 얻은 속도와 알고리즘/구현 효율 개선을 구분한다. 품질·coverage 손실을 숨기지 않는다.

목표는 **필요한 현장 runtime 전체를 Nano에서 실행할 수 있게 하는 것**이다. 학습 도구·거대한 neural backend·무거운 desktop GUI까지 모두 기본 설치하거나 동일 성능으로 실행한다는 약속이 아니다.
각 모듈은 supported/tested/optional/offloaded/blocked 상태를 갖는다. 축소·분리 이유를 명시하고 사용자가 필요한 기능을 선택할 수 있게 한다.

## 2. 별도 JetPack 프로젝트와 계약
- 대상은 오리지널 Jetson Nano(Tegra210)다. GPU compute capability 5.3은 NVIDIA 공식 표 [N1]를 기준으로 하되 실제 장치/툴체인도 확인한다.
- JetPack Resurrection은 Ubuntu24.04 ARM64 userspace와 BSP/kernel 분리, 기능별 실물 검증, rollback을 목표로 한다.
- 그 프로젝트의 Full은 기존 Jetson 기능과 TensorRT 보존, Modern은 TensorRT만 의도적 제외하면서 다른 가속 스택의 현대화를 탐색하는 목표다. 어떤 CUDA/cuDNN/PyTorch 버전이 실제 성공했는지는 현재 결과를 읽어 확인한다.
- 이 repo는 검증된 BSP/driver/runtime 계약을 소비한다. kernel/bootloader/flash/전원/네트워크를 임의 변경하지 않는다.
- Full에서는 TensorRT가 검증된 경우 optional backend. Modern에서는 TensorRT에 의존하지 않는 경로를 제공한다. CPU fallback과 GPU 실행은 구분한다.
- RTX3070용 binary/container가 ARM64 또는 Nano GPU에 맞는다고 가정하지 않는다. CUDA compiler·GPU ISA·driver·ABI·runtime·dependency별로 확인한다.
- CUDA/FP16/INT8/Tensor Core/NVENC 등을 “NVIDIA GPU니까 된다”는 이유로 선택하지 않는다. 하드웨어와 실제 module path를 확인하고 결과를 측정한다.

## 3. 이식/경량화 순서
1. 같은 recording에 대한 desktop CPU reference를 확보한다.
2. 실제 Nano의 OS, RAM, 저장 공간, 전원 mode/thermal 상태, runtime 정보를 수집한다. 다른 프로젝트에서 승인된 설정만 사용한다.
3. ARM64 CPU path와 headless pipeline을 먼저 검증한다. 버퍼 누적, 교착, dtype/정렬/endianness/시간 계약을 검사한다.
4. profiling으로 rectification, matcher, memory copy, cloud generation, mapping update, transport 비용을 나눈다.
5. 회귀를 보존하며 단순한 최적화부터 적용: map cache, buffer reuse, bounded queue, 포즈 경로 분리, ROI, 제한된 disparity 범위, decimation, local/submap, 불필요한 point cloud 생성 생략.
6. GPU backend는 호환 가능한 구현부터 선택한다. 실제 device 실행과 output error를 CPU reference와 비교한다. PyTorch 전체 설치가 필요 없는 경로도 검토한다.
7. 지원할 edge profile과 quality/performance knobs를 문서화한다. 30FPS 같은 목표는 측정 없이 약속하지 않는다.
8. 실제 T265를 Nano에 연결해 live run을 확인한다. 네트워크가 끊겨도 선택된 로컬 수집·처리·기록의 동작을 시험한다.
9. optional 로컬 Viewer와 desktop 원격 GUI를 각각 시험한다. 원격 처리와 원격 표시를 혼동하지 않는다.

## 4. 측정
동일 recording·scene·calibration·알고리즘 비교 조건으로 측정한다.
- 정확도/valid coverage, thin obstacle 누락 등 정답이 있는 지표.
- frame 처리율, sensor-to-output 지연과 p95, drop/queue, pose callback 지연.
- 실제 RAM/GPU memory, map growth, 디스크 사용, network bandwidth.
- CPU/GPU utilization/thermal, 반복 실행 변동. power mode 값은 소비전력 실측값이 아니다.
- 전력·energy/frame은 실제 계측이 가능할 때 계측 지점과 포함 장치를 명시한다. battery runtime은 에너지 용량·부하를 측정하지 않고 제시하지 않는다.
- desktop/WSL/native/Nano 결과를 구분. QEMU 빌드는 portability 근거 일부일 뿐 센서/GPU/실시간 근거가 아니다.

## 5. 첫 통합 제품: 휴대용 공간 스캐너
제안 구성:
T265 → Nano(수집·depth·제한된 map·검증·기록) → Mac/PC 화면(선택적 원격 표시).
검증된 별도 전원/저장 장치가 필요하다. 보조배터리 연결을 이 프로젝트가 자동 결정하거나 배선 변경하지 않는다.
사용자는 방/작업 공간을 천천히 훑고, 장치는 trajectory/depth/map와 불확실·미관측 영역을 표시한다.
가치: 포팅 결과의 데모일 뿐 아니라 지연·메모리·검증 정책의 실제 소비 장치다. 기존 3D scanner 아이디어의 최초성을 주장하지 않는다.

## 6. 발전 단계: 관측 보완 안내
처리가 입증된 뒤 '이 영역은 다시 관측하자', '조금 옆에서 보자', '잠시 천천히 움직이자' 같은 안내를 실험할 수 있다.
무엇을 다시 볼지 고르는 것과 로봇을 실제로 움직이는 제어 정책을 분리한다. 화면상의 안내도 유용성을 평가해야 한다.
처음에는 사람이 장치를 이동. recorded-only 실험으로 하지 않았던 이동의 결과나 navigation success를 주장하지 않는다.

## 7. 이후 사용 사례
- 로봇 perception box: pose/depth/quality/장애물 후보를 API·ROS로 제공. 차체·모터 제어는 별도, 이후 wheel odometry 입력도 실제 인터페이스를 확인해 사용.
- UAV 연구용 companion/logger: 실제 센서와 autopilot 데이터를 시간 정렬해 기록·분석, 먼저 bench/SITL·비행과 분리된 테스트. 곧바로 비행 안전 센서로 사용하지 않음.
- 실험 플랫폼: 같은 recording/정책을 desktop과 Nano에서 비교해 compute-quality Pareto를 평가.
사용 사례를 한꺼번에 구현하지 않는다. 첫 스캐너와 연구 기준선이 우선이다.

2026-10-02 follow-up: the playback deduplication patch was cross-built and exercised on the actual Nano with three C++ five-stream cycles plus Python replay. Current16 processing tests pass with no skips, including resize ray/metric-depth preservation. Evidence: private/nano-sdk/20261002T043333Z/ and private/nano-final/20261002T043435Z/. Inputs were synthetic; private real camera frames were not transferred.

후속 실물 기록 비교는 별도 사용자 승인 후 실행했다. 현재 승인된 SSH master-services와
공유 잠금을 사용해 같은30쌍을 Nano CPU에서3회 처리했다. 축소 포함 중앙값240.83–240.85ms,
process 최대RSS77,000KiB이며30fps 성공이 아니다. 마지막 depth/validity 배열 해시와
평균 유효비율·지도셀 수는 WSL과 같았다. 전송한22.2MB 영상 묶음과 Nano 산출물은 시험 뒤
삭제했다. 기존 runtime만 재사용했고 OS/BSP는 변경하지 않았다.
[실물 입력 비교](../reports/desktop-nano-real-recording.md).

이후 사용자가 T265를 Nano로 옮겼고, 기존권한으로5stream3회 직접 수신했다. gap/역순0,
영상약29.92fps,정상stop/close. Python 공통 API로60쌍을Nano 자체에기록한뒤CPU처리도
정상종료까지PASS다.424×400은242.59ms,212×200은66.85ms였으며map/validity도변했다.
fixed검사7회는모두특징추적부족UNAVAILABLE로7삽입을차단했다.정확도향상이아니다.
[직접 카메라 보고서](../reports/nano-live.md). GUI/ROS선택범위와전체OS/BSP상태는위구분을유지한다.

2026-10-03 추가 회귀: 공개영상 Recorder prefix와검증참조만재준비하는수정을실제Nano30CPU tests/skip0 및C++5stream3cycle·Python12샘플/stream·객체해제로검증해exit0 PASS했다. 카메라/보정/reset/OS/root/BSP 변경은없으며새Nano처리성능측정은아니다. private/nano-final/20261003T025448Z/와 [실제영상 예산 결과](../reports/openloris-compute-budget.md)를 참조한다.\n

2026-10-03 forward-view repair regression: actual Nano35 processing/budget tests
(skip0,1.978s), C++ synthetic5stream3cycle and Python12 samples/stream PASS_REAL_HW.
Code-only transfer within the existing45s/1GiB final-check budget; no live camera,
calibration/reset, OS/root/BSP changes. Scoped SSH was closed. Independent D435
sensor differences were measured on WSL, not a new Nano performance/accuracy
comparison. Earlier Nano KB4 speed/coverage values retain the historical
automatic-view geometry. Evidence:private/nano-final/20261003T100910Z/ and
[forward-view report](../reports/openloris-depth-reference.md).


Current90° forward-view cross-host comparison (2026-10-03): same32 long
Office1-7 pairs,212×200/424×400,3 repeats each, all depth/validity hashes and
fractions exactly match WSL. Actual Nano CPU medians53.56–53.69/228.64–229.28ms
with resize; no30fps/GPU/accuracy claim. Cached pose-free public bag reused,
code/selection metadata only, no media/GT retransmission or camera/OS changes.
New peakRSS unmeasured,1GiB cap applied. Both times/valid coverage and their
scope supersede use of historical automatic-view numbers as the current default.
[Measured comparison](../reports/forward-view-desktop-nano.md).

2026-10-03 SDKSource session guard regression: actual original Nano37CPU/session
tests/skip0 and C++/Python synthetic SDK replay PASS. New ownership check verifies
fresh12/12/12frames, nested/closed rejection and released owners. Code32,808B,
remote45s/AS1GiB, existing runtime/SDK archives hash-verified. No live camera,
calibration/reset/OS/BSP/root or new RSS/performance claim. Own SSH control close
and socket absence verified; original cleanup wrapper/master shell failure states
retained. [Evidence](../reports/nano-sdk-session-entry.md).


2026-10-04 KST current full neutral pipeline: frozen32 Office1-7 pairs,
212×200/424×400 each3times, current source hashes and centered90degree depth.
Both hosts freshly record/replay and have identical depth/validity/trajectory/
sorted-map outputs. Nano CPU median including resize79.278–79.555 /
272.842–273.330ms; valid fractions0.689836/0.763055, map insertion29/28 with
capacity resets excluded. Whole neutral-process high-water RSS210,144KiB versus
WSL212,448KiB; both profiles/input retention included, no profile-local RAM gain.
Old cached-SDK preparation failed because /tmp caches disappeared; it stays FAIL.
Separate runtime/code/public-minimum-input transfer116,336,640B, download0B;
remote62.998s/120s, AS1GiB, one thread. New scratch deletion and own SSH close
verified. No new camera/SDK/reset/calibration/root/OS/BSP changes.
This closes the current full pipeline/RSS gap, not live latency/30fps, power,
full Noble boot, global quality or ARM package qualification.
[Exact current measurement](../reports/current-pipeline-desktop-nano.md).
