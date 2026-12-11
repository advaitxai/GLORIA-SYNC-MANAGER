#!/usr/bin/env bash
# Build "Gloria Sync Manager.app" and a .dmg on macOS (Python 3.12). The app is ad-hoc signed only:
# macOS will warn on first open (System Settings → Privacy & Security → Open Anyway).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .build-venv
.build-venv/bin/python -m pip install -r requirements-build.txt
QT_QPA_PLATFORM=offscreen .build-venv/bin/python -m unittest discover -s tests -v
.build-venv/bin/python -m PyInstaller --noconfirm --clean --windowed \
  --name "Gloria Sync Manager" --osx-bundle-identifier com.gloria.syncmanager main.py
APP="dist/Gloria Sync Manager.app"
# Smoke test the packaged background entry point with a throwaway settings folder.
SMOKE_HOME="$(mktemp -d)"
HOME="$SMOKE_HOME" "$APP/Contents/MacOS/Gloria Sync Manager" --background
test -f "$SMOKE_HOME/Library/Application Support/Gloria Sync Manager/gloria.sqlite3"
rm -rf "$SMOKE_HOME"
STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cp docs/Employee-Guide.md "$STAGE/Read Me.md"
ARCH="$(uname -m)"
hdiutil create -volname "Gloria Sync Manager" -srcfolder "$STAGE" -ov -format UDZO "dist/GloriaSyncManager-macOS-$ARCH.dmg"
rm -rf "$STAGE"
echo "Built dist/GloriaSyncManager-macOS-$ARCH.dmg"
