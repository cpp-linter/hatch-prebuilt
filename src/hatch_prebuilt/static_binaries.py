"""Recipes for tools from the cpp-linter/clang-tools-static-binaries releases.

sources.json in the wheel repository pins the SHA-512 of every file the
repository can package; the build refuses a download that does not match.
``python -m hatch_prebuilt update`` adds the newest release of every LLVM
major version from the static binaries' index.json to it, after checking the index
against each release's SHA512SUMS. The releases are immutable, so entries
already in sources.json never change.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import ClassVar

from . import Platform, Recipe, Staged
from .binary import extract
from .download import cached_download, check_sha512, http_get

REPOSITORY = "cpp-linter/clang-tools-static-binaries"
DOWNLOAD_URL = f"https://github.com/{REPOSITORY}/releases/download/{{tag}}/{{name}}"
INDEX_URL = "https://cpp-linter.github.io/clang-tools-static-binaries/index.json"

# The Linux binaries are fully static, so one wheel serves glibc and musl
# distributions alike. The macOS tag carries the minimum macOS version that
# the binaries declare.
PLATFORMS = [
    Platform(
        "linux-amd64",
        "manylinux_2_17_x86_64.manylinux2014_x86_64.musllinux_1_1_x86_64",
        "elf-x86_64",
        "linux",
        "x86_64",
    ),
    Platform(
        "linux-arm64",
        "manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64",
        "elf-aarch64",
        "linux",
        "arm64",
    ),
    Platform("macos-amd64", "macosx_{macos}_x86_64", "macho-x86_64", "macos", "x86_64"),
    Platform("macos-arm64", "macosx_{macos}_arm64", "macho-arm64", "macos", "arm64"),
    Platform("windows-amd64", "win_amd64", "pe-x86_64", "windows", "x86_64"),
    Platform("windows-arm64", "win_arm64", "pe-arm64", "windows", "arm64"),
]


class StaticBinariesRecipe(Recipe):
    """Package some tools of one LLVM version from the static binaries.

    The wheel version is the LLVM version, optionally with a packaging
    revision (23.1.6.1). Set ``tools`` and, for clangd or
    clang-include-cleaner, ``resource_headers`` to add clang's builtin headers.

    The tools find those headers in ``../lib/clang/<major>/include`` from
    their own executable, so with ``resource_headers`` the wheel keeps the
    tools and the headers together in a Python package named after the first
    tool (``clang_include_cleaner/data/bin/`` and
    ``clang_include_cleaner/data/lib/clang/``), with console scripts that
    start them; see :attr:`Recipe.package`. pyproject.toml then lists
    ``scripts`` in ``project.dynamic``. Set ``package`` yourself when another
    project already uses that import name: the clangd-bin wheel sets
    ``package = "clangd_bin"``, because the clangd project on PyPI has a
    ``clangd`` package.
    """

    tools: ClassVar[Sequence[str]] = ()
    resource_headers: bool = False
    min_major: int = 12
    """The oldest LLVM major version that ``update`` adds to sources.json."""
    license_file = "LICENSE.TXT"
    version_file = "llvm_version.txt"
    version_variable = "LLVM_VERSION"
    platform_variable = "LLVM_PLATFORM"
    version_pattern = r"\d+\.\d+\.\d+(\.[1-9]\d*)?"
    platforms = PLATFORMS
    uv_targets = (
        "x86_64-manylinux_2_17",
        "aarch64-manylinux_2_17",
        "x86_64-unknown-linux-musl",
        "aarch64-unknown-linux-musl",
        "x86_64-apple-darwin",
        "aarch64-apple-darwin",
        "x86_64-pc-windows-msvc",
        "aarch64-pc-windows-msvc",
    )
    # The x86_64 macOS binaries declare macOS 15.
    macosx_deployment_target = "15.0"

    def __init__(self, root) -> None:
        super().__init__(root)
        if self.resource_headers and not self.package:
            self.package = self.tools[0].replace("-", "_")

    @property
    def sources_file(self):
        return self.root / "sources.json"

    def upstream_version(self, version: str) -> str:
        """The LLVM version inside a wheel version: 23.1.6.1 -> 23.1.6."""
        return ".".join(version.split(".")[:3])

    def load_sources(self) -> dict:
        return json.loads(self.sources_file.read_text(encoding="utf-8"))

    def download(self, tag: str, name: str, sha512: str) -> bytes:
        path = self.cache / tag / name
        data = cached_download(DOWNLOAD_URL.format(tag=tag, name=name), path)
        try:
            check_sha512(data, sha512, f"{tag}/{name}")
        except ValueError:
            path.unlink()
            raise
        return data

    def stage(self, platform: Platform, version: str) -> Staged:
        llvm = self.upstream_version(version)
        versions = self.load_sources()["versions"]
        if llvm not in versions:
            raise ValueError(
                f"LLVM {llvm} is not in sources.json; run `python -m hatch_prebuilt update`"
                f" (known: {', '.join(versions)})"
            )
        entry = versions[llvm]
        extras = ["license"] + (["resource_headers"] if self.resource_headers else [])
        if not self._complete(entry, extras):
            raise ValueError(
                f"sources.json does not pin every file of {', '.join(self.tools)} for LLVM"
                f" {llvm}; run `python -m hatch_prebuilt update`"
            )
        tag, pins = entry["tag"], entry["files"][platform.name]
        major = llvm.split(".")[0]
        scripts = {
            f"{tool}{platform.exe}": self.download(
                tag, f"{tool}-{major}_{platform.name}{platform.exe}", pins[tool]
            )
            for tool in self.tools
        }
        licenses = {self.license_file: self.download(tag, self.license_file, entry["license"])}
        data: dict[str, bytes] = {}
        if self.resource_headers:
            archive = self.download(
                tag, f"clang-resource-headers-{major}.tar.gz", entry["resource_headers"]
            )
            prefix = f"lib/clang/{major}/include/"
            for name, content in extract(archive, "tar.gz").items():
                if not name.startswith(prefix):
                    raise ValueError(f"unexpected file {name} in the headers")
                data[name] = content
            if not data:
                raise ValueError("the headers archive is empty")
        return Staged(scripts=scripts, licenses=licenses, data=data)

    def update_sources(self) -> list[str]:
        """Add the newest release of each LLVM major in index.json to sources.json."""
        index = json.loads(http_get(INDEX_URL))
        sources = self.load_sources() if self.sources_file.is_file() else {"versions": {}}
        extras = ["license"] + (["resource_headers"] if self.resource_headers else [])
        added = []
        for major, release in index["versions"].items():
            existing = sources["versions"].get(release["version"])
            if int(major) < self.min_major or (existing and self._complete(existing, extras)):
                continue
            if not all(tool in release["tools"] for tool in self.tools):
                continue  # built before the static binaries had these tools
            sums = {}
            for line in http_get(release["sha512sums_url"]).decode().splitlines():
                if line.strip():
                    digest, name = line.split()
                    sums[name.lstrip("*")] = digest.lower()
            files: dict[str, dict[str, str]] = {}
            for platform in self.platforms:
                files[platform.name] = {}
                for tool in self.tools:
                    item = release["tools"][tool][platform.name]
                    if sums.get(item["name"]) != item["sha512"]:
                        raise ValueError(
                            f"{release['tag']}: SHA512SUMS disagrees on {item['name']}"
                        )
                    files[platform.name][tool] = item["sha512"]
            entry = {"tag": release["tag"]}
            for key in extras:
                if sums.get(release[key]["name"]) != release[key]["sha512"]:
                    raise ValueError(
                        f"{release['tag']}: SHA512SUMS disagrees on {release[key]['name']}"
                    )
                entry[key] = release[key]["sha512"]
            entry["files"] = files
            if existing:
                # A tool was added to the recipe: keep the pins already
                # recorded, which must not change.
                for name, pin in _pins(existing):
                    if dict(_pins(entry)).get(name, pin) != pin:
                        raise ValueError(f"{release['tag']}: the SHA-512 of {name} changed")
            sources["versions"][release["version"]] = entry
            added.append(release["version"])

        def key(version: str) -> tuple[int, ...]:
            return tuple(int(part) for part in version.split("."))

        sources = {
            "comment": (
                "SHA-512 of the files packaged from the cpp-linter/clang-tools-static-"
                "binaries releases, from its index.json. Written by "
                "`python -m hatch_prebuilt update`."
            ),
            "tools": list(self.tools),
            "versions": dict(
                sorted(sources["versions"].items(), key=lambda kv: key(kv[0]), reverse=True)
            ),
        }
        self.sources_file.write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
        return added

    def _complete(self, entry: dict, extras: list[str]) -> bool:
        """Whether a sources.json entry pins every file the recipe packages."""
        return all(key in entry for key in extras) and all(
            tool in entry["files"].get(platform.name, {})
            for platform in self.platforms
            for tool in self.tools
        )

    def release_notes(self, version: str) -> str:
        """Where the files of the release come from, and how to install it."""
        llvm = self.upstream_version(version)
        entry = self.load_sources()["versions"][llvm]
        tag = entry["tag"]
        headers = ", with clang's builtin headers" if self.resource_headers else ""
        project = self.project or self.name
        return (
            f"Python wheels of `{self.name}` from [LLVM {llvm}]"
            f"(https://github.com/llvm/llvm-project/releases/tag/llvmorg-{llvm}), repackaged"
            f" unchanged from the [static binaries release {tag}]"
            f"(https://github.com/{REPOSITORY}/releases/tag/{tag}){headers}.\n\n"
            f"```bash\npip install {project}=={version}\n```\n\n"
            f"The wheels are on [PyPI](https://pypi.org/project/{project}/{version}/) and"
            " attached below.\n"
        )

    def info(self):
        """Also the tools, so CI can look for new releases of them in index.json."""
        return {**super().info(), "static-binaries-tools": list(self.tools)}

    def commands(self):
        def versions(args: list[str]) -> int:
            print("\n".join(self.load_sources()["versions"]))
            return 0

        def update(args: list[str]) -> int:
            print("\n".join(self.update_sources()))
            return 0

        return {"versions": versions, "update": update}


def _pins(entry: dict):
    """(file, SHA-512) of every pin in a sources.json entry."""
    for key in ("license", "resource_headers"):
        if key in entry:
            yield key, entry[key]
    for platform, tools in entry["files"].items():
        for tool, pin in tools.items():
            yield f"{tool} for {platform}", pin
