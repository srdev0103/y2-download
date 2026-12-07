#!/usr/bin/env bash
# Builds "dist/Y2 Downloader.app" and a drag-to-install .dmg. Run on a Mac.
# The app is built for this Mac's chip (Intel or Apple Silicon).
#   bash scripts/build_mac.sh            build
#   CHECK=1 bash scripts/build_mac.sh    build, then test the app (search + a small MP3 download)
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=${PYTHON:-python3}
[ -d .venv ] || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet --upgrade -r requirements-build.txt  # also picks up the newest yt-dlp

.venv/bin/pyinstaller --noconfirm --clean y2downloader.spec

APP="dist/Y2 Downloader.app"
if [ "${CHECK:-0}" = 1 ]; then
  "$APP/Contents/MacOS/Y2 Downloader" --check
fi

DMG="dist/Y2-Downloader-mac-$(uname -m).dmg"
STAGE=build/dmg
rm -rf "$STAGE" "$DMG"
mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -quiet -volname "Y2 Downloader" -srcfolder "$STAGE" -format UDZO "$DMG"

echo
echo "Built: $APP"
echo "       $DMG"
