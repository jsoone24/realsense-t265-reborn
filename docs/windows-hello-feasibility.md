# Windows Hello — 선택적 타당성 조사, 로그인 구현 목표가 아님

## 사용자 희망
T265의 stereo/depth를 Windows Hello 얼굴 잠금해제에 활용할 수 있는지 검토한다.
이것은 M0–M5, 원래 Viewer, Nano 통합 및 연구 가설의 필수 성공 조건이 아니다.

## 2026-10-02 조사 판정: 현재 근거로 부적합

공식 원문을 재확인했다. 소프트웨어만으로 T265를 지원되는 Windows Hello
얼굴 인증 카메라로 만드는 경로는 확인되지 않았고, 아래 광학·인증 계약과
맞지 않는다. H0 타당성 조사는 완료하며 실제 로그인 구현은 진행하지 않는다.
이는 모든 가능한 하드웨어 개조의 불가능성을 증명한 결론은 아니다.

| 판단 항목 | 원문 근거 | 결과 |
|---|---|---|
| 근적외선 입력 | Microsoft Face authentication은 near-IR 전용 구성을 요구; T265 v2.50.0 문서는 IR-cut 설명 | 기존 T265 광학 구성 부적합 |
| depth 출력 | T265 원문은 onboard depth를 제공하지 않는다고 명시 | host stereo 산출물만으로 Hello 호환 성립 안 됨 |
| 인증 driver/framework | Microsoft는 Windows Biometric Framework 통합 경로를 설명 | T265용 지원 Hello 경로 미확인 |
| 인증 품질 | biometric requirements는 FAR/TAR 검증 요구 | T265 검증 데이터 없음; confidence를 인증 품질로 대체 불가 |
| WSL 소유권 | Microsoft WSL USB 안내상 attach 중 Windows 직접 사용 불가 | WSL 처리 결과가 Windows Hello camera 등록은 아님 |

확인한 출처와 버전:
- [Microsoft Face authentication](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/windows-hello-face-authentication), 표시 수정일 2021-07-15, 접근 2026-10-02.
- [Microsoft biometric requirements](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/windows-hello-biometric-requirements), 표시 수정일 2020-11-09, 접근 2026-10-02.
- [T265 원문](https://github.com/realsenseai/librealsense/blob/c94410a420b74e5fb6a414bd12215c05ddd82b69/doc/t265.md), v2.50.0, 접근 2026-10-02.
- [WSL USB 공식 안내](https://learn.microsoft.com/en-us/windows/wsl/connect-usb), 접근 2026-10-02.

새 Windows build의 전체 ESS 인증 설계나 WHQL 인증을 시험한 결과가 아니다.
현재 장치에 대한 부적합 판정을 바꾸는 근거가 없어 이 범위를 확장하지 않는다.

## 공개 근거와 해석
- 공식 T265 문서 [T1]는 T265가 기본 depth 출력을 하지 않으며 IR-cut filter를 갖는다고 설명한다.
- Microsoft [H1]은 Windows Hello 얼굴 인증을 근적외선 영상용으로 구성된 camera와 Windows biometric 경로를 사용하는 기능으로 설명한다.
- 따라서 **host에서 stereo depth를 생성했다는 사실만으로 Windows Hello 카메라가 되는 것은 아니다**. 가시광 grayscale/depth는 IR camera 측정과 같은 것이 아니다.
- 해당 장치에 대한 지원되는 Windows camera/biometric 경로를 확인한 상태가 아니다. 현재 근거상 T265를 소프트웨어만으로 정식 Hello 장치로 전환한다는 약속은 부적절하다.
- Windows build에 따른 추가 color/anti-spoofing/ESS 요구는 공식 최신 문서로 별도 조사한다. 모든 버전에 동일한 요구가 있다고 일반화하지 않는다.
- Microsoft Hello가 모든 경우 '3D depth 센서'를 반드시 쓰는 것이라고 설명하지 않는다. IR imaging, depth, liveness, biometric enrollment는 다른 개념이다.

## 조사 범위와 산출물
공식 docs/driver 요구, 장치 optical 특성, SDK output, Windows 지원 상태, WSL USB 소유권을 비교해 feasibility matrix를 작성한다.
가능한 판정: 지원되는 경로 확인 / 현재 근거로 부적합 / 필요한 추가 정보 부족.
부적합 판정도 정상적인 조사 완료다. unsupported 호환성을 억지로 구현하는 작업으로 확장하지 않는다.
추가 연구가 필요하면 얼굴 geometry/생체성 데모처럼 OS 인증과 분리된 범위를 제안할 수 있으나, 사용자의 승인 없이 얼굴 데이터 수집·학습을 시작하지 않는다.

## USB와 실행 경계
현재 개발은 WSL. [W1]에 따르면 WSL이 USB를 attach한 동안 Windows가 그 장치를 동시에 직접 사용할 수 없다.
Windows Hello/Windows Viewer 실험은 별도 소유권·native Windows camera 경로·승인된 설정이 필요하다.
WSL 앱에서 얼굴을 인식하고 Windows가 실제 Hello로 인증했다고 주장하지 않는다.

## 금지하는 무리한 우회
이 프로젝트에서는 암호/PIN 저장·자동 입력, anti-spoofing 비활성화, 임의 driver 서명 우회, Secure Boot 변경, 운영 중 계정의 Credential Provider 교체를 하지 않는다.
사용자 승인 없이 optical filter 제거·장치 개조·펌웨어 변경을 하지 않는다.
자체 얼굴 검출/depth 데모를 인증 보안 수준 검증이나 Windows Hello 지원이라고 표시하지 않는다.
