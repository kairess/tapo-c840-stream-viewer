"""Tapo C840 RTSP 스트림 뷰어 (mpv 서브프로세스).

mpv 를 별도 프로세스로 띄워 영상+오디오/A/V 싱크/HW 가속/재연결을 모두
mpv 에 위임합니다. macOS 에서 libmpv 임베드 시 발생하는 NSApplication
초기화 문제를 피하기 위해 subprocess 방식을 사용합니다.

설정은 CLI > .env > 환경변수 순으로 적용됩니다.

단축키 (mpv 기본):
  f       전체화면
  space   일시정지
  m       음소거
  9 / 0   볼륨 -/+
  s       스크린샷
  q       종료

PyAV/OpenCV 직접 디코딩 구현은 main_pyav.py 에 보관되어 있습니다.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from dotenv import load_dotenv


# .app 번들에서 실행되면 PATH가 빈약하므로 mpv 위치 후보를 직접 검색
MPV_SEARCH_PATHS = [
    "/opt/homebrew/bin/mpv",  # Apple Silicon
    "/usr/local/bin/mpv",     # Intel
    "/usr/bin/mpv",
]

# .env 위치 후보 (먼저 발견되는 것 사용)
ENV_SEARCH_PATHS = [
    Path.cwd() / ".env",
    Path.home() / "Library" / "Application Support" / "TapoCamera" / ".env",
    Path.home() / ".tapo-camera.env",
]

SNAPSHOT_DIR = Path.home() / "Pictures" / "TapoCamera"
LOG_DIR = Path.home() / "Library" / "Logs" / "TapoCamera"


def setup_logging() -> None:
    """`.app` 으로 띄울 때 stdout/stderr 가 없을 수 있으므로 파일로 리다이렉트."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "launch.log"
    # line-buffered 로 열어서 즉시 디스크에 기록
    log_file = open(log_path, "a", buffering=1)
    sys.stdout = log_file
    sys.stderr = log_file
    print(f"\n=== launch @ {os.getpid()} cwd={os.getcwd()} ===", flush=True)


def find_mpv() -> Optional[str]:
    path = shutil.which("mpv")
    if path:
        return path
    for candidate in MPV_SEARCH_PATHS:
        if os.access(candidate, os.X_OK):
            return candidate
    return None


def load_env() -> None:
    for env_path in ENV_SEARCH_PATHS:
        if env_path.is_file():
            load_dotenv(env_path)
            return
    load_dotenv()  # fallback: 기본 탐색


STREAM_PATHS = {
    "main": "stream1",
    "sub": "stream2",
}


@dataclass(frozen=True)
class TapoConfig:
    host: str
    user: str
    password: str
    port: int = 554
    stream: str = "main"
    width: Optional[int] = None

    @property
    def rtsp_url(self) -> str:
        path = STREAM_PATHS[self.stream]
        return f"rtsp://{quote(self.user, safe='')}:{quote(self.password, safe='')}@{self.host}:{self.port}/{path}"

    @property
    def safe_url(self) -> str:
        path = STREAM_PATHS[self.stream]
        return f"rtsp://{self.user}:***@{self.host}:{self.port}/{path}"


def parse_args() -> TapoConfig:
    load_env()

    parser = argparse.ArgumentParser(description="Tapo C840 RTSP viewer (mpv)")
    parser.add_argument("--host", default=os.environ.get("TAPO_HOST"))
    parser.add_argument("--user", default=os.environ.get("TAPO_USER"))
    parser.add_argument("--password", default=os.environ.get("TAPO_PASS"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("TAPO_PORT", "554")))
    parser.add_argument("--stream", choices=list(STREAM_PATHS),
                        default=os.environ.get("TAPO_STREAM", "main"))
    parser.add_argument("--width", type=int,
                        default=int(os.environ["TAPO_WIDTH"]) if os.environ.get("TAPO_WIDTH") else None,
                        help="초기 창 너비(px). 비율은 자동 유지.")
    args = parser.parse_args()

    missing = [n for n in ("host", "user", "password") if not getattr(args, n)]
    if missing:
        parser.error(
            f"필수 인자 누락: {', '.join(missing)} "
            f"(.env 의 TAPO_HOST/TAPO_USER/TAPO_PASS 또는 CLI 인자)"
        )

    return TapoConfig(
        host=args.host, user=args.user, password=args.password,
        port=args.port, stream=args.stream, width=args.width,
    )


def build_mpv_args(config: TapoConfig, mpv_path: str) -> list[str]:
    title = f"Tapo C840 - {config.host} ({config.stream})"
    args = [
        mpv_path,
        f"--title={title}",
        "--profile=low-latency",
        "--rtsp-transport=tcp",
        "--hwdec=auto-safe",
        "--keep-open=yes",
        "--demuxer-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
        "--osc=no",
        "--ontop=yes",
        "--focus-on=open",
        "--osd-level=1",
        "--osd-font-size=28",
        "--osd-border-size=2",
        "--osd-color=#FFFFFF",
        "--osd-border-color=#000000",
        "--osd-align-x=left",
        "--osd-align-y=bottom",
        "--osd-margin-x=16",
        "--osd-margin-y=16",
        "--osd-msg1=${playback-time} ${video-codec} ${width}x${height} ${estimated-vf-fps}fps",
        f"--screenshot-directory={SNAPSHOT_DIR}",
        "--screenshot-format=jpg",
    ]
    if config.width:
        args.append(f"--geometry={config.width}")
    args.append(config.rtsp_url)
    return args


def run(config: TapoConfig) -> int:
    mpv_path = find_mpv()
    if mpv_path is None:
        print("[tapo] 'mpv' 실행 파일을 찾을 수 없습니다. `brew install mpv` 필요.", file=sys.stderr)
        return 127

    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[tapo] 연결 중: {config.safe_url}")
    print(f"[tapo] mpv: {mpv_path}")

    cmd = build_mpv_args(config, mpv_path)
    mpv_log = open(LOG_DIR / "mpv.log", "a", buffering=1)
    proc = subprocess.Popen(cmd, stdout=mpv_log, stderr=mpv_log)

    try:
        return proc.wait()
    except KeyboardInterrupt:
        print("\n[tapo] 종료 중...")
        proc.send_signal(signal.SIGINT)
        try:
            return proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            return 130


def main() -> int:
    # PyInstaller .app 번들 안에서 실행되거나 명시 요청 시 로그 파일로 리다이렉트
    if getattr(sys, "frozen", False) or os.environ.get("TAPO_LOG_TO_FILE") == "1":
        setup_logging()
    try:
        return run(parse_args())
    except SystemExit:
        raise
    except BaseException:
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
