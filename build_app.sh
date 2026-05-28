#!/usr/bin/env bash
# Tapo Camera macOS .app 빌드 스크립트.
# 결과물: dist/Tapo Camera.app — Finder/Dock 에서 더블클릭 실행 가능.
# 사전 요구: 사용자 Mac 에 mpv 가 설치되어 있어야 함 (`brew install mpv`).

set -euo pipefail
cd "$(dirname "$0")"

echo "[build] PyInstaller 의존성 설치..."
uv sync --group dev

echo "[build] 기존 산출물 정리..."
rm -rf build dist

echo "[build] .app 빌드 중..."
uv run pyinstaller \
    --noconfirm \
    --windowed \
    --name "Tapo Camera" \
    --osx-bundle-identifier "com.brad.tapocamera" \
    main.py

APP="dist/Tapo Camera.app"
PLIST="$APP/Contents/Info.plist"

echo "[build] Info.plist 에 로컬 네트워크 권한 키 주입..."
/usr/libexec/PlistBuddy -c "Delete :NSLocalNetworkUsageDescription" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSLocalNetworkUsageDescription string Tapo 카메라(RTSP) 스트리밍을 위해 로컬 네트워크 접근이 필요합니다." "$PLIST"
# Bonjour 도 가끔 같이 묶임 — 보수적으로 추가
/usr/libexec/PlistBuddy -c "Delete :NSBonjourServices" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSBonjourServices array" "$PLIST"
/usr/libexec/PlistBuddy -c "Add :NSBonjourServices:0 string _rtsp._tcp" "$PLIST"

echo "[build] ad-hoc 코드 재서명 (plist 수정 후 필수)..."
codesign --force --deep --sign - "$APP"

echo
echo "[build] 완료: $APP"
echo "[build] 처음 실행 시 macOS 가 '로컬 네트워크 접근' 권한을 물어볼 거예요. '허용' 누르세요."
echo "[build] 권한 변경: 시스템 설정 → 개인정보 보호 및 보안 → 로컬 네트워크"
echo "[build] Dock 에 두려면: mv '$APP' /Applications/"
