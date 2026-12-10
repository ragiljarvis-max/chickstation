#!/usr/bin/env python3
"""Fetch focal (Ubuntu 20.04, glibc 2.31) runtime libraries for the release bundle.

Maps each requested soname to its focal binary package, downloads the .deb,
extracts it into a staging tree and copies the library into --out.

Sonames owned by glibc itself are skipped on purpose: the target system
provides them, and bundling them would pin the wrong glibc.

Usage:
  fetch-focal-libs.py --out DIR SONAME [SONAME ...]
"""
from __future__ import annotations

import argparse
import gzip
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

MIRROR = "http://archive.ubuntu.com/ubuntu"
SUITES = ["focal", "focal-updates"]
COMPONENTS = ["main", "universe"]

GLIBC_OWNED = {
    "libc.so.6", "libm.so.6", "libpthread.so.0", "libdl.so.2", "librt.so.1",
    "libresolv.so.2", "libmvec.so.1", "libutil.so.1", "libanl.so.1",
    "libnsl.so.1", "ld-linux-x86-64.so.2",
}

# soname -> focal binary package
PACKAGES = {
    "libbrotlicommon.so.1": "libbrotli1",
    "libbrotlidec.so.1": "libbrotli1",
    "libbsd.so.0": "libbsd0",
    "libbz2.so.1.0": "libbz2-1.0",
    "libcap.so.2": "libcap2",
    "libcom_err.so.2": "libcom-err2",
    "libcrypt.so.1": "libcrypt1",
    "libdbus-1.so.3": "libdbus-1-3",
    "libexpat.so.1": "libexpat1",
    "libffi.so.8": "libffi7",
    "libfontconfig.so.1": "libfontconfig1",
    "libgcrypt.so.20": "libgcrypt20",
    "libgmp.so.10": "libgmp10",
    "libgnutls.so.30": "libgnutls30",
    "libgpg-error.so.0": "libgpg-error0",
    "libgssapi_krb5.so.2": "libgssapi-krb5-2",
    "libgthread-2.0.so.0": "libglib2.0-0",
    "libhogweed.so.6": "libhogweed5",
    "libidn2.so.0": "libidn2-0",
    "libk5crypto.so.3": "libkrb5-3",
    "libkeyutils.so.1": "libkeyutils1",
    "libkrb5.so.3": "libkrb5-3",
    "libkrb5support.so.0": "libkrb5-3",
    "liblz4.so.1": "liblz4-1",
    "liblzma.so.5": "liblzma5",
    "libmd.so.0": "libmd0",
    "libnettle.so.8": "libnettle7",
    "libnghttp2.so.14": "libnghttp2-14",
    "libp11-kit.so.0": "libp11-kit0",
    "libpsl.so.5": "libpsl5",
    "librtmp.so.1": "librtmp1",
    "libsasl2.so.2": "libsasl2-2",
    "libssh.so.4": "libssh-4",
    "libsystemd.so.0": "libsystemd0",
    "libtasn1.so.6": "libtasn1-6",
    "libunistring.so.5": "libunistring2",
    "libXau.so.6": "libxau6",
    "libXdmcp.so.6": "libxdmcp6",
    "libstdc++.so.6": "libstdc++6",
    "libgcc_s.so.1": "libgcc-s1",
    "libcrypto.so.1.1": "libssl1.1",
    "libssl.so.1.1": "libssl1.1",
    "libgssapi.so.3": "libgssapi3-heimdal",
    "libasn1.so.8": "libasn1-8-heimdal",
    "libhcrypto.so.4": "libhcrypto4-heimdal",
    "libheimbase.so.1": "libheimbase1-heimdal",
    "libhx509.so.5": "libhx509-5-heimdal",
    "libkrb5.so.26": "libkrb5-26-heimdal",
    "libroken.so.18": "libroken18-heimdal",
    "libwind.so.0": "libwind0-heimdal",
    "libheimntlm.so.0": "libheimntlm0-heimdal",
    "libxcb-cursor.so.0": "libxcb-cursor0",
    "libxcb-icccm.so.4": "libxcb-icccm4",
    "libxcb-image.so.0": "libxcb-image0",
    "libxcb-keysyms.so.1": "libxcb-keysyms1",
    "libxcb-render-util.so.0": "libxcb-render-util0",
    "libxcb-util.so.1": "libxcb-util1",
    "libxcb-xkb.so.1": "libxcb-xkb1",
    "libxkbcommon.so.0": "libxkbcommon0",
    "libxkbcommon-x11.so.0": "libxkbcommon-x11-0",
    "libuuid.so.1": "libuuid1",
}


def load_index() -> dict[str, tuple[str, str]]:
    """package name -> (version, filename) from the focal indexes."""
    out: dict[str, tuple[str, str]] = {}
    for suite in SUITES:
        for comp in COMPONENTS:
            url = f"{MIRROR}/dists/{suite}/{comp}/binary-amd64/Packages.gz"
            try:
                raw = urllib.request.urlopen(url, timeout=90).read()
            except Exception as exc:  # noqa: BLE001
                print(f"[warn] {suite}/{comp}: {exc}", file=sys.stderr)
                continue
            for block in gzip.decompress(raw).decode("utf-8", "replace").split("\n\n"):
                pkg = re.search(r"^Package: (.+)$", block, re.M)
                ver = re.search(r"^Version: (.+)$", block, re.M)
                fn = re.search(r"^Filename: (.+)$", block, re.M)
                if pkg and ver and fn and pkg.group(1) not in out:
                    out[pkg.group(1)] = (ver.group(1), fn.group(1))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--cache", default=".scratch/debs", type=Path)
    ap.add_argument("sonames", nargs="*")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    staging = args.out.parent / "_focal_stage"
    staging.mkdir(parents=True, exist_ok=True)
    args.cache.mkdir(parents=True, exist_ok=True)

    wanted = []
    for s in args.sonames:
        if s in GLIBC_OWNED:
            print(f"skip (glibc-owned): {s}")
        else:
            wanted.append(s)

    index = load_index()
    print(f"index: {len(index)} packages")

    # Group by package so each .deb is downloaded/extracted once.
    by_pkg: dict[str, list[str]] = {}
    unmapped = []
    for s in wanted:
        pkg = PACKAGES.get(s)
        if pkg:
            by_pkg.setdefault(pkg, []).append(s)
        else:
            unmapped.append(s)

    for s in unmapped:
        print(f"[unmapped] {s}")

    ok = 0
    for pkg, sonames in sorted(by_pkg.items()):
        entry = index.get(pkg)
        if not entry:
            print(f"[miss] package {pkg} not in focal index")
            continue
        ver, fn = entry
        deb = args.cache / f"{pkg}_{ver}_amd64.deb".replace(":", "_")
        if not deb.exists():
            try:
                urllib.request.urlretrieve(f"{MIRROR}/{fn}", deb)
            except Exception as exc:  # noqa: BLE001
                print(f"[fail] {pkg}: {exc}")
                continue
        subprocess.run(["dpkg-deb", "-x", str(deb), str(staging)],
                       check=False, capture_output=True)
        for s in sonames:
            hits = [p for p in staging.rglob(s) if p.is_file() or p.is_symlink()]
            if not hits:
                print(f"[miss] {s} not inside {pkg}")
                continue
            src = hits[0].resolve()
            dst = args.out / s
            shutil.copyfile(src, dst)
            os.chmod(dst, 0o644)
            ok += 1
    print(f"copied {ok}/{len(wanted)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
