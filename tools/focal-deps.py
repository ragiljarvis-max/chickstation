#!/usr/bin/env python3
"""Fetch focal (Ubuntu 20.04, glibc 2.31) .deb packages and extract them into a prefix.

Reads Packages indexes, resolves the newest version of each requested binary
package, downloads from archive.ubuntu.com, extracts with dpkg-deb -x.

Usage:
  focal-deps.py --prefix DIR --index a.gz [--index b.gz ...] PKG [PKG ...]
  focal-deps.py --list-index
"""
from __future__ import annotations

import argparse
import gzip
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

MIRROR = "http://archive.ubuntu.com/ubuntu"
SUITES = {
    "main": f"{MIRROR}/dists/focal/main/binary-amd64/Packages.gz",
    "updates": f"{MIRROR}/dists/focal-updates/main/binary-amd64/Packages.gz",
    "universe": f"{MIRROR}/dists/focal/universe/binary-amd64/Packages.gz",
    "updates-universe": f"{MIRROR}/dists/focal-updates/universe/binary-amd64/Packages.gz",
}


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)


def load_index(path: Path) -> dict[str, dict[str, str]]:
    """Parse a Packages.gz into {package: newest stanza}."""
    out: dict[str, dict[str, str]] = {}
    with gzip.open(path, "rt", errors="replace") as f:
        stanza: dict[str, str] = {}
        for line in f:
            line = line.rstrip("\n")
            if not line:
                if stanza.get("Package"):
                    name = stanza["Package"]
                    prev = out.get(name)
                    if prev is None or stanza.get("Version", "") > prev.get("Version", ""):
                        out[name] = stanza
                stanza = {}
                continue
            if line[0] in " \t" or ":" not in line:
                continue
            k, _, v = line.partition(":")
            stanza[k] = v.strip()
    if stanza.get("Package"):
        out.setdefault(stanza["Package"], stanza)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default=str(Path.home() / "projects/duckstation/deps231"))
    ap.add_argument("--cache", default=str(Path.home() / "projects/duckstation/.scratch/debs"))
    ap.add_argument("--index", action="append", default=None,
                    help="suites to use: main updates universe updates-universe")
    ap.add_argument("--list-index", action="store_true")
    ap.add_argument("packages", nargs="*")
    args = ap.parse_args(argv)

    suites = args.index or ["main", "updates"]
    cache = Path(args.cache)
    prefix = Path(args.prefix)

    indexes: dict[str, dict[str, dict[str, str]]] = {}
    for s in suites:
        url = SUITES[s]
        dest = cache / f"Packages-{s}.gz"
        print(f"[index] {s} <- {url}", flush=True)
        download(url, dest)
        indexes[s] = load_index(dest)

    if args.list_index:
        names = set().union(*[set(i) for i in indexes.values()])
        print(f"{len(names)} packages")
        return 0

    merged: dict[str, dict[str, str]] = {}
    for s in suites:  # later suites win (updates over main)
        for name, stanza in indexes[s].items():
            merged[name] = stanza

    missing = []
    for pkg in args.packages:
        st = merged.get(pkg)
        if not st:
            missing.append(pkg)
            continue
        fn = st["Filename"]
        ver = st.get("Version", "?")
        dest = cache / os.path.basename(fn)
        url = f"{MIRROR}/{fn}"
        print(f"[get] {pkg} {ver} -> {dest.name}", flush=True)
        download(url, dest)
        print(f"[x]   {pkg}", flush=True)
        subprocess.run(["dpkg-deb", "-x", str(dest), str(prefix)], check=True)

    if missing:
        print(f"MISSING: {' '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
