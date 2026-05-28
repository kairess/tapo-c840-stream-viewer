# Tapo C840 Stream Viewer

TP-Link Tapo C840 카메라의 RTSP 스트림(영상 + 음성)을 macOS 에서 깔끔하게 시청하기 위한 작은 프로그램.
영상/오디오 디코딩과 A/V 싱크, 하드웨어 가속, 재연결을 모두 [mpv](https://mpv.io) 에 위임하고, Python 은 설정과 프로세스 관리만 담당합니다.

## 필요 환경

- macOS (Apple Silicon / Intel)
- Python 3.9+
- [mpv](https://mpv.io) (`brew install mpv`)
- [uv](https://docs.astral.sh/uv/) (`brew install uv`)
- Tapo 카메라의 **카메라 계정** (Tapo 앱 → 고급 설정 → 카메라 계정에서 활성화 + 사용자/비밀번호 설정)

## 설치

```bash
git clone <repo-url> tapo-camera
cd tapo-camera
uv sync
```

## 설정 (`.env`)

`.env.example` 을 복사해서 카메라 정보 입력:

```bash
cp .env.example .env
$EDITOR .env
```

`.env` 항목:

| 키 | 설명 | 예시 |
| --- | --- | --- |
| `TAPO_HOST` | 카메라 IP | `192.168.0.10` |
| `TAPO_USER` | 카메라 계정 사용자명 | `admin` |
| `TAPO_PASS` | 카메라 계정 비밀번호 | `secret` |
| `TAPO_PORT` | RTSP 포트 (기본 554) | `554` |
| `TAPO_STREAM` | `main`=2560×1440 H.265, `sub`=1280×720 H.264 | `main` |
| `TAPO_WIDTH` | 초기 창 너비(px). 비율 자동 유지. | `1280` |

## 실행

### 터미널에서

```bash
uv run main.py                              # .env 사용
uv run main.py --stream sub --width 960     # CLI 인자로 덮어쓰기
```

CLI > `.env` > 환경변수 순서로 적용됩니다.

### macOS 앱(.app) 으로

```bash
bash build_app.sh
open "dist/Tapo Camera.app"      # 더블클릭과 동일
mv "dist/Tapo Camera.app" /Applications/   # Dock 에 두려면
```

`.app` 으로 실행 시 `.env` 파일은 다음 위치에서 자동 탐색됩니다 (먼저 발견되는 것 사용):

1. 현재 작업 디렉토리의 `.env`
2. `~/Library/Application Support/TapoCamera/.env`
3. `~/.tapo-camera.env`

#### 처음 실행 시: 로컬 네트워크 권한

macOS Sonoma+ 에서는 새 앱의 로컬 네트워크(LAN) 접근에 사용자 동의가 필요합니다.
첫 실행에서 *"Tapo Camera 이 로컬 네트워크 기기에 접근하려고 합니다"* 다이얼로그가 뜨면 **허용** 을 누르세요.

권한이 누락된 채로 실패할 경우:

- 시스템 설정 → 개인정보 보호 및 보안 → **로컬 네트워크** 에서 "Tapo Camera" 토글 ON
- 항목이 없다면 권한 캐시 리셋: `tccutil reset Local-Network com.brad.tapocamera`

## 단축키 (mpv 기본)

| 키 | 동작 |
| --- | --- |
| `f` | 전체화면 토글 |
| `space` | 일시정지 |
| `m` | 음소거 |
| `9` / `0` | 볼륨 -/+ |
| `s` | 스크린샷 |
| `q` | 종료 |

## 저장 위치

- 스냅샷: `~/Pictures/TapoCamera/` (jpg)
- `.app` 실행 로그: `~/Library/Logs/TapoCamera/launch.log`
- mpv 출력 로그: `~/Library/Logs/TapoCamera/mpv.log`

## 트러블슈팅

| 증상 | 원인 / 해결 |
| --- | --- |
| 터미널에선 되는데 `.app` 에선 `No route to host` | 로컬 네트워크 권한 미허용 — 위의 "처음 실행 시" 항목 참조 |
| `Connection refused` / 인증 실패 | Tapo 앱에서 카메라 계정을 활성화했는지, 사용자/비밀번호가 일치하는지 확인 |
| 메인 스트림이 안 나옴 (서브는 정상) | 메인 스트림 H.265 디코더 문제 — `brew upgrade mpv` 또는 `--stream sub` 사용 |
| `.app` 더블클릭 시 무반응 | `~/Library/Logs/TapoCamera/launch.log` 확인 |
| `mpv: command not found` (터미널) | `brew install mpv` |

## 파일 구조

```
tapo-camera/
├── main.py          # mpv 서브프로세스로 실행 (현재 사용)
├── main_pyav.py     # PyAV + OpenCV 직접 디코딩 구현 (참고용 보존)
├── build_app.sh     # macOS .app 빌드 (PyInstaller + Info.plist 패치)
├── .env.example     # 설정 템플릿
└── pyproject.toml
```

`main_pyav.py` 는 mpv 로 전환하기 전 버전입니다. 컴퓨터 비전 등으로 프레임을 numpy 로 직접 다루고 싶을 때 참고용으로 유지합니다.

## 라이선스

MIT
