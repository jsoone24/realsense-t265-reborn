# 근거와 조사 시작점

명세 기준일: 2026-10-02. URL은 source pin이 아니다. 실제 개발에서는 tag/commit/version/date를 추가 기록한다.
아래 링크는 이전 명세의 공개 근거와 재조사 출발점이다. 저장소 초기 세팅에서 모든 문헌·코드를 다시 검증한 것은 아니다. 이번에는 Codex Goals/명령/AGENTS 공식 문서를 재확인했다. 나머지는 실행 단계에서 실제 원문과 tag를 재확인하고 결과를 남긴다. 어떤 링크도 사용자 장치 검증의 증거가 아니다.
요구사항과 설계 제안은 사용자 의도·가설이다. 출처의 기능 설명을 성능 보장으로 바꾸지 않는다.

## 공식 문서와 버전 고정 자료
### C1. Codex Goals
https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex
스레드에 유지되는 목표, 증거 기반 완료, 중단/차단/예산 경계. 무제한 background worker라고 해석하지 않는다.
### C2. Codex 명령
https://developers.openai.com/codex/cli/slash-commands
https://learn.chatgpt.com/docs/developer-commands?surface=cli
`/goal`, pause/resume/edit/clear와 목표 4,000자 제한. 설치 버전의 실제 기능을 확인한다.
### C3. AGENTS.md
https://developers.openai.com/codex/guides/agents-md
지속 지침 파일. 저장소·하위 폴더 지침 및 현재 사용자 요청과 충돌하지 않도록 읽는다.
### W1. WSL USB
https://learn.microsoft.com/en-us/windows/wsl/connect-usb
usbipd 구성, 장치 선택과 권한, WSL attach 시 Windows와의 직접 사용 비동시성, 설치의 service/firewall 부작용.
### W2. WSL GUI — 개발 시 재확인
https://learn.microsoft.com/en-us/windows/wsl/tutorials/gui-apps
WSLg 경로 조사 출발점. Viewer 실물 동작의 증거가 아님.
### T1. 공식 T265 문서, v2.50.0
https://raw.githubusercontent.com/realsenseai/librealsense/v2.50.0/doc/t265.md
pose/IMU/fisheye, IR-cut, host stereo 예제, USB 요구, wheel odometry 등의 공개 설명.
### T2. librealsense 2.54.1 발표
https://github.com/realsenseai/librealsense/discussions/11882
T265 제거와 마지막 공식 검증 버전 구분의 근거.
### T3. 기존 Viewer 문서
https://raw.githubusercontent.com/realsenseai/librealsense/v2.50.0/tools/realsense-viewer/readme.md
기존 GUI 재사용 출발점. 코드 실제 빌드와 T265 기능 시험은 별도.
### N1. NVIDIA legacy compute capability
https://developer.nvidia.com/cuda/gpus/legacy
Jetson Nano CC5.3. 최신 CUDA/framework runtime 호환을 보장하는 표가 아님.
### H1. Windows Hello Face
https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/windows-hello-face-authentication
근적외선 촬영과 생체 인증 경로. 임의 stereo depth를 지원 카메라로 만드는 API라는 뜻이 아님.
### H2. Windows Hello biometric requirements
https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/windows-hello-biometric-requirements
Windows 장치 요구사항 조사 출발점. 특정 장치 호환 인증이 아님.

## 원본 코드/선행연구 조사 후보 — 개발 중 재검증 필요
다음은 이전 대화와 명세에서 수집한 탐색 목록이다. 이번 명세가 전체 코드를 검사하거나 재현했다는 의미가 아니다.

- librealsense tags: https://github.com/realsenseai/librealsense/tree/v2.50.0 및 https://github.com/realsenseai/librealsense/tree/v2.53.1
- Intel stereo 예제: https://raw.githubusercontent.com/realsenseai/librealsense/v2.50.0/wrappers/python/examples/t265_stereo.py
- T265/RTAB-Map 통합 사례: https://github.com/luxi-huang/Sensor-Fusion-Realsense-Camera
- Variational Fisheye Stereo: https://github.com/menandro/vfs
- fisheye stereo 모듈 후보: https://github.com/QuoZer/fisheye_stereo_lib
- RTAB-Map core: https://github.com/introlab/rtabmap
- RTAB-Map ROS: https://github.com/introlab/rtabmap_ros
- Rerun: https://github.com/rerun-io/rerun
- Open3D: https://www.open3d.org/docs/latest/introduction.html
- TemporalStereo: https://arxiv.org/abs/2211.13755
- Reinforcement Learning Meets Visual Odometry: https://arxiv.org/abs/2407.15626
- IV-SLAM: https://proceedings.mlr.press/v155/rabiee21a.html

각 자료에 대해 논문 주장, 실제 공개 코드, 측정 조건, 저자가 인정한 한계, 우리의 가설을 분리한다.

## Firmware loopback 복원에서 실제 확인한 원본 — 2026-10-02

- v2.50.0 host forwarding의 commented TODO: https://raw.githubusercontent.com/realsenseai/librealsense/v2.50.0/src/tm2/tm-device.cpp
- v2.25.0의 기존 구현: https://raw.githubusercontent.com/realsenseai/librealsense/v2.25.0/src/tm2/tm-device.cpp
- 같은 tag의 실제 SendFrame wire layout: https://raw.githubusercontent.com/realsenseai/librealsense/v2.25.0/third-party/libtm/libtm/src/Device.cpp
- map/relocalization 공식 예제: https://raw.githubusercontent.com/realsenseai/librealsense/v2.50.0/examples/ar-advanced/readme.md

tag와 실제 로컬 patch 해시는 reports/nano-firmware-loopback.json에 남긴다.
영상 echo만으로 pose 시각·live 복귀를 통과시키지 않은 실제 실패/수정/통과 근거는 ADR007에 있다.
