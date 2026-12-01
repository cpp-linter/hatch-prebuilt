import io
import tarfile
import zipfile

import pytest
from fakes import elf, macho, pe, universal

from hatch_prebuilt import check_binary, extract, macos_tag


def test_elf():
    assert check_binary(elf(62), "elf-x86_64") is None
    assert check_binary(elf(22, big_endian=True), "elf-s390x") is None
    with pytest.raises(ValueError, match="ELF machine 183"):
        check_binary(elf(183), "elf-x86_64")
    with pytest.raises(ValueError, match="program interpreter"):
        check_binary(elf(62, interpreter=True), "elf-x86_64")
    assert check_binary(elf(62, interpreter=True), "elf-dynamic-x86_64") is None
    assert check_binary(elf(22, big_endian=True, interpreter=True), "elf-dynamic-s390x") is None
    with pytest.raises(ValueError, match="program interpreter"):
        check_binary(elf(183, interpreter=True), "elf-aarch64")
    with pytest.raises(ValueError, match="truncated"):
        check_binary(elf(62)[:66], "elf-x86_64")
    with pytest.raises(ValueError, match="not an ELF"):
        check_binary(pe(0x8664), "elf-x86_64")


def test_macho():
    assert check_binary(macho(0x0100000C, "11.0"), "macho-arm64") == "11_0"
    assert check_binary(macho(0x01000007, "10.15", old_style=True), "macho-x86_64") == "10_15"
    with pytest.raises(ValueError, match="not an arm64"):
        check_binary(macho(0x01000007), "macho-arm64")
    assert check_binary(universal([0x01000007, 0x0100000C]), "macho-universal") is None
    with pytest.raises(ValueError, match="slices"):
        check_binary(universal([0x01000007]), "macho-universal")


def test_pe():
    assert check_binary(pe(0x8664), "pe-x86_64") is None
    assert check_binary(pe(0xAA64), "pe-arm64") is None
    with pytest.raises(ValueError, match="not an arm64 PE"):
        check_binary(pe(0x8664), "pe-arm64")


def test_unknown_check():
    with pytest.raises(ValueError, match="unknown check"):
        check_binary(b"", "wasm-32")


def test_macos_tag():
    assert macos_tag("win_amd64", set()) == "win_amd64"
    assert macos_tag("macosx_{macos}_arm64", {"11_0", "11_3"}) == "macosx_11_0_arm64"
    assert macos_tag("macosx_{macos}_x86_64", {"10_15", "15_2"}) == "macosx_15_0_x86_64"
    assert macos_tag("macosx_{macos}_x86_64", {"10_9", "10_15"}) == "macosx_10_15_x86_64"
    with pytest.raises(ValueError):
        macos_tag("macosx_{macos}_arm64", set())


def _tar(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def _zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


@pytest.mark.parametrize("kind, make", [("tar.gz", _tar), ("zip", _zip)])
def test_extract(kind, make):
    data = make({"tool-1.0/bin/tool": b"x", "tool-1.0/LICENSE": b"l", "other": b"o"})
    assert extract(data, kind, "tool-1.0") == {"bin/tool": b"x", "LICENSE": b"l"}
    assert set(extract(data, kind)) == {"tool-1.0/bin/tool", "tool-1.0/LICENSE", "other"}
    with pytest.raises(ValueError, match="unsafe path"):
        extract(make({"../evil": b"x"}), kind)
