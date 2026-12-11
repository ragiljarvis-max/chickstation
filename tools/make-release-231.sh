#!/usr/bin/env bash
# Assemble a relocatable DuckStation release bundle for glibc 2.31 (Ubuntu 20.04).
#
# Inputs:
#   build231/bin/chickstation-qt   the linked binary
#   deps231/qt/lib                Qt 6.9.3 (glibc floor 2.28)
#   deps231/lib                   non-Qt deps built with zig cc -target gnu2.31
#   .scratch/focalrt              focal runtime libs (tools/fetch-focal-libs.py)
#   .scratch/_focal_stage         focal .debs extracted by that script
#
# The point: every shared object must come from one of those trees, never from
# the build host (Ubuntu 24.04). libc/libm/libpthread/... are left to the target
# system on purpose.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:?usage: $0 <version>}"
NAME="ChickStation-${VERSION}-glibc2.31"
OUTROOT="${REPO}/hasil/V${VERSION}"
STAGE="${OUTROOT}/${NAME}"

BIN="${REPO}/build231/bin/chickstation-qt"
QTLIB="${REPO}/deps231/qt/lib"
DEPLIB="${REPO}/deps231/lib"
FOCALRT="${REPO}/.scratch/focalrt"
FOCALSTAGE="${REPO}/.scratch/_focal_stage/usr/lib/x86_64-linux-gnu"
BUNDLELIBS="${REPO}/.scratch/bundlelibs"

[ -x "${BIN}" ] || { echo "error: ${BIN} missing" >&2; exit 1; }

echo "==> staging ${STAGE}"
rm -rf "${STAGE}"
mkdir -p "${STAGE}"/{bin,lib,plugins,resources,share/translations}

cp "${BIN}" "${STAGE}/bin/"
strip "${STAGE}/bin/chickstation-qt" 2>/dev/null || true

# Search order matters: ours first, then focal, never the host.
SRC_DIRS=("${QTLIB}" "${DEPLIB}" "${FOCALRT}" "${FOCALSTAGE}" "${BUNDLELIBS}")

find_lib() { # soname -> path
  local so="$1" d
  for d in "${SRC_DIRS[@]}"; do
    [ -d "${d}" ] || continue
    if [ -e "${d}/${so}" ]; then
      echo "${d}/${so}"
      return 0
    fi
  done
  return 1
}

copy_lib() { # soname
  local so="$1" src real
  src="$(find_lib "${so}")" || return 1
  if [ -L "${src}" ]; then
    real="$(readlink -f "${src}")"
    cp -f "${real}" "${STAGE}/lib/$(basename "${real}")"
    ln -sf "$(basename "${real}")" "${STAGE}/lib/${so}"
  else
    cp -f "${src}" "${STAGE}/lib/${so}"
  fi
}

echo "==> copying the transitive closure"
export LD_LIBRARY_PATH="${QTLIB}:${DEPLIB}:${FOCALRT}:${FOCALSTAGE}:${BUNDLELIBS}"
queue=()
while read -r so; do queue+=("${so}"); done < <(ldd "${BIN}" | awk '/=> \//{print $1}')
seen=" "
copied=0
missing=0
while [ ${#queue[@]} -gt 0 ]; do
  so="${queue[0]}"
  queue=("${queue[@]:1}")
  case "${seen}" in *" ${so} "*) continue ;; esac
  seen="${seen}${so} "
  [ -e "${STAGE}/lib/${so}" ] && continue
  if copy_lib "${so}"; then
    copied=$((copied + 1))
    while read -r dep; do queue+=("${dep}"); done < <(ldd "${STAGE}/lib/${so}" 2>/dev/null | awk '/=> \//{print $1}')
  else
    case "${so}" in
      libc.so.6 | libm.so.6 | libpthread.so.0 | libdl.so.2 | librt.so.1 | libresolv.so.2 | ld-linux-x86-64.so.2)
        ;; # provided by the target glibc
      *)
        echo "  [warn] unresolved: ${so}"
        missing=$((missing + 1))
        ;;
    esac
  fi
done
echo "    copied ${copied} libraries, unresolved ${missing}"

echo "==> Qt plugins"
for p in platforms imageformats iconengines platforminputcontexts wayland-shell-integration wayland-decoration-client; do
  [ -d "${QTLIB}/../plugins/${p}" ] || continue
  mkdir -p "${STAGE}/plugins/${p}"
  cp -a "${QTLIB}/../plugins/${p}/." "${STAGE}/plugins/${p}/" 2>/dev/null || true
done

# Plugins have their OWN dependency closure (libqxcb.so needs libQt6XcbQpa and
# the whole xcb stack) that ldd on the main binary never reveals -- that is
# exactly why the xcb plugin failed to load on the target. Scan every copied
# plugin and pull in anything missing.
for f in "${STAGE}"/plugins/*/*.so; do
  [ -f "${f}" ] || continue
  while read -r dep; do
    case " ${seen} " in *" ${dep} "*) continue ;; esac
    seen="${seen}${dep} "
    [ -e "${STAGE}/lib/${dep}" ] && continue
    if copy_lib "${dep}"; then
      copied=$((copied + 1))
      while read -r sub; do queue+=("${sub}"); done < <(ldd "${STAGE}/lib/${dep}" 2>/dev/null | awk '/=> \//{print $1}')
    fi
  done < <(ldd "${f}" 2>/dev/null | awk '/=> \//{print $1}')
done
echo "    after plugin closure: ${copied} libraries total"

echo "==> resources / translations"
# DuckStation resolves resources as <dir-of-exe>/resources. Inside an AppImage
# the exe sits in squashfs-root/bin, so resources must live NEXT TO the binary,
# not at the AppDir root. Ship both to be safe.
cp -a "${REPO}/build231/bin/resources" "${STAGE}/bin/resources"
cp -a "${REPO}/build231/bin/resources" "${STAGE}/resources"
# Same rule for translations: the Qt frontend loads them from
# <dir-of-exe>/translations (applicationDirPath()/translations). Ship both the
# app's own .qm files (bin/translations) and Qt's, next to the binary AND at
# the conventional share/ location.
mkdir -p "${STAGE}/bin/translations"
cp -a "${REPO}/build231/bin/translations/." "${STAGE}/bin/translations/" 2>/dev/null || true
cp -a "${QTLIB}/../translations/." "${STAGE}/bin/translations/" 2>/dev/null || true
cp -a "${STAGE}/bin/translations" "${STAGE}/share/translations" 2>/dev/null || true

echo "==> launcher"
cat > "${STAGE}/chickstation-qt.sh" <<'LAUNCHER'
#!/bin/sh
# Relocatable launcher: keeps the host's newer libraries out of the process.
HERE="$(cd "$(dirname "$0")" && pwd)"
export LD_LIBRARY_PATH="${HERE}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
export QT_PLUGIN_PATH="${HERE}/plugins"
export QT_QPA_PLATFORM_PLUGIN_PATH="${HERE}/plugins/platforms"
exec "${HERE}/bin/chickstation-qt" "$@"
LAUNCHER
chmod +x "${STAGE}/chickstation-qt.sh"

echo "==> glibc floor check"
MAXFLOOR=0
worst=""
for f in "${STAGE}/bin/chickstation-qt" "${STAGE}"/lib/*.so*; do
  [ -f "${f}" ] || continue
  v="$(python3 "${REPO}/tools/glibc_floor.py" --max "${f}" 2>/dev/null || echo 0)"
  # versions are dotted, compare numerically component-wise (2.4 < 2.31)
  if awk -v a="${v}" -v b="${MAXFLOOR}" 'BEGIN{split(a,x,".");split(b,y,".");exit !((x[1]+0)>(y[1]+0) || ((x[1]+0)==(y[1]+0) && (x[2]+0)>(y[2]+0)))}'; then
    MAXFLOOR="${v}"
    worst="$(basename "${f}")"
  fi
done
echo "    highest glibc symbol version: ${MAXFLOOR} (from ${worst})"
if awk -v a="${MAXFLOOR}" 'BEGIN{split(a,x,".");exit !((x[1]+0)>2 || ((x[1]+0)==2 && (x[2]+0)>31))}'; then
  echo "    ERROR: bundle exceeds the glibc 2.31 ceiling" >&2
  exit 1
fi

echo "==> archive"
tar --zstd -cf "${OUTROOT}/${NAME}.tar.zst" -C "${OUTROOT}" "${NAME}"

echo "==> AppImage"
APPDIR="${OUTROOT}/.appdir-tmp"
rm -rf "${APPDIR}"
mkdir -p "${APPDIR}"
cp -a "${STAGE}/bin" "${STAGE}/lib" "${STAGE}/plugins" "${STAGE}/resources" "${STAGE}/share" "${APPDIR}/"
cp "${STAGE}/chickstation-qt.sh" "${APPDIR}/AppRun"
chmod +x "${APPDIR}/AppRun"
cp "${REPO}/scripts/packaging/org.chickstation.ChickStation.desktop" "${APPDIR}/"
cp "${REPO}/scripts/packaging/org.chickstation.ChickStation.png" "${APPDIR}/"
APIT="${APIT:-$HOME/projects/sora/.tools/appimagetool}"
if [ -x "${APIT}" ]; then
  env -u LD_LIBRARY_PATH "${APIT}" --no-appstream "${APPDIR}" "${OUTROOT}/${NAME}.AppImage"
fi
rm -rf "${APPDIR}"

( cd "${OUTROOT}" && sha256sum "${NAME}.tar.zst" "${NAME}.AppImage" > SHA256SUMS )

cat > "${OUTROOT}/BUILD-INFO.txt" <<INFO
ChickStation ${VERSION} - glibc 2.31 (Ubuntu 20.04) build
=========================================================
upstream      : https://github.com/stenzek/duckstation
git commit    : $(cd "${REPO}" && git rev-parse HEAD)
Qt            : 6.9.3 (prebuilt; libQt6Core glibc floor 2.28)
toolchain     : zig cc / zig c++ -target x86_64-linux-gnu.2.31
C++ stdlib    : libstdc++ 9 headers (focal) + focal libstdc++6 runtime
runtime libs  : focal packages, fetched by tools/fetch-focal-libs.py
glibc ceiling : ${MAXFLOOR} (max symbol version referenced)
build date    : $(date -u +'%Y-%m-%d %H:%M UTC')
build host    : $(. /etc/os-release && echo "${PRETTY_NAME}")

Run:
  ./chickstation-qt.sh

Verify the floor yourself:
  python3 tools/glibc_floor.py --max lib/libQt6Core.so.6
INFO

echo "==> done"
echo "    bundle : ${STAGE}"
echo "    archive: ${OUTROOT}/${NAME}.tar.zst"
[ -f "${OUTROOT}/${NAME}.AppImage" ] && echo "    appimage: ${OUTROOT}/${NAME}.AppImage"
du -sh "${STAGE}" "${OUTROOT}/${NAME}.tar.zst"
