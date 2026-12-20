# 모듈 · API · GUI 설계

## 의도
분해 자체가 성과가 아니라, 사용자가 한 모듈만 가져가거나 자기 방법을 넣을 때 다른 부분을 다시 쓰지 않아도 되는 것이 성과다.
기존 소스가 충분하면 감싼다. coupling·license·성능·수명 문제가 있으면 고친다. 근거 없는 전면 재작성이나 placeholder만 있는 대형 framework는 만들지 않는다.

## 2026-10-02 실제 구현

아래 원칙을 기준으로 `src/t265_reborn`과 C++ geometry/native module을 구현했다.
입력은 SDK/neutral recording/synthetic, depth는 OpenCV4.10 SGBM, mapping은 OctoMap1.9.7,
GUI는 Plotly5.24 offline HTML을 재사용한다. 공개 API와 실험 경로가 같고,
`examples/custom_depth.py`로 backend 교체를 실행했다. 실행 profile 이름은
`desktop`, `edge`, 실험용 `edge-narrow`다. 선택적 CUDA는 depth 변환 한 단계만 담당한다.
예전 아래 표의 이름은 설계 의도이며 별도 구현 모듈로 오해하지 않는다.
[실제 API 계약](api.md), [재사용 ADR](adr-003-processing-reuse.md), [측정](../reports/desktop-nano.md)을 참조한다.

## 제안 경계 — 실제 코드 조사를 거쳐 확정
| 모듈 | 입력/출력과 역할 | 독립 사용 |
|---|---|---|
| source | device/recording/synthetic → 시간·보정·영상·pose/IMU events | 위치 센서 단독 사용, 데이터셋 읽기 |
| geometry/depth | stereo frame+calibration → disparity/depth/validity | 다른 스테레오 장치의 데이터 처리 |
| mapping adapter | depth+pose/events → 제한된 map/submap | 외부 depth/pose backend 교체 |
| verification/policy | 저비용 상태 → 계산/검사/보류 decision | 규칙, bandit, RL 교체 |
| record/eval | 입력·중간 결과·decisions → 재현 기록/지표 | 새 논문 baseline 평가 |
| UI/transport | frames/map/events/metrics → 시각화 | headless/remote desktop GUI |

새 repo 여러 개부터 만들지 않는다. 처음은 하나의 repo 내 build target/package로 충분하다. 이후 독립 release가 필요하면 API 안정성과 실제 사용성을 근거로 분리한다.

## 공통 데이터 계약
- sensor time와 host receive time, 단위, clock domain, sequence/frame ID, calibration version/hash.
- optical frame, rectified frame, pose reference frame, world/map frame의 이름과 변환 방향. quaternion ordering·handedness를 테스트한다.
- depth의 정의(Z-depth 또는 ray range), scale, invalid mask, disparity convention, 정류 후 projection.
- pose confidence의 원래 의미, reset/relocalization 사건, validity age/관측 이력.
- 원본/파생 출처, 알고리즘/config/backend, 버퍼 소유권/lifetime, 복사·비동기 처리 규칙.
- queue/drop/backpressure와 shutdown 계약. 최신 우선 live 처리와 deterministic replay의 차이.
- mapping 입력의 보류·폐기·재처리 가능성, rejected frame이 기존 state에 미친 영향.

fisheye 원래 focal length로 rectified stereo Z=fB/d를 무조건 계산하지 않는다. 실제 rectified geometry와 valid ROI를 사용한다. pose와 영상도 도착 순서만으로 짝짓지 않는다.

## API 원칙
C++ 경로와 Python 접근 경로는 문서화된 public API를 제공한다. 우리 실험도 그 API만 사용한다.
ROS2/Jazzy adapter는 optional. ROS 없이는 핵심 라이브러리를 import/build할 수 없게 하지 않는다.
Python·OpenCV·CUDA·PyTorch 버전을 무조건 desktop과 Nano에 동일하게 강요하지 않는다. 입출력 의미·reference tests와 backend behavior로 호환성을 관리한다.
배포되는 헤더/패키지에서 최소 사용 예제가 실제 실행되어야 한다. synthetic unit test, recording integration test, hardware test를 분리한다.

## 실행 profile
- desktop-full: 개발/전체 viewer/분석/실험. 실제 선택 backend를 기록.
- edge-headless: 필요한 runtime만 설치. 제한된 map, 로컬 기록, optional policy, 원격 GUI.
- edge-local-gui: 가능하면 기존 Viewer/가벼운 UI의 Nano 로컬 실행을 별도로 검증.
- replay-only: 장치 없는 host 연구와 회귀.
이것들은 제안 profile이며 아직 실행 결과가 아니다. JetPack Full/Modern과 이름/의미를 혼동하지 않는다.

## GUI
1. 기존 RealSense Viewer 복원은 첫 milestone이며 계속 유지한다.
2. 연구용 UI는 기존 renderer/toolkit를 먼저 평가한다. 예: Rerun/Open3D/RTAB-Map UI. 라이선스/architecture/backend 지원은 실제 확인.
3. 기본 화면: 연결, 원본 영상, pose trajectory, depth invalid mask, map, record/replay, export.
4. 연구 화면: residual, 재계산 ROI, 관측 age, accepted/deferred/rejected 이유, queue/drop/timing, 같은 기록의 baseline 비교.
5. GUI가 꺼져도 처리/기록은 가능. Nano는 필요하면 일부 샘플·downsample point cloud/telemetry만 전송하고 비용을 기록.
6. '전체 처리가 Nano에서 실행'과 'Nano는 수집만 하고 desktop에서 depth'는 다른 profile이다. UI에 compute placement를 표시한다.

## 유지보수와 공개
pin manifest, 작은 patches, API/version policy, release note, provenance, THIRD_PARTY_NOTICES, 테스트 범위를 마련한다.
라이선스는 upstream 별로 확인한다. 출처 없는 코드를 베끼거나 모든 모듈을 임의 permissive license로 재지정하지 않는다.
공개 CI는 synthetic/허가된 sample로 구성. 실제 카메라·GPU 없이 도는 job을 hardware-tested라고 표시하지 않는다. 원격 CI enable·비용·raw data 공개는 사전 승인.
