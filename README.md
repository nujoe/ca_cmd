# CA 전시 운영 시스템

카메라에서 관객의 RGB 분포를 측정하고, R로 시드를 생성하고, G로 CA 성장 규칙을 적용하고, B로 종료 세대를 정한다. TouchDesigner 세 화면과 Raspberry Pi에 결과를 표시하고, 글리프가 완성된 뒤 Epson LQ-2090H로 한 줄을 출력한다.

`CA_final_Exhibition/`에서 운영 코드와 실행 스크립트를 읽을 수 있다. 공개 코드의 현장 네트워크 주소는 예시 주소로 치환했다. 실제 운영 설정, TouchDesigner 송출본·편집 기준본, Pi 표시 소프트웨어, 관객 이력, 인쇄 대기열과 영수증은 `backup/20261202_171625/`에 암호화한 상태로 함께 보관한다. 이 저장소의 커밋만으로 암호화된 복구 파일을 조립할 수 있다.

## 복구

1. 저장소를 복제하고 그 폴더에서 다음 명령을 실행한다. Python 3.8 이상이 필요하다. 조각별 SHA-256과 완성된 파일의 SHA-256을 확인한 뒤 새 파일을 만든다.

   ```powershell
   py -3 restore_backup.py backup/20261202_171625/parts.json CA_exhibition.zip.age
   ```

2. 별도 보관한 개인 복구 키와 [age](https://github.com/FiloSottile/age/releases)를 사용해 ZIP을 푼다. 키 경로는 복구하는 PC에 맞춰 넣는다.

   ```powershell
   age -d -i "복구키폴더/ca_cmd.agekey" -o CA_exhibition.zip CA_exhibition.zip.age
   ```

3. 압축을 푼 뒤 내부 README의 **복구 순서 2번**부터 진행한다. `Recovery/Restore-Files.ps1`은 새 경로에만 복원한다. 운영 PC의 기존 전시 폴더 및 인쇄 이력 덮어쓰기를 방지한다. 카메라와 실물 인쇄는 현장에서 상태를 확인한 뒤 운영 패널에서 시작한다.

이 백업은 Windows 전시 운영 폴더와 장치 연동 소프트웨어의 스냅샷이다. Python 환경과 외부 모델은 복구 안내의 설치 경로와 해시로 다시 구성한다. Raspberry Pi OS, 사용자 계정 비밀번호, 복호화 키는 저장소에 포함하지 않는다.
