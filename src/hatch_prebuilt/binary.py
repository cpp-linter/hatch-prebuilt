"""Checking that a file is an executable for the expected platform."""

from __future__ import annotations

import io
import struct
import tarfile
import zipfile

ELF_MACHINES = {"x86_64": 62, "aarch64": 183, "riscv64": 243, "s390x": 22, "ppc64le": 21}
MACHO_CPUS = {"x86_64": 0x01000007, "arm64": 0x0100000C}
PE_MACHINES = {"x86_64": 0x8664, "arm64": 0xAA64}


def check_binary(data: bytes, expected: str) -> str | None:
    """Fail if data is not an executable of the expected kind.

    expected is one of:

    - ``elf-<arch>``: a static ELF executable (no program interpreter);
    - ``elf-dynamic-<arch>``: any ELF executable;
    - ``macho-<arch>``: a thin 64-bit Mach-O executable;
    - ``macho-universal``: a universal Mach-O with x86_64 and arm64 slices;
    - ``pe-<arch>``: a Windows PE executable.

    Returns the minimum macOS version of a thin Mach-O binary, as "11_0".
    """
    kind, _, arch = expected.partition("-")
    if kind == "elf":
        static = not arch.startswith("dynamic-")
        arch = arch.removeprefix("dynamic-")
        if data[:4] != b"\x7fELF":
            raise ValueError("not an ELF file")
        endian = "<" if data[5] == 1 else ">"
        machine = struct.unpack(endian + "H", data[18:20])[0]
        if machine != ELF_MACHINES[arch]:
            raise ValueError(f"ELF machine {machine}, expected {expected}")
        if static and _elf_has_interpreter(data, endian):
            raise ValueError("expected a static binary, found a program interpreter")
        return None
    if expected == "macho-universal":
        if data[:4] != b"\xca\xfe\xba\xbe":
            raise ValueError("not a universal Mach-O binary")
        count = struct.unpack(">I", data[4:8])[0]
        cpus = {struct.unpack(">I", data[8 + 20 * i : 12 + 20 * i])[0] for i in range(count)}
        if cpus != set(MACHO_CPUS.values()):
            raise ValueError(f"unexpected Mach-O slices {sorted(map(hex, cpus))}")
        return None
    if kind == "macho":
        if data[:4] != b"\xcf\xfa\xed\xfe":
            raise ValueError("not a 64-bit Mach-O binary")
        if struct.unpack("<I", data[4:8])[0] != MACHO_CPUS[arch]:
            raise ValueError(f"not an {arch} Mach-O binary")
        ncmds = struct.unpack("<I", data[16:20])[0]
        offset = 32
        for _ in range(ncmds):
            cmd, size = struct.unpack("<II", data[offset : offset + 8])
            if cmd == 0x32:  # LC_BUILD_VERSION: platform, minos, ...
                minos = struct.unpack("<I", data[offset + 12 : offset + 16])[0]
                return f"{minos >> 16}_{(minos >> 8) & 0xFF}"
            if cmd == 0x24:  # LC_VERSION_MIN_MACOSX: version, sdk
                minos = struct.unpack("<I", data[offset + 8 : offset + 12])[0]
                return f"{minos >> 16}_{(minos >> 8) & 0xFF}"
            offset += size
        raise ValueError("Mach-O binary declares no minimum macOS version")
    if kind == "pe":
        if data[:2] != b"MZ":
            raise ValueError("not a PE file")
        pe = struct.unpack("<I", data[0x3C:0x40])[0]
        if (
            data[pe : pe + 4] != b"PE\0\0"
            or struct.unpack("<H", data[pe + 4 : pe + 6])[0] != PE_MACHINES[arch]
        ):
            raise ValueError(f"not an {arch} PE file")
        return None
    raise ValueError(f"unknown check {expected!r}")


def _elf_has_interpreter(data: bytes, endian: str) -> bool:
    """Whether an ELF file has a PT_INTERP program header, i.e. needs a
    dynamic loader."""
    if data[4] == 2:  # ELF64
        phoff = struct.unpack(endian + "Q", data[0x20:0x28])[0]
        phentsize, phnum = struct.unpack(endian + "HH", data[0x36:0x3A])
    else:  # ELF32
        phoff = struct.unpack(endian + "I", data[0x1C:0x20])[0]
        phentsize, phnum = struct.unpack(endian + "HH", data[0x2A:0x2E])
    for i in range(phnum):
        start = phoff + i * phentsize
        if start + 4 > len(data):
            raise ValueError("truncated ELF program headers")
        if struct.unpack(endian + "I", data[start : start + 4])[0] == 3:  # PT_INTERP
            return True
    return False


def macos_tag(template: str, minimums: set[str]) -> str:
    """Fill {macos} in a platform tag with the newest of the binaries' minimums.

    A wheel can only claim the newest minimum of all its binaries, and since
    macOS 11 the minor version is not part of the tag.
    """
    if "{macos}" not in template:
        return template
    if not minimums:
        raise ValueError(f"{template} needs the minimum macOS version of a binary")
    newest = max(minimums, key=lambda v: tuple(map(int, v.split("_"))))
    major = int(newest.split("_")[0])
    return template.format(macos=f"{major}_0" if major >= 11 else newest)


def extract(data: bytes, kind: str, prefix: str = "") -> dict[str, bytes]:
    """Return {path: content} of the files in a tar.gz or zip archive.

    With a prefix, only the files under prefix/ are returned, with paths
    relative to it. Paths that leave the archive (..) are refused.
    """
    start = f"{prefix}/" if prefix else ""
    files: dict[str, bytes] = {}

    def add(name: str, read) -> None:
        if ".." in name.split("/") or name.startswith("/"):
            raise ValueError(f"unsafe path {name!r} in the archive")
        if name.startswith(start):
            files[name[len(start) :]] = read()

    if kind == "tar.gz":
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    add(member.name, lambda m=member: tar.extractfile(m).read())  # type: ignore[union-attr]
    elif kind == "zip":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                if not info.is_dir():
                    add(info.filename, lambda i=info: archive.read(i))
    else:
        raise ValueError(f"unknown archive kind {kind!r}")
    return files
