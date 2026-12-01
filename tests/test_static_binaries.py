import hashlib
import io
import json
import os
import tarfile

import pytest
from fakes import elf, macho, pe

from hatch_prebuilt import static_binaries
from hatch_prebuilt.static_binaries import PLATFORMS, StaticBinariesRecipe

FAKE = {
    "linux-amd64": elf(62),
    "linux-arm64": elf(183),
    "macos-amd64": macho(0x01000007, "10.15"),
    "macos-arm64": macho(0x0100000C, "11.0"),
    "windows-amd64": pe(0x8664),
    "windows-arm64": pe(0xAA64),
}


def headers(major: str) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        data = b"/* stddef */\n"
        info = tarfile.TarInfo(f"lib/clang/{major}/include/stddef.h")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha512(data).hexdigest()


class FakeRelease:
    """index.json, SHA512SUMS and the release files of two LLVM versions."""

    def __init__(self):
        self.files = {}
        self.index = {"versions": {}}
        for version in ("23.1.6", "11.1.0"):
            major = version.split(".")[0]
            tag = f"llvm-{version}"
            release = {
                "version": version,
                "tag": tag,
                "sha512sums_url": f"https://sums/{tag}",
                "tools": {"clangd": {}},
            }
            for platform in PLATFORMS:
                name = f"clangd-{major}_{platform.name}{platform.exe}"
                self.files[f"{tag}/{name}"] = FAKE[platform.name]
                release["tools"]["clangd"][platform.name] = {
                    "name": name,
                    "sha512": sha(FAKE[platform.name]),
                }
            self.files[f"{tag}/LICENSE.TXT"] = b"Apache-2.0 WITH LLVM-exception\n"
            self.files[f"{tag}/clang-resource-headers-{major}.tar.gz"] = headers(major)
            release["license"] = {
                "name": "LICENSE.TXT",
                "sha512": sha(self.files[f"{tag}/LICENSE.TXT"]),
            }
            release["resource_headers"] = {
                "name": f"clang-resource-headers-{major}.tar.gz",
                "sha512": sha(self.files[f"{tag}/clang-resource-headers-{major}.tar.gz"]),
            }
            self.index["versions"][major] = release

    def sums(self, tag):
        return "".join(
            f"{sha(data)} *{key.split('/', 1)[1]}\n"
            for key, data in self.files.items()
            if key.startswith(tag + "/")
        ).encode()

    def http_get(self, url):
        if url == static_binaries.INDEX_URL:
            return json.dumps(self.index).encode()
        if url.startswith("https://sums/"):
            return self.sums(url.removeprefix("https://sums/"))
        tag, name = url.split("/releases/download/")[1].split("/")
        return self.files[f"{tag}/{name}"]


class Clangd(StaticBinariesRecipe):
    name = "clangd"
    tools = ["clangd"]
    resource_headers = True
    min_major = 18


@pytest.fixture
def release(monkeypatch):
    fake = FakeRelease()
    monkeypatch.setattr(static_binaries, "http_get", fake.http_get)
    monkeypatch.setattr("hatch_prebuilt.download.http_get", fake.http_get)
    return fake


def test_update_and_stage(tmp_path, release, capsys):
    recipe = Clangd(tmp_path)
    assert recipe.main(["update"]) == 0
    assert capsys.readouterr().out.split() == ["23.1.6"]  # 11 is below min_major
    sources = recipe.load_sources()
    assert sources["tools"] == ["clangd"]
    assert sources["versions"]["23.1.6"]["files"]["windows-arm64"]["clangd"] == sha(
        FAKE["windows-arm64"]
    )
    assert recipe.update_sources() == []  # nothing new
    assert recipe.main(["versions"]) == 0
    assert capsys.readouterr().out.split() == ["23.1.6"]

    # Windows can only build the Windows wheels (see test_recipe.py).
    for platform in [p for p in PLATFORMS if os.name != "nt" or p.os == "windows"]:
        tag = recipe.build_stage(platform, "23.1.6.1")
        package = tmp_path / "upstream" / "package" / "clangd"
        assert (package / "data" / "bin" / f"clangd{platform.exe}").read_bytes() == FAKE[
            platform.name
        ]
    assert tag == "win_arm64"
    if os.name != "nt":
        macos = recipe.get_platform("macos-amd64")
        assert recipe.build_stage(macos, "23.1.6") == "macosx_10_15_x86_64"
    assert (tmp_path / "upstream" / "LICENSE.TXT").is_file()
    # The headers stay next to the executable, in ../lib/clang/<major>/include.
    assert (package / "data" / "lib/clang/23/include/stddef.h").is_file()
    assert "def clangd():" in (package / "__init__.py").read_text()
    assert recipe.package == "clangd"

    with pytest.raises(ValueError, match="not in sources.json"):
        recipe.stage(PLATFORMS[0], "22.1.0")


def test_bad_download(tmp_path, release):
    recipe = Clangd(tmp_path)
    recipe.update_sources()
    release.files["llvm-23.1.6/clangd-23_linux-amd64"] = b"tampered"
    with pytest.raises(ValueError, match="SHA-512"):
        recipe.stage(PLATFORMS[0], "23.1.6")
    assert not (tmp_path / ".cache/downloads/llvm-23.1.6/clangd-23_linux-amd64").exists()


def test_index_disagrees_with_sums(tmp_path, release):
    release.index["versions"]["23"]["tools"]["clangd"]["linux-amd64"]["sha512"] = "0" * 128
    with pytest.raises(ValueError, match="SHA512SUMS disagrees"):
        Clangd(tmp_path).update_sources()


def test_tool_missing_from_old_release(tmp_path, release):
    class LlvmCov(StaticBinariesRecipe):
        tools = ["llvm-cov"]

    assert LlvmCov(tmp_path).update_sources() == []


def test_tool_added_to_recipe(tmp_path, release):
    class OnlyClangd(StaticBinariesRecipe):
        tools = ("clangd",)
        min_major = 18

    OnlyClangd(tmp_path).update_sources()
    recipe = Clangd(tmp_path)  # now with the resource headers too
    with pytest.raises(ValueError, match="does not pin every file"):
        recipe.stage(PLATFORMS[0], "23.1.6")
    assert recipe.update_sources() == ["23.1.6"]
    assert "resource_headers" in recipe.load_sources()["versions"]["23.1.6"]
    assert recipe.update_sources() == []


def test_recorded_pin_changed(tmp_path, release):
    recipe = Clangd(tmp_path)
    recipe.update_sources()
    sources = recipe.load_sources()
    del sources["versions"]["23.1.6"]["resource_headers"]
    sources["versions"]["23.1.6"]["license"] = "0" * 128
    recipe.sources_file.write_text(json.dumps(sources))
    with pytest.raises(ValueError, match="SHA-512 of license changed"):
        recipe.update_sources()
