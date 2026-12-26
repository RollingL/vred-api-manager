#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $(uname) == Darwin ]] || { echo "This build requires macOS"; exit 1; }
name='VRED API Manager'
arch=$(uname -m)
target=${1:-$arch}
if [[ "$target" == universal2 ]]; then
    # Preserve both slices, so the final package can also be exercised on the Intel host.
    lipo "$(python -c 'import sys; print(sys.executable)')" -verify_arch arm64 x86_64
    arch=arm64
fi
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
python -m PyInstaller --target-arch "$target" --noconfirm --clean --windowed --onedir --name "$name" \
    --icon build/App.icns --osx-bundle-identifier com.rollingl.vredapimanager \
    --add-data 'tools/GUIDE.md:tools' --add-data 'tools/MAC.md:tools' \
    --add-data 'tools/lookup.py:tools' --add-data 'compare.py:.' \
    --copy-metadata PySide6-Essentials --copy-metadata shiboken6 \
    --copy-metadata certifi desktop.py
plist="$bundle/Contents/Info.plist"
version=$(python -c "from updater import VERSION; print(VERSION)")
plutil -replace CFBundleShortVersionString -string "$version" "$plist"
plutil -replace CFBundleVersion -string "$version" "$plist"
plutil -replace LSMinimumSystemVersion -string "12.0" "$plist"
codesign --force --sign - --timestamp=none "$bundle"
codesign --verify --deep --strict --verbose=2 "$bundle"
# A smoke test of the frozen executable with no host Python available on PATH.
env -u PYTHONPATH -u PYTHONHOME PATH=/usr/bin:/bin "$bundle/Contents/MacOS/$name" --smoke-test
lipo "$bundle/Contents/MacOS/$name" -verify_arch "$arch"
if [[ "$target" == universal2 ]]; then
    python - "$bundle" <<'PY'
from pathlib import Path
import subprocess, sys
count = 0
for path in Path(sys.argv[1]).rglob('*'):
    if not path.is_file() or path.is_symlink():
        continue
    with path.open('rb') as stream:
        magic = stream.read(4).hex()
    if magic in ('cafebabe','cafebabf','cffaedfe','feedfacf','cefaedfe','feedface'):
        subprocess.run(['lipo',str(path),'-verify_arch','arm64','x86_64'],check=True)
        count += 1
assert count > 20
print('Verified arm64 and x86_64 in',count,'Mach-O files')
PY
fi
zip="dist/VRED-API-Manager-macOS-$arch.zip"
ditto -c -k --sequesterRsrc --keepParent "$bundle" "$zip"
check=$(mktemp -d)
ditto -x -k "$zip" "$check"
codesign --verify --deep --strict "$check/$name.app"
env -u PYTHONPATH -u PYTHONHOME QT_QPA_PLATFORM=cocoa PATH=/usr/bin:/bin \
    "$check/$name.app/Contents/MacOS/$name" --smoke-test
(cd dist && shasum -a 256 "$(basename "$zip")" > "$(basename "$zip").sha256")
python test_upgrade_package.py "$zip"
