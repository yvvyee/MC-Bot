# MC-Bot (Minecraft Telegram Control Bot)

텔레그램 대화방에서 마인크래프트 서버를 안전하게 기동/종료하고, 콘솔 명령어를 연동하고, 접속한 사용자들의 게임모드를 편리하게 변경할 수 있도록 제어해 주는 텔레그램 봇 솔루션입니다.

이 저장소는 마인크래프트 서버 환경 내부의 독립된 서브 디렉토리(`MC-Bot/`)로 배치 및 분리되어 관리되며, 텔레그램 제어 봇 구동에 필요한 파일들만 보관합니다.

## 📂 폴더 구조

```text
MyServer/
├── MC-Bot/                 # 이 저장소 (텔레그램 봇 소스 코드 영역)
│   ├── telegram_mc_bot.py      # 텔레그램 봇 실행 스크립트
│   ├── test_bot_logic.py       # 단위 테스트 스크립트
│   ├── telegram_mc_bot.service # systemd 서비스 등록 템플릿
│   ├── bot_config.json.template# 설정 파일 템플릿
│   └── README.md               # 가이드 문서
├── logs/                   # 마인크래프트 서버 로그 폴더
├── world/                  # 마인크래프트 서버 월드 폴더
├── server.properties       # 마인크래프트 서버 설정
└── start.command           # 마인크래프트 실행 스크립트
```

---

## 🚀 설치 및 설정 절차 (Ubuntu Server 기준)

### 1. 소스 코드 배치
마인크래프트 서버 경로 하위의 `MC-Bot` 디렉토리(예: `/home/yvvyee/MyServer/MC-Bot`)에 이 저장소 파일들을 클론하거나 복사해 배치합니다.

### 2. 의존성 패키지 설치
봇이 텔레그램 API와 통신할 수 있도록 `requests` 라이브러리를 설치합니다.
```bash
pip3 install requests
```
또한, 서버 제어를 위한 `screen` 패키지가 우분투에 설치되어 있어야 합니다.
```bash
sudo apt update && sudo apt install -y screen
```

### 3. 설정 파일 작성
템플릿 파일(`bot_config.json.template`)을 복사하여 `bot_config.json` 파일을 생성합니다.
```bash
cp bot_config.json.template bot_config.json
```

`bot_config.json` 파일을 열어 다음 값을 실제 값으로 수정합니다.
```json
{
  "telegram_token": "YOUR_TELEGRAM_BOT_TOKEN", // BotFather에게 받은 봇 토큰
  "allowed_user_ids": [
    123456789 // 봇을 제어할 수 있는 허용된 사용자 ID 목록
  ],
  "screen_session_name": "mc_server", // 마인크래프트 서버를 구동할 screen 세션 이름
  "start_command": "./start.command", // 마인크래프트 실행 스크립트 파일명
  "working_directory": "/home/yvvyee/MyServer" // 마인크래프트 서버가 위치한 실제 폴더 경로 (상위 폴더)
}
```
> ⚠️ **주의**: `bot_config.json` 파일에는 봇 토큰 등 보안 정보가 들어가므로 깃허브 등 퍼블릭 저장소에 커밋되지 않도록 주의해야 합니다. (기본적으로 `.gitignore`에 등록되어 있습니다.)

### 4. 기능 테스트 수행
배포 전 테스트 스크립트를 돌려 정상 작동하는지 확인합니다.
```bash
python3 test_bot_logic.py
```
`OK` 메세지가 뜨면 모든 로직이 정상 동작하는 것입니다.

---

## ⚙️ systemd 서비스 등록 및 자동 시작 설정

부팅 후 봇이 자동으로 구동되도록 서비스 파일로 등록합니다.

### 1. 서비스 정의 파일 수정
제공된 `telegram_mc_bot.service` 파일을 엽니다.
```ini
[Service]
User=yvvyee
WorkingDirectory=/home/yvvyee/MyServer/MC-Bot
ExecStart=/usr/bin/python3 telegram_mc_bot.py
```
* `User`: 봇을 구동할 리눅스 사용자 계정 (`yvvyee`)
* `WorkingDirectory`: 봇이 위치한 실제 절대 경로 (`/home/yvvyee/MyServer/MC-Bot`)
* `ExecStart`: 실행에 사용될 파이썬 3 실행 파일 절대 경로 및 스크립트명

### 2. 서비스 설치 및 활성화
```bash
# 서비스 파일을 시스템 폴더로 복사
sudo cp telegram_mc_bot.service /etc/systemd/system/telegram_mc_bot.service

# systemd 설정 새로고침
sudo systemctl daemon-reload

# 부팅 시 자동 시작 활성화
sudo systemctl enable telegram_mc_bot.service

# 서비스 즉시 실행
sudo systemctl start telegram_mc_bot.service
```

### 3. 서비스 진단 및 로그 모니터링
* **서비스 상태 및 활성화 여부 확인**:
  ```bash
  sudo systemctl status telegram_mc_bot.service
  ```
* **봇 실시간 콘솔 로그 모니터링**:
  ```bash
  journalctl -u telegram_mc_bot.service -f
  ```

---

## 🌟 주요 기능 설명

1. **원클릭 서버 가동/종료**: 텔레그램 키보드 버튼 클릭으로 간편하게 조작합니다.
2. **다단계 월드 선택 기능**: 서버를 켤 때 `world/` 아래의 월드 폴더 목록을 스캔하여 버튼 형태로 고르게 유도하고, 선택된 월드로 설정을 변경한 뒤 가동합니다.
3. **가동 완료/크래시 실시간 피드백**: 서버 로딩 완료(`Done`) 로그를 감지하여 구동이 끝나면 알림을 줍니다. 만약 부팅 중 서버가 꺼지면 크래시 로그의 핵심 에러 부분을 대화창에 보여줍니다.
4. **콘솔 응답 텔레그램 출력**: 텔레그램에서 명령어를 보내면 봇이 `logs/latest.log`를 실시간 파싱하여 콘솔 응답 메시지를 대화창에 응답해 줍니다.
5. **동적 게임모드 제어**: `🎮 Gamemode 메뉴` 선택 시 현재 서버에 접속한 실시간 동접자 목록을 파싱해 버튼으로 노출하고, 유저를 누르면 게임모드를 선택해 `/gamemode [mode] [player]`로 즉각 반영합니다.
