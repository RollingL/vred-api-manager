#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $(uname) == Darwin ]] || { echo "This build requires macOS"; exit 1; }
name='VRED API Manager'
bundle="dist/$name.app"
export QT_QPA_PLATFORM=offscreen
python test_manager.py
python test_desktop.py
python test_updates.py
mkdir -p build/App.iconset
python desktop.py --icon build/icon.png
for n in 16 32 128 256 512; do
  sips -z "$n" "$n" build/icon.png --out "build/App.iconset/icon_${n}x${n}.png" >/dev/null
  sips -z "$((n*2))" "$((n*2))" build/icon.png --out "build/App.iconset/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns build/App.iconset -o build/App.icns
python -m PyInstaller --noconfirm --clean --windowed --onedir --name "$name" \
    --icon build/App.icns --osx-bundle-identifier com.rollingl.vredapimanager \
    --add-data 'tools/GUIDE.md:tools' --add-data 'tools/MAC.md:tools' \
    --add-data 'tools/lookup.py:tools' --add-data 'compare.py:.' \
    --copy-metadata PySide6-Essentials --copy-metadata shiboken6 \
    --copy-metadata keyring --copy-metadata certifi desktop.py
plist="$bundle/Contents/Info.plist"
version=$(python -c "from updater import VERSION; print(VERSION)")
plutil -replace CFBundleShortVersionString -string "$version" "$plist"
plutil -replace CFBundleVersion -string "$version" "$plist"
plutil -replace LSMinimumSystemVersion -string "12.0" "$plist"
codesign --force --sign - --timestamp=none "$bundle"
codesign --verify --deep --strict --verbose=2 "$bundle"
# A smoke test of the frozen executable with no host Python available on PATH.
env -u PYTHONPATH -u PYTHONHOME PATH=/usr/bin:/bin "$bundle/Contents/MacOS/$name" --smoke-test
arch=$(uname -m)
lipo "$bundle/Contents/MacOS/$name" -verify_arch "$arch"
zip="dist/VRED-API-Manager-macOS-$arch.zip"
ditto -c -k --sequesterRsrc --keepParent "$bundle" "$zip"
check=$(mktemp -d)
ditto -x -k "$zip" "$check"
codesign --verify --deep --strict "$check/$name.app"
env -u PYTHONPATH -u PYTHONHOME QT_QPA_PLATFORM=cocoa PATH=/usr/bin:/bin \
    "$check/$name.app/Contents/MacOS/$name" --smoke-test
(cd dist && shasum -a 256 "$(basename "$zip")" > "$(basename "$zip").sha256")
python test_upgrade_package.py "$zip"
