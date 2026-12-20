# v0.2 계획 — live spatial sensing device

작성: 2026-10-04 KST. v0.1(commit private-revision-48)은 고정 baseline이다. v0.1의 PASS/FAIL/
NOT_ESTABLISHED/INVALID 판정, 고정 평가 기준과 원시 evidence는 소급 변경하지 않는다.
v0.2 결과는 새 report와 STATUS의 v0.2 절에 별도로 기록한다.

## 최종 데모
T265 live pose + fisheye → rectified stereo depth → point cloud → 3D occupancy map →
ROS2 → RViz 실시간 표시. 가능하면 Nano가 센서·depth·mapping을 수행하고 WSL/desktop은
RViz만 담당한다. "Nano 수집 + desktop 계산"과 "Nano 전체 계산"은 다른 profile로 표기한다.

## 작업 항목과 완료 조건

| ID | 항목 | 담당 | 완료 조건 (증거) |
|---|---|---|---|
| L1 | Live 3D mapper core | Lead | pose 경로가 depth/map에 막히지 않음(bounded queue·latest-first·decimation), 합성·기록 paced replay 회귀, 실제 T265 live 실행 metrics |
| L2 | ROS2 live publisher | Lead | pose/Path/TF/depth+CameraInfo/PointCloud2/occupied voxel MarkerArray, 실제 DDS 수신 검증 |
| P1 | 로컬 RViz2·추가 msg runtime | Platform-ROS | apt 없이 hash 고정 local prefix, WSLg 창 생성, 수신 display 검증. 사용자 시각 확인은 별도 |
| P2 | GPU 가속 평가 | Platform-GPU | 단계별 profile, rectify→matching→depth/cloud→filter 순 CUDA 구현, CPU/hybrid/GPU 동일 입력 비교(전송 포함), RTX3070 + Lead의 Nano 실행 |
| L3 | ROS2 live TF/clock | Lead | frame tree 정의 문서, sensor time↔ROS time 실측, RViz 동일 frame/time 정렬 검증 |
| R1 | Stereo depth 정확도 | Research-Depth | 기존 D435 reference로 거리·시야각·texture별 error/bias/coverage/failure, systematic error 원인 분석, 지원 범위 문서 |
| R2 | Wheel qualification | Research-Wheel/Integrity | 기존 Office1-5/6/7 결과 고정, scene/motion/jitter/반복변동/보정·variance 분석, 사용 조건 qualification. 같은 pilot·사후 threshold 조정 금지 |
| R3 | Black-box VIO integrity | Research-Wheel/Integrity | firmware pose+stereo+IMU+image quality 신호로 abrupt/gradual/reloc/reset/low-texture/blur 감지 재설계, correlated failure 고려. 근거 있는 negative도 완료 |
| N1 | Native Ubuntu 24.04 | Lead + 사용자 | bare metal에서 enumeration·5 streams·Viewer·C++/Python·record/replay·live mapper. 실행 script는 미리 준비 |
| L4 | Reliability | Lead (+사용자 replug) | 반복 start/stop, reset/re-enumeration, reconnect, cold boot, bounded soak의 drop/gap/reversal/queue/RAM/GPU mem/temp/map growth/crash |
| L5 | v0.1 regression | Lead | v0.1 테스트·고정 회귀 유지 |

## 경계
- T265·Nano 하드웨어 owner는 Lead 하나. USB 카메라는 하나의 수집 프로세스만 소유.
- Worker는 별도 worktree, 커밋하지 않고 diff+report를 반환. Lead가 검토 후 통합.
- 결과를 본 뒤 threshold·gate를 바꾸지 않는다. CPU fallback을 GPU 성공으로 쓰지 않는다.
- RViz 창 생성과 사용자 시각 확인을 구분한다. WSL/RTX 결과는 native/Nano 결과가 아니다.
- v0.3 범위(공개 release, license, privacy cleanup, 설치 UX)는 하지 않는다.

## 사용자 동작이 필요한 항목 (일괄 요청)
1. Nano SSH master 재생성(비밀번호 인증, Claude는 자격증명을 다루지 않음).
2. T265 위치(desktop/Nano) 결정과 live 시험 중 카메라 이동.
3. Cold boot/physical reconnect용 케이블 재연결.
4. Native Ubuntu 24.04 bare-metal 부팅 환경(별도 디스크/USB).
5. RViz 화면 사용자 시각 확인.
6. v0.2 Git commit/push 정책 확인.

## 추가 목표 (2026-10-04): stereo depth 품질 → mapper/OctoMap 효과

사용자 추가 지시. 기존 판정·frozen 결과는 바꾸지 않는다. 기존 OpenLORIS T265 stereo와
D435 reference를 먼저 재사용하고, 단계 1–4 결과로 개선 여부를 판단한 뒤에만 단계 5(실제
exposure)를 진행한다. 모든 비교는 baseline SGBM과 동일 frozen 입력·동일 평가 기준이며
사전 등록된 protocol 이후 결과를 본 threshold/gamma 재조정은 하지 않는다. negative도 보존한다.

| ID | 항목 | 담당 | 완료 조건 |
|---|---|---|---|
| D1 | depth error decomposition(거리, 중심/주변, texture, discontinuity/edge, motion, coverage, signed bias, disparity error; calibration vs matcher 분리) | Research-Quality | R1 확장 report |
| D2 | boundary-aware stereo(LR consistency, occlusion, edge-aware confidence, discontinuity 보존, image/depth edge 일치, 경계 insertion confidence) + bleeding 별도 측정 | Research-Quality | 후보별 비교표, smoothing 금지 |
| D3 | photometric ensemble(original/CLAHE/gamma dark·bright/contrast norm 고정 후보, 독립 disparity, confidence fusion) | Research-Quality | depth/disparity/edge/coverage/failure/runtime; "matching robustness"로만 표현, HDR 아님 |
| D4 | temporal multi-frame fusion(firmware pose는 alignment transform으로만) | Research-Map | rejection/confidence 조건 명시, noise·edge·map 안정성 |
| D8 | OctoMap integration quality(false occupied, boundary thickness, growth, reset, temporal stability, duplicate surface; confidence/temporal insertion) | Research-Map | D435+mocap reference map 대비 |
| D5 | 실제 exposure/gain bracketing feasibility와 protocol(T265 pose/IMU motion compensation) | Lead(하드웨어) | D1–D4 판단 후 |
| D6 | deep stereo offline reference(RAFT-Stereo/IGEV 등) | Platform-GPU | 대용량 다운로드 승인 후; production 채택 아님; Nano 배포성 별도 |
| D7 | 연속 GPU hot path(rectify→match→Z→cloud→filter), RTX3070/Nano, H2D/D2H 포함 | Platform-GPU | 느리면 CPU 유지 |
| D9 | research boundary: A product engineering / B sensor characterization / C novel 후보 구분 | Lead | 각 report와 STATUS에 표기 |

## 추가 연구 가설 D10 (2026-10-04): direction-dependent stereo observability

질문: factory-calibrated dual-fisheye가 방향별 stereo observability에 따라 virtual view,
해상도, disparity search, confidence를 적응적으로 배분하면 정확도·계산 효율이 좋아지는가?
fisheye tiling/cubemap/equirectangular 자체는 novelty가 아니다(spherical subdivision,
dual-fisheye stereo, T265 variational fisheye stereo, 최근 omnidirectional stereo 선행연구 전제).
cached OpenLORIS + D435 reference만 사용, 새 capture 없음, Jetson 실행 금지(WSL/RTX3070까지).
담당: Research-Directional. 단계: directional geometry map → virtual view baseline 비교
(single 90° / uniform tiles / observability-aware) → adaptive compute(train/held-out 분리) →
boundary 평가 → uncertainty-weighted fusion(평균·best-confidence 대비) → CPU 정확성 후 GPU batch.
최종 판정: NOT_NOVEL_OR_NO_BENEFIT / ENGINEERING_BENEFIT_ONLY / RESEARCH_CANDIDATE.
RESEARCH_CANDIDATE는 observability 기반 adaptive allocation이 uniform 대안보다 반복적으로
의미 있는 accuracy-efficiency 개선을 보일 때만. 제품 통합은 Lead 검토 후 결정.

## v0.2 backlog (근거 있는 후속 후보, 미검증)

- (v0.3로 이월, 사용자 결정 2026-10-04) bare-metal Ubuntu 24.04 x86_64 + 실제 T265 검증: enumeration, five streams, Viewer, C++/Python, recording/replay, live mapper. `scripts/native_validation.py` 사용. live USB 부팅이 가능한 대안이다(BitLocker·Secure Boot 확인 필요, 사용자 직접 수행).
- OctoMap ray 처리: 현재 binding은 `max_range` 밖의 점을 ray째 버려 free-space clearing이 사라진다
  (D8: 2m 제한 시 false occupied 2.4–4.7×). 먼 점은 ray를 잘라 free만 표시하고 occupied는
  지원 범위(≤4m) 안에서만 넣는 방식이 후보. native 변경과 사전 등록 gate 필요.
- 장치별 disparity offset 보정(R1/D1의 약 −0.6px): 독립 target 또는 motion-stereo self-check로만.
  D435 fit 값을 기본 보정으로 쓰지 않는다.
- GPU SGM backend의 mapping-quality gate(capacity reset/scatter) 사전 등록 후 기본값 여부 판단.
- 외부 연구에서 검토한 깊이 추정 후보
  - 후보 목록: full-FOV epipolar 1.25–1.5×, edge-aware P2, 픽셀별 불확실도, causal temporal fusion.
  - 상태: 각 항목을 B에서 따로따로 검증했을 뿐이고, 조합 검증·A backend와의 같은 프레임 비교·A 런타임 지연 측정은 없다.
  - 통합 조건: B §4의 회귀 7종(기하, golden, A `StereoDepth`와 같은 depth 규약 직접 비교, 같은 범위 지연, σ 재적합, 인과성, bias metadata)을 A에서 통과해야 한다. 그 전에는 기본값을 바꾸지 않는다.
  - 보정 값: matcher별 bias 보정을 calibration에 저장하지 않는다.
