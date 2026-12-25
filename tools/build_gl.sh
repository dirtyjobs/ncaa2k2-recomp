#!/bin/bash
# Build the windowed (SDL2 + OpenGL) binary build/ncaa2k2-gl.
# Nobara has the SDL2/GLEW runtime libraries but not the -devel headers and we have
# no root, so the headers are fetched as RPMs and unpacked into ~/devpkgs/root.
# The game objects stay the existing Debug build; only dcrecomp_core (small) is
# rebuilt with HAS_SDL2 + HAS_OPENGL and the target is relinked.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PK=$HOME/devpkgs
mkdir -p "$PK" && cd "$PK"
if [ ! -f "$PK/root/usr/include/SDL2/SDL.h" ] || [ ! -f "$PK/root/usr/include/GL/glew.h" ]; then
  dnf download --arch x86_64 SDL2-devel glew-devel
  mkdir -p root
  for r in SDL2-compat-devel-*.rpm sdl2-compat-devel-*.rpm glew-devel-*.rpm SDL2-devel-*.rpm; do
    [ -f "$r" ] && rpm2cpio "$r" | (cd root && cpio -idmu --quiet)
  done
fi
# Linker symlinks and the real soname files CMake's SDL2 config checks for
L=$PK/root/usr/lib64
ln -sf /usr/lib64/libSDL2-2.0.so.0.32000.0 "$L/libSDL2-2.0.so.0.32000.0" 2>/dev/null || true
ln -sf /usr/lib64/libSDL2-2.0.so.0.* "$L/libSDL2-2.0.so.0.3200.74" 2>/dev/null || true
ln -sf /usr/lib64/libSDL2-2.0.so.0.3200.74 "$L/libSDL2-2.0.so.0.3200.74" 2>/dev/null || true
ln -sf /usr/lib64/libSDL2-2.0.so.0.3200.74 "$L/libSDL2-2.0.so.0" 2>/dev/null || true
ln -sf /usr/lib64/libGLEW.so.2.2.0 "$L/libGLEW.so.2.2.0" 2>/dev/null || true
[ -e "$L/libGLEW.so.2.2.0" ] || ln -sf /usr/lib64/libGLEW.so.2.2 "$L/libGLEW.so.2.2.0"
# GLEW ships no CMake config on Fedora; provide the imported target the project uses.
if [ ! -f "$L/cmake/glew/GLEWConfig.cmake" ]; then
  mkdir -p "$L/cmake/glew"
  cat > "$L/cmake/glew/GLEWConfig.cmake" <<EOF
set(GLEW_FOUND TRUE)
if(NOT TARGET GLEW::GLEW)
  add_library(GLEW::GLEW INTERFACE IMPORTED)
  set_target_properties(GLEW::GLEW PROPERTIES
    INTERFACE_INCLUDE_DIRECTORIES "$PK/root/usr/include"
    INTERFACE_LINK_LIBRARIES "$PK/root/usr/lib64/libGLEW.so;/usr/lib64/libGL.so.1")
endif()
EOF
fi
cmake -S "$ROOT/dcrecomp" -B "$PK/dcbuild" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_FLAGS="-DGLEW_NO_GLU" \
  -DCMAKE_PREFIX_PATH="$PK/root/usr" \
  -DCMAKE_INCLUDE_PATH="$PK/root/usr/include" \
  -DCMAKE_LIBRARY_PATH="$PK/root/usr/lib64" > "$PK/cfg.log"
grep -E "SDL2:|OpenGL:" "$PK/cfg.log" || true
cmake --build "$PK/dcbuild" --target dcrecomp_core -j16
cd "$ROOT/build"
python3 - <<EOF
s = open("CMakeFiles/ncaa2k2.dir/link.txt").read()
s = s.replace("dcrecomp_build/libdcrecomp_core.a",
  "$PK/dcbuild/libdcrecomp_core.a -L$PK/root/usr/lib64 -Wl,-rpath,$PK/root/usr/lib64 -lSDL2 -lGLEW -lGL")
s = s.replace("-o ncaa2k2", "-o ncaa2k2-gl")
open("/tmp/link_gl.sh", "w").write("#!/bin/bash\n" + s + "\n")
EOF
bash /tmp/link_gl.sh
echo "built $ROOT/build/ncaa2k2-gl"
