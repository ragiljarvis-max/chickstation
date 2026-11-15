#!/usr/bin/env bash
# Build the remaining non-Qt deps against glibc 2.31 with zig cc.
set -euo pipefail

PREFIX="$HOME/projects/duckstation/deps231"
SRC="$HOME/projects/duckstation/.scratch/src"
JOBS="$(nproc)"
export PATH="$HOME/tools/bu231/bin:$HOME/.local/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/tools/bu231/lib"
export CC="$HOME/tools/bin/zcc231"
export CXX="$HOME/tools/bin/zcxx231"
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig"
export CMAKE_PREFIX_PATH="$PREFIX"

mkdir -p "$SRC"

fetch() { # name url
  local n="$1" u="$2" f="$SRC/$1.tar.gz"
  [ -d "$SRC/$n" ] && return 0
  [ -f "$f" ] || curl -fsSL --retry 3 -o "$f" "$u"
  mkdir -p "$SRC/$n"
  tar -xzf "$f" -C "$SRC/$n" --strip-components=1
}

cfg() { # name src extra...
  local n="$1" d="$2"; shift 2
  echo "=== configure $n ==="
  cmake -S "$d" -B "$d/build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DCMAKE_C_COMPILER="$CC" -DCMAKE_CXX_COMPILER="$CXX" \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    "$@" >"$SRC/$n.cmake.log" 2>&1 || { tail -n 25 "$SRC/$n.cmake.log"; return 1; }
  cmake --build "$d/build" -j"$JOBS" >"$SRC/$n.build.log" 2>&1 || { tail -n 25 "$SRC/$n.build.log"; return 1; }
  cmake --install "$d/build" >"$SRC/$n.install.log" 2>&1 || { tail -n 15 "$SRC/$n.install.log"; return 1; }
  echo "ok $n"
}

case "${1:-all}" in
  plutosvg)
    fetch plutosvg https://github.com/sammycage/plutosvg/archive/refs/tags/v0.0.8.tar.gz
    cfg plutosvg "$SRC/plutosvg" -DPLUTOSVG_ENABLE_TESTS=OFF -DPLUTOSVG_BUILD_EXAMPLES=OFF -DBUILD_SHARED_LIBS=ON
    ;;
  discordrpc)
    fetch discordrpc https://github.com/discord/discord-rpc/archive/refs/tags/v3.4.0.tar.gz
    cfg discordrpc "$SRC/discordrpc" -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DBUILD_EXAMPLES=OFF -DBUILD_SHARED_LIBS=ON -DCMAKE_CXX_STANDARD=17
    ;;
  spirvcross)
    fetch spirvcross https://github.com/KhronosGroup/SPIRV-Cross/archive/refs/heads/main.tar.gz
    cfg spirvcross "$SRC/spirvcross" -DSPIRV_CROSS_SHARED=ON -DSPIRV_CROSS_STATIC=OFF \
        -DSPIRV_CROSS_CLI=OFF -DSPIRV_CROSS_ENABLE_TESTS=OFF -DSPIRV_CROSS_FORCE_PIC=ON
    ;;
  sdl3)
    fetch sdl3 https://github.com/libsdl-org/SDL/releases/download/release-3.4.20/SDL3-3.4.20.tar.gz
    cfg sdl3 "$SRC/sdl3" -DSDL_SHARED=ON -DX11_INCLUDE_DIR="$PREFIX/include" -DX11_X11_INCLUDE_PATH="$PREFIX/include" -DX11_X11_LIB="$PREFIX/lib/libX11.so" -DSDL_STATIC=OFF -DSDL_TESTS=OFF \
        -DSDL_INSTALL_TESTS=OFF -DSDL_EXAMPLES=OFF -DCMAKE_C_STANDARD=11
    ;;
  shaderc)
    fetch shaderc https://github.com/google/shaderc/archive/refs/tags/v2026.3.tar.gz
    cfg shaderc "$SRC/shaderc" -DSHADERC_SKIP_TESTS=ON -DSHADERC_SKIP_EXAMPLES=ON -DSHADERC_SKIP_COPYRIGHT_CHECK=ON -DSHADERC_ENABLE_SHARED_CRT=OFF -DBUILD_SHARED_LIBS=ON
    ;;
  all)
    "$0" plutosvg
    "$0" discordrpc
    "$0" spirvcross
    "$0" sdl3
    ;;
  *) echo "usage: $0 {plutosvg|discordrpc|spirvcross|sdl3|all}"; exit 1 ;;
esac
