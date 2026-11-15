#!/usr/bin/env python3
"""glibc_floor.py — hitung floor glibc sebuah ELF dari rantai Verneed.

Host minimal sering tidak punya ``objdump``/``readelf`` (skill pyside6-desktop-app
§4), jadi parser ini ditulis sendiri dan TIDAK bergantung pada binutils.

Yang dibaca hanya versi yang benar-benar **direferensikan** (Verneed/Vernaux),
bukan semua string ``GLIBC_*`` di file: string table bisa memuat versi tinggi
yang tidak dipakai (``libc.so.6`` mendefinisikan 2.38 tapi hanya mereferensikan
2.3).

Layout Vernaux (lihat ``tools/elfread.py`` untuk detail jebakan offset):

    Verneed  : vn_version@0(u16) vn_cnt@2(u16) vn_file@4(u32)
               vn_aux@8(u32) vn_next@12(u32)          -> 16 byte
    Vernaux  : vna_hash@0(u32) vna_flags@4(u16) vna_other@6(u16)
               vna_name@8(u32) vna_next@12(u32)       -> 16 byte

Pakai:
    python3 tools/glibc_floor.py FILE [FILE ...]      # floor per file
    python3 tools/glibc_floor.py --max FILE ...       # satu angka (0 bila tak ada)
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from elfread import MAX_CHAIN, ElfError, cstring, open_elf  # noqa: E402

VERNEED_RE = re.compile(r"GLIBC_(\d+)\.(\d+)")


@dataclass(frozen=True, slots=True)
class FloorResult:
    """Hasil pemindaian satu file."""

    path: Path
    floor: tuple[int, int] | None
    versions: tuple[tuple[int, int], ...]
    referenced: int

    @property
    def text(self) -> str:
        """Floor sebagai ``"2.31"``; ``"-"`` bila tidak mereferensikan glibc."""
        return "-" if self.floor is None else f"{self.floor[0]}.{self.floor[1]}"


def referenced_versions(elf) -> list[str]:
    """Semua nama versi yang direferensikan (``GLIBC_2.17``, ``GLIBCXX_3.4.21``, ...)."""
    window = elf.verneed_window()
    if window is None:
        return []
    section, dynstr = window
    names: list[str] = []
    cursor = 0
    for _ in range(MAX_CHAIN):
        if cursor + 16 > len(section):
            break
        vn_cnt = int.from_bytes(section[cursor + 2:cursor + 4], "little")
        vn_aux = int.from_bytes(section[cursor + 8:cursor + 12], "little")
        vn_next = int.from_bytes(section[cursor + 12:cursor + 16], "little")
        aux = cursor + vn_aux
        for _aux_index in range(min(vn_cnt, MAX_CHAIN)):
            if aux + 16 > len(section):
                break
            name_offset = int.from_bytes(section[aux + 8:aux + 12], "little")
            aux_next = int.from_bytes(section[aux + 12:aux + 16], "little")
            names.append(cstring(dynstr, name_offset))
            if not aux_next:
                break
            aux += aux_next
        if not vn_next:
            break
        cursor += vn_next
    return names


def floor_of(path: str | Path) -> FloorResult:
    """Hitung floor glibc satu file ELF.

    File yang tidak punya tabel versi (mis. binary Go statis) atau tidak
    mereferensikan ``GLIBC_*`` sama sekali menghasilkan ``floor=None``.
    """
    elf = open_elf(path)
    names = referenced_versions(elf)
    found: set[tuple[int, int]] = set()
    for name in names:
        match = VERNEED_RE.fullmatch(name)
        if match:
            found.add((int(match.group(1)), int(match.group(2))))
    versions = tuple(sorted(found))
    floor = versions[-1] if versions else None
    return FloorResult(elf.path, floor, versions, len(names))


def parse_version(text: str) -> tuple[int, int]:
    """``"2.31"`` -> ``(2, 31)``."""
    match = re.fullmatch(r"(\d+)\.(\d+)", text.strip())
    if not match:
        raise ValueError(f"versi tidak valid: {text!r} (contoh: 2.31)")
    return int(match.group(1)), int(match.group(2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="glibc_floor.py",
        description="Hitung floor glibc ELF dari rantai Verneed (tanpa binutils).",
    )
    parser.add_argument("files", nargs="+", metavar="FILE")
    parser.add_argument(
        "--max", action="store_true",
        help="print satu angka floor tertinggi (0 bila tidak ada referensi glibc)",
    )
    parser.add_argument("--all", action="store_true", help="print semua versi yang direferensikan")
    args = parser.parse_args(argv)

    results: list[FloorResult] = []
    for name in args.files:
        try:
            results.append(floor_of(name))
        except ElfError as error:
            print(f"{name}: ERROR {error}", file=sys.stderr)
            return 2

    if args.max:
        floors = [result.floor for result in results if result.floor is not None]
        print(f"{max(floors)[0]}.{max(floors)[1]}" if floors else "0")
        return 0

    for result in results:
        extra = ""
        if args.all and result.versions:
            extra = "  " + " ".join(f"{a}.{b}" for a, b in result.versions)
        print(f"{result.text:>6}  {result.path}{extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
