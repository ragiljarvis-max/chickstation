#!/usr/bin/env python3
"""elfread.py — pembacaan ELF minimal tanpa binutils (dipakai alat packaging).

Host build bisa tidak punya ``objdump``/``readelf`` (skill pyside6-desktop-app
§4), jadi alat di ``tools/`` membaca ELF sendiri. Semua logika yang mudah salah
dikumpulkan di sini supaya hanya ada SATU versi:

- **Rantai Verneed**: ``vna_hash`` adalah uint32 → ``vna_name`` @+8, ``vna_next``
  @+12 (uint32). Membacanya sebagai dua uint16 menghentikan rantai setelah satu
  entri dan floor jadi salah rendah.
- **DT_STRTAB / DT_VERNEED / DT_NEEDED berisi ALAMAT VIRTUAL**, bukan offset
  file. Nilai itu harus dipetakan lewat segmen ``PT_LOAD``; memakai angka
  mentahnya sebagai offset menghasilkan nama sampah pada binary ber-relokasi.
- **Binary bisa di-strip**: tanpa section header table, ``.dynamic`` tetap bisa
  ditemukan lewat ``PT_DYNAMIC``. Alat yang hanya membaca section header akan
  melaporkan "tidak ada" untuk file yang justru paling perlu diperiksa.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

ELF_MAGIC = b"\x7fELF"

SHT_DYNAMIC = 6
SHT_GNU_VERNEED = 0x6FFFFFFE

PT_LOAD = 1
PT_DYNAMIC = 2

DT_NULL = 0
DT_NEEDED = 1
DT_STRTAB = 5
DT_STRSZ = 10
DT_VERNEED = 0x6FFFFFFE
DT_VERNEEDNUM = 0x6FFFFFFF

#: Batas iterasi rantai — melindungi dari file rusak (loop tak berujung).
MAX_CHAIN = 4096


class ElfError(ValueError):
    """File bukan ELF yang bisa dibaca, atau strukturnya rusak."""


@dataclass(frozen=True, slots=True)
class Elf:
    """Satu file ELF yang sudah dipetakan struktur dasarnya."""

    path: Path
    data: bytes
    is64: bool
    #: (vaddr, file_offset, file_size) untuk setiap PT_LOAD.
    loads: tuple[tuple[int, int, int], ...]
    #: (offset, size) section table; kosong bila tidak ada (stripped total).
    sections: tuple[tuple[int, int, int, int, int, int], ...]
    #: (offset, size) tabel section header mentah untuk lookup sh_link.
    dynamic: tuple[int, int] | None

    def vaddr_to_offset(self, address: int) -> int | None:
        """Petakan alamat virtual ke offset file lewat PT_LOAD."""
        for vaddr, offset, filesz in self.loads:
            if vaddr <= address < vaddr + max(filesz, 1):
                return offset + (address - vaddr)
        return None

    def read_vaddr(self, address: int, size: int) -> bytes | None:
        offset = self.vaddr_to_offset(address)
        if offset is None:
            return None
        return self.data[offset:offset + size]

    def dynamic_entries(self) -> list[tuple[int, int]]:
        """Entri ``.dynamic`` (tag, value) — lewat section atau PT_DYNAMIC."""
        if self.dynamic is None:
            return []
        entry_size = 16 if self.is64 else 8
        offset, size = self.dynamic
        entries: list[tuple[int, int]] = []
        for index in range(size // entry_size):
            base = offset + index * entry_size
            if base + entry_size > len(self.data):
                break
            if self.is64:
                tag = _u64(self.data, base)
                value = _u64(self.data, base + 8)
            else:
                tag = _u32(self.data, base)
                value = _u32(self.data, base + 4)
            if tag == DT_NULL:
                break
            entries.append((tag, value))
        return entries

    def dynamic_value(self, tag: int, default: int = 0) -> int:
        return next((value for entry_tag, value in self.dynamic_entries() if entry_tag == tag), default)

    def dynstr(self) -> bytes:
        """Isi ``.dynstr`` (dipetakan lewat alamat virtual DT_STRTAB)."""
        address = self.dynamic_value(DT_STRTAB)
        if not address:
            return b""
        size = self.dynamic_value(DT_STRSZ)
        if not size:
            offset = self.vaddr_to_offset(address)
            if offset is None:
                return b""
            return self.data[offset:]
        return self.read_vaddr(address, size) or b""

    def needed(self) -> list[str]:
        """Daftar ``DT_NEEDED`` (soname), urut seperti di file."""
        table = self.dynstr()
        if not table:
            return []
        names: list[str] = []
        for tag, value in self.dynamic_entries():
            if tag != DT_NEEDED or value >= len(table):
                continue
            name = cstring(table, value)
            if name:
                names.append(name)
        return names

    def verneed_window(self) -> tuple[bytes, bytes] | None:
        """(bytes Verneed, bytes dynstr) untuk parsing rantai versi.

        Dicari lewat section ``.gnu.version_r`` dulu; kalau binary di-strip
        (tidak ada section header), lewat ``DT_VERNEED`` + ``DT_VERNEEDNUM``.
        Window diambil sampai akhir segmen PT_LOAD yang memuatnya, supaya rantai
        ``vn_next``/``vna_next`` relatif tetap bisa diikuti.
        """
        for index, (_, sh_type, sh_offset, sh_size, sh_link, _) in enumerate(self.sections):
            if sh_type != SHT_GNU_VERNEED:
                continue
            if sh_link >= len(self.sections):
                raise ElfError("sh_link .gnu.version_r di luar tabel")
            _, _, str_offset, str_size, _, _ = self.sections[sh_link]
            return self.data[sh_offset:sh_offset + sh_size], self.data[str_offset:str_offset + str_size]

        address = self.dynamic_value(DT_VERNEED)
        if not address:
            return None
        count = self.dynamic_value(DT_VERNEEDNUM)
        offset = self.vaddr_to_offset(address)
        if offset is None:
            return None
        end = len(self.data)
        for vaddr, seg_offset, filesz in self.loads:
            if seg_offset <= offset < seg_offset + max(filesz, 1):
                end = min(len(self.data), seg_offset + filesz)
                break
        # Verneed minimal 16 byte/entri; sisakan ruang walau VERNEEDNUM 0.
        span = max(16 * max(count, 1), 16)
        window = self.data[offset:max(end, offset + span)]
        return window, self.dynstr()


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


def cstring(data: bytes, offset: int) -> str:
    """String NUL-terminated di ``offset`` ('' bila di luar jangkauan)."""
    if offset < 0 or offset >= len(data):
        return ""
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    return data[offset:end].decode("utf-8", "replace")


def _sections(data: bytes, is64: bool) -> tuple[tuple[int, int, int, int, int, int], ...]:
    """(sh_name, sh_type, sh_offset, sh_size, sh_link, sh_entsize) per section."""
    if is64:
        shoff, shentsize, shnum = _u64(data, 0x28), _u16(data, 0x3A), _u16(data, 0x3C)
    else:
        shoff, shentsize, shnum = _u32(data, 0x20), _u16(data, 0x2E), _u16(data, 0x30)
    if not shoff or not shnum or not shentsize:
        return ()
    headers: list[tuple[int, int, int, int, int, int]] = []
    for index in range(shnum):
        base = shoff + index * shentsize
        if base + shentsize > len(data):
            raise ElfError("section header table terpotong")
        sh_name = _u32(data, base)
        sh_type = _u32(data, base + 4)
        if is64:
            sh_offset = _u64(data, base + 24)
            sh_size = _u64(data, base + 32)
            sh_link = _u32(data, base + 40)
            sh_entsize = _u64(data, base + 56)
        else:
            sh_offset = _u32(data, base + 16)
            sh_size = _u32(data, base + 20)
            sh_link = _u32(data, base + 24)
            sh_entsize = _u32(data, base + 36)
        headers.append((sh_name, sh_type, sh_offset, sh_size, sh_link, sh_entsize))
    return tuple(headers)


def _loads(data: bytes, is64: bool) -> tuple[tuple[int, int, int], ...]:
    phoff = _u64(data, 0x20) if is64 else _u32(data, 0x1C)
    phentsize = _u16(data, 0x36) if is64 else _u16(data, 0x2A)
    phnum = _u16(data, 0x38) if is64 else _u16(data, 0x2C)
    if not phoff or not phnum or not phentsize:
        return ()
    segments: list[tuple[int, int, int]] = []
    for index in range(phnum):
        base = phoff + index * phentsize
        if base + phentsize > len(data):
            break
        if _u32(data, base) != PT_LOAD:
            continue
        if is64:
            offset, vaddr = _u64(data, base + 8), _u64(data, base + 16)
            filesz = _u64(data, base + 32)
        else:
            offset, vaddr = _u32(data, base + 4), _u32(data, base + 8)
            filesz = _u32(data, base + 16)
        segments.append((vaddr, offset, filesz))
    return tuple(segments)


def _program_dynamic(data: bytes, is64: bool) -> tuple[int, int] | None:
    """(offset, size) PT_DYNAMIC — jalur untuk binary yang di-strip."""
    phoff = _u64(data, 0x20) if is64 else _u32(data, 0x1C)
    phentsize = _u16(data, 0x36) if is64 else _u16(data, 0x2A)
    phnum = _u16(data, 0x38) if is64 else _u16(data, 0x2C)
    if not phoff or not phnum or not phentsize:
        return None
    for index in range(phnum):
        base = phoff + index * phentsize
        if base + phentsize > len(data):
            break
        if _u32(data, base) != PT_DYNAMIC:
            continue
        if is64:
            offset, filesz = _u64(data, base + 8), _u64(data, base + 32)
        else:
            offset, filesz = _u32(data, base + 4), _u32(data, base + 16)
        return offset, filesz
    return None


def open_elf(path: str | Path) -> Elf:
    """Baca dan petakan satu file ELF."""
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ElfError(str(error)) from error
    if len(data) < 0x40 or data[:4] != ELF_MAGIC:
        raise ElfError(f"{path}: bukan ELF")
    if data[5] != 1:
        raise ElfError(f"{path}: ELF big-endian tidak didukung")
    elf_class = data[4]
    if elf_class not in (1, 2):
        raise ElfError(f"{path}: kelas ELF tidak dikenal: {elf_class}")
    is64 = elf_class == 2
    sections = _sections(data, is64)
    dynamic = next(
        ((sh_offset, sh_size) for _, sh_type, sh_offset, sh_size, _, _ in sections if sh_type == SHT_DYNAMIC),
        None,
    )
    if dynamic is None:
        dynamic = _program_dynamic(data, is64)
    return Elf(path, data, is64, _loads(data, is64), sections, dynamic)
