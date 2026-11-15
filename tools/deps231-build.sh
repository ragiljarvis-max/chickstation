#!/usr/bin/env bash
# Build non-Qt dependencies for DuckStation against glibc 2.31 using zig cc.
set -euo pipefail

PREFIX="${PREFIX:-$HOME/projects/duckstation/deps231}"
SRC="${SRC:-$HOME/projects/duckstation/.scratch/src}"
JOBS="${JOBS:-$(nproc)}"
export PATH="$HOME/tools/root/usr/bin:$HOME/.local/bin:$PATH"
export CC="$HOME/tools/bin/zcc231"
export CXX="$HOME/tools/bin/zcxx231"
export AR="$HOME/tools/bin/arzig"
export CMAKE_PREFIX_PATH="$PREFIX"
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig:$PREFIX/share/pkgconfig"

mkdir -p "$SRC" "$PREFIX"

fetch() { # name url
  local n="$1" u="$2"
  if [ ! -d "$SRC/$n" ]; then
    local ext="${u##*.}"
    local f="$SRC/$n.$ext"
    [ -f "$f" ] || curl -fsSL --retry 3 -o "$f" "$u"
    mkdir -p "$SRC/$n"
    case "$ext" in
      xz)  tar -xJf "$f" -C "$SRC/$n" --strip-components=1 ;;
      gz)  tar -xzf "$f" -C "$SRC/$n" --strip-components=1 ;;
      zip) python3 -c "import zipfile,sys;zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$f" "$SRC/$n" ;;
      bz2) tar -xjf "$f" -C "$SRC/$n" --strip-components=1 ;;
    esac
  fi
}

build_cmake() { # name srcdir extra...
  local n="$1" d="$2"; shift 2
  echo "=== building $n ==="
  cmake -S "$d" -B "$d/build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DCMAKE_C_COMPILER="$CC" -DCMAKE_CXX_COMPILER="$CXX" \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DBUILD_SHARED_LIBS=ON \
    "$@" >"$d/cmake.log" 2>&1 || { tail -30 "$d/cmake.log"; return 1; }
  cmake --build "$d/build" -j"$JOBS" >"$d/build.log" 2>&1 || { tail -30 "$d/build.log"; return 1; }
  cmake --install "$d/build" >"$d/install.log" 2>&1 || { tail -20 "$d/install.log"; return 1; }
  echo "ok: $n"
}
