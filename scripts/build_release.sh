#!/bin/bash
# Build the portable Windows release zip (run on Linux).
#
# Needs: git, curl, unzip, python3 with pip and Pillow (Python 3.13
# recommended - pip evaluates the requirement markers with this Python),
# MinGW-w64
# (Debian/Ubuntu: apt install mingw-w64).
#
#   scripts/build_release.sh [VERSION]     -> dist/klipper-windows-VERSION.zip
set -e
VERSION=${1:-dev}
REPO=$(cd "$(dirname "$0")/.." && pwd)
WORK=$REPO/build
DIST=$REPO/dist
PKG=$WORK/klipper-windows

# Pinned upstream versions (the patches are made against these commits)
KLIPPER_URL=https://github.com/Klipper3d/klipper.git
KLIPPER_COMMIT=e6c3e65f
MOONRAKER_URL=https://github.com/Arksine/moonraker.git
MOONRAKER_COMMIT=b559b9a
FLUIDD_VERSION=v1.38.1
FLUIDD_CONFIG_URL=https://github.com/fluidd-core/fluidd-config.git
FLUIDD_CONFIG_COMMIT=807175d
PYTHON_VERSION=3.13.17       # NuGet package "python" (64-bit, no installer)
PIP=${PIP:-python3 -m pip}

clean_copy() {  # copy a directory without git/build/cache files
  mkdir -p "$2"; cp -a "$1/." "$2/"
  rm -rf "$2/.git"
  find "$2" \( -name __pycache__ -o -name "*.pyc" -o -name "*.so" \
            -o -name "*.o" \) -prune -exec rm -rf {} +
}
checkout() {  # url commit dir
  git clone -q "$1" "$3"
  git -C "$3" checkout -q "$2"
}

rm -rf "$WORK"; mkdir -p "$WORK/src" "$PKG" "$DIST"

echo "== Klipper $KLIPPER_COMMIT + Windows patch"
checkout $KLIPPER_URL $KLIPPER_COMMIT "$WORK/src/klipper"
git -C "$WORK/src/klipper" apply "$REPO/patches/klipper.patch"
KVER=$(git -C "$WORK/src/klipper" describe --tags --long --always $KLIPPER_COMMIT)
sh "$WORK/src/klipper/scripts/build-windows-chelper.sh"
mkdir -p "$PKG/klipper"
for d in klippy scripts config docs; do clean_copy "$WORK/src/klipper/$d" "$PKG/klipper/$d"; done
cp "$WORK/src/klipper/COPYING" "$WORK/src/klipper/README.md" "$PKG/klipper/"
echo "$KVER-windows-$VERSION" > "$PKG/klipper/klippy/.version"

echo "== Moonraker $MOONRAKER_COMMIT + Windows patch"
checkout $MOONRAKER_URL $MOONRAKER_COMMIT "$WORK/src/moonraker"
git -C "$WORK/src/moonraker" apply "$REPO/patches/moonraker.patch"
MVER=$(git -C "$WORK/src/moonraker" describe --tags --long --always $MOONRAKER_COMMIT)
mkdir -p "$PKG/moonraker"
for d in moonraker scripts; do clean_copy "$WORK/src/moonraker/$d" "$PKG/moonraker/$d"; done
cp "$WORK/src/moonraker/LICENSE" "$WORK/src/moonraker/README.md" "$PKG/moonraker/"
echo "$MVER-windows-$VERSION" > "$PKG/moonraker/moonraker/.version"

echo "== Fluidd $FLUIDD_VERSION and fluidd-config"
curl -sSfL -o "$WORK/fluidd.zip" \
  "https://github.com/fluidd-core/fluidd/releases/download/$FLUIDD_VERSION/fluidd.zip"
mkdir -p "$PKG/fluidd"; unzip -q "$WORK/fluidd.zip" -d "$PKG/fluidd"
# Polyfills for older browsers (Windows 7/8.1: Chromium 109, Firefox ESR 115)
python3 "$REPO/windows/patch_fluidd.py" "$PKG/fluidd" "$REPO/windows/fluidd/windows-polyfills.js"
checkout $FLUIDD_CONFIG_URL $FLUIDD_CONFIG_COMMIT "$WORK/src/fluidd-config"
mkdir -p "$PKG/fluidd-config"
cp "$WORK/src/fluidd-config/"{fluidd.cfg,client.cfg,LICENSE,README.md} "$PKG/fluidd-config/"

echo "== Python $PYTHON_VERSION (portable) + packages"
curl -sSfL -o "$WORK/python.nupkg" \
  "https://api.nuget.org/v3-flatcontainer/python/$PYTHON_VERSION/python.$PYTHON_VERSION.nupkg"
mkdir -p "$WORK/nupkg"; unzip -q "$WORK/python.nupkg" 'tools/*' -d "$WORK/nupkg"
mv "$WORK/nupkg/tools" "$PKG/python"
( cd "$PKG/python" && rm -rf include libs Lib/ensurepip Lib/venv Lib/pydoc_data \
    Lib/site-packages/pip Lib/site-packages/pip-*.dist-info )
cp "$REPO/windows/requirements-windows.txt" "$WORK/requirements.txt"
sed -i "s#^-r .*#-r $WORK/src/klipper/scripts/klippy-requirements-windows.txt#" "$WORK/requirements.txt"
$PIP install -q --disable-pip-version-check --target "$PKG/python/Lib/site-packages" \
  --platform win_amd64 --python-version "${PYTHON_VERSION%.*}" --implementation cp \
  --only-binary=:all: --no-compile -r "$WORK/requirements.txt"
rm -rf "$PKG/python/Lib/site-packages/bin" "$PKG/python/Lib/site-packages/include"

echo "== Precompile the Python files (faster first start on slow PCs)"
python3 -m compileall -q -j 0 --invalidation-mode checked-hash \
  "$PKG/python/Lib" "$PKG/klipper/klippy" "$PKG/moonraker/moonraker" > /dev/null || true

echo "== Launcher and programs"
mkdir -p "$PKG/windows" "$PKG/tools"
cp -a "$REPO/windows/." "$PKG/windows/"
python3 "$REPO/windows/make_icons.py" "$PKG/windows" "$PKG/fluidd/favicon.ico"
sh "$PKG/windows/stub/build_stubs.sh" "$PKG" > /dev/null
printf '@echo off\r\nrem G-code console for debugging (Klipper must be running)\r\ncd /d "%%~dp0.."\r\npython\\python.exe -E -s -X utf8 klipper\\scripts\\gcode_console.py %%*\r\npause\r\n' > "$PKG/tools/gcode_console.bat"
cp "$REPO/README.md" "$REPO/README.ru.md" "$REPO/LICENSE" "$PKG/"

echo "== Zip"
make_zip() {
cd "$WORK" && python3 - "$1" <<'PY'
import os, sys, zipfile
with zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for root, dirs, files in os.walk("klipper-windows"):
        dirs.sort()
        for f in sorted(files):
            z.write(os.path.join(root, f))
print(sys.argv[1], os.path.getsize(sys.argv[1]), "bytes")
PY
}
# Standard version: Klipper stops when the Fluidd window is closed
rm -f "$PKG/windows/defaults.json"
make_zip "$DIST/klipper-windows-$VERSION.zip"
# Tray version: icon next to the clock, Klipper stops only with "Exit"
printf '{\n  "tray": true,\n  "stop_on_window_close": false\n}\n' > "$PKG/windows/defaults.json"
make_zip "$DIST/klipper-windows-$VERSION-tray.zip"
