#!/bin/bash
# Build the NCAA 2K2 AppImage from an already-built binary (development helper).
# Usage: packaging/build_appimage.sh [path/to/ncaa2k2-gl] [output.AppImage]
# Needs: appimagetool, the runtime libs (libSDL2/libGLEW), and packaging/vmu.bin.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${1:-$ROOT/build/ncaa2k2}"
OUT="${2:-$ROOT/output/NCAA2K2Recomp-linux-x86_64-v$(cat "$ROOT/VERSION").AppImage}"
APPIMAGETOOL="${APPIMAGETOOL:-appimagetool}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

[ -x "$BIN" ] || { echo "error: $BIN not built" >&2; exit 1; }
mkdir -p "$WORK/AppDir/usr/bin" "$WORK/AppDir/usr/lib" "$WORK/AppDir/usr/share/ncaa2k2" \
         "$WORK/AppDir/usr/libexec/ncaa2k2"
cp "$BIN" "$WORK/AppDir/usr/bin/ncaa2k2-gl"
cp "$ROOT/packaging/AppRun" "$WORK/AppDir/AppRun"
cp "$ROOT/tools/extract_1st_read.py" "$WORK/AppDir/usr/libexec/ncaa2k2/"
cp "$ROOT/packaging/vmu.bin" "$WORK/AppDir/usr/share/ncaa2k2/vmu.bin"
cp "$ROOT/packaging/linux/ncaa2k2.desktop" "$WORK/AppDir/ncaa2k2.desktop"
cp "$ROOT/assets/icon.png" "$WORK/AppDir/ncaa2k2.png"
ln -s ncaa2k2.png "$WORK/AppDir/.DirIcon"

# Copy the runtime libraries the binary actually links against (SDL2 + GLEW).
for lib in $(ldd "$BIN" | awk '/libSDL2|libGLEW/ {print $3}'); do
    [ -f "$lib" ] && cp -L "$lib" "$WORK/AppDir/usr/lib/"
done

mkdir -p "$(dirname "$OUT")"
ARCH=x86_64 "$APPIMAGETOOL" --no-appstream "$WORK/AppDir" "$OUT"
echo "built $OUT"
