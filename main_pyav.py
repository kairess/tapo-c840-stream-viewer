"""Tapo C840 RTSP 스트림 뷰어 (PyAV + OpenCV).

PyAV(시스템 FFmpeg 바인딩)로 디코딩하므로 H.264/H.265 모두 지원합니다.

설정은 CLI > .env > 환경변수 순으로 적용됩니다.

사용법:
  # .env 파일 사용
  python main.py

  # CLI 인자로 덮어쓰기
  python main.py --stream sub --width 1280

종료: 창에서 q 또는 ESC, 스냅샷: s, 원본 크기로: 0, 50%/100%/200%: 5/1/2.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import av
import cv2
from dotenv import load_dotenv


STREAM_PATHS = {
    "main": "stream1",  # 고화질 H.265 (2560x1440)
    "sub": "stream2",   # 저화질 H.264 (1280x720)
}


@dataclass(frozen=True)
class TapoConfig:
    host: str
    user: str
    password: str
    port: int = 554
    stream: str = "main"
    width: Optional[int] = None  # 표시 너비(px). None이면 원본 크기.

    @property
    def rtsp_url(self) -> str:
        path = STREAM_PATHS[self.stream]
        user = quote(self.user, safe="")
        pwd = quote(self.password, safe="")
        return f"rtsp://{user}:{pwd}@{self.host}:{self.port}/{path}"

    @property
    def safe_url(self) -> str:
        path = STREAM_PATHS[self.stream]
        return f"rtsp://{self.user}:***@{self.host}:{self.port}/{path}"


def parse_args() -> TapoConfig:
    load_dotenv()  # .env 파일을 환경변수로 로드

    parser = argparse.ArgumentParser(description="Tapo C840 RTSP stream viewer")
    parser.add_argument("--host", default=os.environ.get("TAPO_HOST"), help="카메라 IP 주소")
    parser.add_argument("--user", default=os.environ.get("TAPO_USER"), help="Tapo 카메라 계정 사용자명")
    parser.add_argument("--password", default=os.environ.get("TAPO_PASS"), help="Tapo 카메라 계정 비밀번호")
    parser.add_argument("--port", type=int, default=int(os.environ.get("TAPO_PORT", "554")))
    parser.add_argument(
        "--stream",
        choices=list(STREAM_PATHS),
        default=os.environ.get("TAPO_STREAM", "main"),
        help="main=고화질(H.265), sub=저화질(H.264)",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=int(os.environ["TAPO_WIDTH"]) if os.environ.get("TAPO_WIDTH") else None,
        help="표시 창 너비(px). 비율은 유지됨. 미지정 시 원본 크기.",
    )
    args = parser.parse_args()

    missing = [name for name in ("host", "user", "password") if not getattr(args, name)]
    if missing:
        parser.error(
            f"필수 인자 누락: {', '.join(missing)} "
            f"(.env 파일에 TAPO_HOST/TAPO_USER/TAPO_PASS 를 적거나 CLI 인자로 전달)"
        )

    return TapoConfig(
        host=args.host,
        user=args.user,
        password=args.password,
        port=args.port,
        stream=args.stream,
        width=args.width,
    )


def open_container(url: str) -> av.container.InputContainer:
    return av.open(
        url,
        options={
            "rtsp_transport": "tcp",
            "stimeout": "5000000",
            "fflags": "nobuffer",
            "flags": "low_delay",
            "max_delay": "500000",
        },
    )


def save_snapshot(frame) -> Path:
    snapshots = Path("snapshots")
    snapshots.mkdir(exist_ok=True)
    path = snapshots / f"tapo_{datetime.now():%Y%m%d_%H%M%S}.jpg"
    cv2.imwrite(str(path), frame)
    return path


def stream_frames(container: av.container.InputContainer):
    """비디오 스트림에서 BGR ndarray 프레임을 yield."""
    video_stream = container.streams.video[0]
    video_stream.thread_type = "AUTO"
    for packet in container.demux(video_stream):
        for frame in packet.decode():
            yield frame.to_ndarray(format="bgr24")


def resize_to_width(frame, target_width: int):
    h, w = frame.shape[:2]
    if w == target_width:
        return frame
    scale = target_width / w
    new_size = (target_width, max(1, int(round(h * scale))))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    return cv2.resize(frame, new_size, interpolation=interp)


def run(config: TapoConfig) -> int:
    print(f"[tapo] 연결 중: {config.safe_url}")

    reconnect_attempts = 0
    max_reconnect = 5
    window = f"Tapo C840 - {config.host} ({config.stream})"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(window, cv2.WND_PROP_ASPECT_RATIO, cv2.WINDOW_KEEPRATIO)

    display_width: Optional[int] = config.width
    window_sized = False

    try:
        while True:
            try:
                container = open_container(config.rtsp_url)
            except av.FFmpegError as exc:
                if reconnect_attempts >= max_reconnect:
                    print(f"[tapo] 연결 실패, 재연결 한도 초과: {exc}", file=sys.stderr)
                    return 1
                reconnect_attempts += 1
                wait = min(2 ** reconnect_attempts, 30)
                print(f"[tapo] 연결 실패 ({exc}). {wait}초 후 재시도 ({reconnect_attempts}/{max_reconnect})")
                time.sleep(wait)
                continue

            video = container.streams.video[0]
            codec = video.codec_context.name
            native_w, native_h = video.width, video.height
            print(f"[tapo] 연결됨: {codec} {native_w}x{native_h}")
            reconnect_attempts = 0

            last_frame_time = time.monotonic()
            fps_ema = 0.0
            should_exit = False

            try:
                for bgr in stream_frames(container):
                    now = time.monotonic()
                    dt = now - last_frame_time
                    last_frame_time = now
                    if dt > 0:
                        fps_ema = 0.9 * fps_ema + 0.1 * (1.0 / dt) if fps_ema else 1.0 / dt

                    if display_width:
                        display = resize_to_width(bgr, display_width)
                    else:
                        display = bgr

                    if not window_sized:
                        cv2.resizeWindow(window, display.shape[1], display.shape[0])
                        window_sized = True

                    label = (
                        f"{datetime.now():%Y-%m-%d %H:%M:%S}  {fps_ema:5.1f} fps  "
                        f"{codec} {native_w}x{native_h}"
                    )
                    origin = (12, display.shape[0] - 14)
                    cv2.putText(display, label, origin, cv2.FONT_HERSHEY_SIMPLEX,
                                0.7, (0, 0, 0), 4, cv2.LINE_AA)
                    cv2.putText(display, label, origin, cv2.FONT_HERSHEY_SIMPLEX,
                                0.7, (255, 255, 255), 1, cv2.LINE_AA)

                    cv2.imshow(window, display)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), 27):
                        should_exit = True
                        break
                    elif key == ord("s"):
                        path = save_snapshot(bgr)
                        print(f"[tapo] 스냅샷 저장: {path}")
                    elif key == ord("0"):
                        display_width = None
                        window_sized = False
                    elif key == ord("5"):
                        display_width = max(160, native_w // 2)
                        window_sized = False
                    elif key == ord("1"):
                        display_width = native_w
                        window_sized = False
                    elif key == ord("2"):
                        display_width = native_w * 2
                        window_sized = False

                    if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                        should_exit = True
                        break
            except av.FFmpegError as exc:
                print(f"[tapo] 스트림 중단: {exc}. 재연결합니다.")
            finally:
                container.close()

            if should_exit:
                return 0

            reconnect_attempts += 1
            if reconnect_attempts >= max_reconnect:
                print("[tapo] 재연결 한도 초과. 종료.", file=sys.stderr)
                return 2
            wait = min(2 ** reconnect_attempts, 30)
            time.sleep(wait)
    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    sys.exit(run(parse_args()))
