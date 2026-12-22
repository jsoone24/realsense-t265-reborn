# T265 Reborn 시작하기

[librealsense에서 T265 지원이 종료된](https://github.com/realsenseai/librealsense/issues/11843) 뒤에도 이 카메라를 계속 쓰고 싶어 시작한 프로젝트입니다. T265의 두 어안 카메라로 찍은 영상에서 깊이를 추정하고 Linux에서 3D 지도를 만듭니다.

카메라 없이 시작할 수 있습니다. C++17 컴파일러만 있다면 [좌표 변환 예제](README.md#check-the-geometry-header)를 먼저 실행하세요. `geometry PASS`가 나오면 예제에 쓰인 시차 보정과 좌표 변환 검사를 통과한 것입니다.

깊이 영상과 지도를 만들어 보려면 [README의 CPU 예제](README.md#try-the-cpu-pipeline)부터 실행하세요. x86-64 Linux에서 Python 3.12 개발 헤더와 venv, C++17 컴파일러, OctoMap 1.9.7 개발 파일이 필요합니다. 첫 실행에는 패키지를 내려받을 인터넷 연결이 필요합니다.

1. 가상환경을 만들고 네이티브 모듈을 빌드합니다. CTest에서 geometry-example이 통과하는지 확인하세요.
2. Python 테스트를 실행합니다. CUDA나 ROS 2가 없으면 일부 검사를 건너뜁니다.
3. `depth_only.py`가 출력한 깊이의 중앙값과 유효 픽셀 비율을 확인합니다.
4. 재생 예제는 새 폴더에 합성 프레임 30개와 HTML 지도(`replay/replay.html`)를 만듭니다. 출력된 파일을 브라우저에서 열면 됩니다.

실물 T265를 연결하기 전에는 [지원 범위](docs/feature-matrix.md)와 [재현 절차](docs/reproduce.md)를 읽어 주세요. WSL에서 얻은 결과를 일반 Ubuntu나 Jetson의 검증 결과로 간주할 수 없습니다. 장치가 없는 환경에서는 USB·펌웨어·드라이버 설정이 필요 없습니다.

자체 코드에는 [MIT 라이선스](LICENSE)를 적용합니다. [SDK와 USB 진단 패치](patches/README.md)는 별도의 라이선스를 따릅니다.

이 배포본은 소스 전용입니다. T265용 SDK를 빌드하면 Intel 펌웨어가 라이브러리에 포함될 수 있습니다. 별도 배포 권한을 확인하기 전에는 빌드 결과물이나 펌웨어 캐시를 공유하지 마세요.

[현재 검증 상태](STATUS.md) · [개인정보 보호](PRIVACY.md) · [외부 코드 이용 조건](THIRD_PARTY_NOTICES.md)
