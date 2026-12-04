"""The packages of this repository: one directory per PyPI project under packages/.

Every directory is named after its PyPI project. hatch-prebuilt, the build
plugin, is a plain Python package; every other one builds binary wheels with
it and has a version file. A wheel package says what its CI needs in
``[tool.wheels]`` of its pyproject.toml, and only what differs from the
defaults below:

    [tool.wheels]
    version-file = "ccache_version.txt"   # default: llvm_version.txt
    upstream = "ccache"                   # default: LLVM
    latest-command = "..."                # default: the static binaries' index.json
    update-command = "..."                # default: python -m hatch_prebuilt update
    release-notes-command = "..."         # default: python -m hatch_prebuilt release-notes
    release-files-command = "..."         # extra files for the GitHub release
    msvc = true                           # set up MSVC on the Windows runners
    runners = [{ name = "Linux x86_64", os = "ubuntu-latest" }, ...]
    containers = [{ name = "...", os = "...", image = "...", python = "..." }, ...]
    moved-from = "cpp-linter/clangd-wheel"  # where the earlier releases are

    [[tool.wheels.extra-tests]]           # more smoke tests, on the build platform
    name = "coverage with clang 18"
    os = "ubuntu-24.04"
    setup = "sudo apt-get install -y clang-18"
    version = "18.1.8"                    # the wheel version to build and test
    args = "--clang clang-18"             # for tests/smoke_test.py

    [tool.wheels.binaries]                # for a tool built from source
    command = 'python3 build.py "$PLATFORM"'  # writes binaries/binary-$PLATFORM/
    cache-files = ["sources.json", "build.py"]  # what the binaries are made of
    platforms = [{ platform = "linux-amd64", runner = "ubuntu-22.04" }, ...]
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = "hatch-prebuilt"

# The platforms that binary-wheels.yml installs and tests the wheels on, unless
# a package sets its own.
DEFAULT_RUNNERS = [
    {"name": "Linux x86_64", "os": "ubuntu-latest"},
    {"name": "Linux aarch64", "os": "ubuntu-24.04-arm"},
    {"name": "macOS x86_64", "os": "macos-15-intel"},
    {"name": "macOS arm64", "os": "macos-latest"},
    {"name": "Windows x86_64", "os": "windows-latest"},
    {"name": "Windows ARM64", "os": "windows-11-arm"},
]
DEFAULT_CONTAINERS = [
    {
        "name": "Alpine x86_64 (musl)",
        "os": "ubuntu-latest",
        "image": "python:3.13-alpine",
        "python": "python3",
    },
    {
        "name": "Alpine aarch64 (musl)",
        "os": "ubuntu-24.04-arm",
        "image": "python:3.13-alpine",
        "python": "python3",
    },
    {
        "name": "manylinux2014 x86_64 (glibc 2.17)",
        "os": "ubuntu-latest",
        "image": "quay.io/pypa/manylinux2014_x86_64",
        "python": "/opt/python/cp312-cp312/bin/python",
    },
]
STATIC_BINARIES_INDEX = "https://cpp-linter.github.io/clang-tools-static-binaries/index.json"

# A release tag is <PyPI name>-v<version>, like hatch-prebuilt-v0.4.0 or
# clangd-bin-v23.1.6.
TAG = re.compile(r"^(?P<package>[a-z0-9][a-z0-9-]*?)-v(?P<version>\d+(?:\.\d+)*(?:\.post\d+)?)$")

KNOWN_KEYS = {
    "version-file",
    "upstream",
    "latest-command",
    "update-command",
    "release-notes-command",
    "release-files-command",
    "msvc",
    "runners",
    "containers",
    "moved-from",
    "extra-tests",
    "binaries",
}
EXTRA_TEST_KEYS = {"name", "os", "setup", "version", "args"}
BINARIES_KEYS = {"command", "cache-files", "platforms"}


@dataclass
class Package:
    name: str
    path: Path
    pyproject: dict = field(repr=False)

    @property
    def directory(self) -> str:
        """The directory relative to the repository, e.g. packages/clangd-bin."""
        return f"packages/{self.name}"

    @property
    def is_plugin(self) -> bool:
        return self.name == PLUGIN

    @property
    def config(self) -> dict:
        return self.pyproject.get("tool", {}).get("wheels", {})

    @property
    def recipe(self) -> dict:
        hooks = self.pyproject.get("tool", {}).get("hatch", {}).get("metadata", {})
        return hooks.get("hooks", {}).get("prebuilt", {})

    @property
    def static_binaries(self) -> bool:
        """Whether the wheels repackage the static binaries (the LLVM tools)."""
        return self.recipe.get("recipe") == "static-binaries"

    @property
    def tools(self) -> list[str]:
        return list(self.recipe.get("tools", []))

    @property
    def version_file(self) -> str:
        return self.config.get("version-file", "llvm_version.txt")

    def version(self) -> str:
        return (self.path / self.version_file).read_text(encoding="utf-8").strip()

    @property
    def upstream(self) -> str:
        return self.config.get("upstream", "LLVM" if self.static_binaries else "")

    def tag(self, version: str) -> str:
        return f"{self.name}-v{version}"

    def matrix(self) -> dict:
        """The inputs of binary-wheels.yml for this package, for a matrix entry."""
        config = self.config
        return {
            "package": self.name,
            "directory": self.directory,
            "runners": json.dumps(config.get("runners", DEFAULT_RUNNERS)),
            "containers": json.dumps(config.get("containers", DEFAULT_CONTAINERS)),
            "msvc": bool(config.get("msvc", False)),
            "release-files-command": config.get("release-files-command", ""),
            **self.binaries_inputs(),
        }

    def binaries_inputs(self) -> dict:
        """The binaries-* inputs of binary-wheels.yml, for a package that builds
        its binaries itself."""
        binaries = self.config.get("binaries")
        if not binaries:
            return {"binaries-command": "", "binaries-platforms": "[]", "binaries-cache-key": ""}
        digest = hashlib.sha256()
        for name in sorted(binaries.get("cache-files", [])):
            digest.update(name.encode() + b"\0" + (self.path / name).read_bytes() + b"\0")
        return {
            "binaries-command": binaries["command"],
            "binaries-platforms": json.dumps(binaries["platforms"]),
            "binaries-cache-key": f"{self.name}-{digest.hexdigest()[:16]}",
        }

    def extra_tests(self) -> list[dict]:
        """The package's extra smoke tests, as matrix entries for ci.yml."""
        return [
            {
                "package": self.name,
                "directory": self.directory,
                "name": test["name"],
                "os": test.get("os", "ubuntu-latest"),
                "setup": test.get("setup", ""),
                "version": test.get("version", ""),
                "args": test.get("args", ""),
            }
            for test in self.config.get("extra-tests", [])
        ]

    def problems(self) -> list[str]:
        """What is wrong with this package's directory, for the tests."""
        found = []
        if not TAG.match(self.tag("0")):
            found.append(f"{self.directory}: use lowercase letters, digits and - in the name")
        name = self.pyproject.get("project", {}).get("name")
        if name != self.name:
            found.append(f"{self.directory}: project.name is {name!r}, not {self.name!r}")
        if self.is_plugin:
            return found
        unknown = set(self.config) - KNOWN_KEYS
        if unknown:
            found.append(f"{self.directory}: unknown [tool.wheels] keys {sorted(unknown)}")
        for test in self.config.get("extra-tests", []):
            if "name" not in test or set(test) - EXTRA_TEST_KEYS:
                found.append(
                    f"{self.directory}: extra-tests need a name and only {EXTRA_TEST_KEYS}"
                )
        binaries = self.config.get("binaries")
        if binaries is not None:
            if set(binaries) - BINARIES_KEYS or not binaries.get("command"):
                found.append(f"{self.directory}: binaries need a command and only {BINARIES_KEYS}")
            platforms = binaries.get("platforms", [])
            if not platforms or any(set(p) != {"platform", "runner"} for p in platforms):
                found.append(f"{self.directory}: binaries need platforms of {{platform, runner}}")
            for name in binaries.get("cache-files", []):
                if not (self.path / name).is_file():
                    found.append(f"{self.directory}: no binaries cache file {name}")
        if not (self.path / self.version_file).is_file():
            found.append(f"{self.directory}: no {self.version_file}")
        if not (self.path / "tests" / "smoke_test.py").is_file():
            found.append(f"{self.directory}: no tests/smoke_test.py")
        if not self.upstream:
            found.append(f"{self.directory}: set [tool.wheels] upstream")
        if not self.static_binaries and "latest-command" not in self.config:
            found.append(f"{self.directory}: set [tool.wheels] latest-command")
        return found


def load(root: Path = ROOT) -> dict[str, Package]:
    """Every package, by name."""
    packages = {}
    for pyproject in sorted((root / "packages").glob("*/pyproject.toml")):
        path = pyproject.parent
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        packages[path.name] = Package(path.name, path, data)
    return packages


def wheels(packages: dict[str, Package]) -> list[Package]:
    """The packages that build binary wheels, that is, all but the plugin."""
    return [package for package in packages.values() if not package.is_plugin]


def parse_tag(tag: str, packages: dict[str, Package]) -> tuple[Package, str]:
    """The package and version of a release tag, e.g. clangd-bin-v23.1.6."""
    match = TAG.match(tag)
    if not match or match["package"] not in packages:
        raise SystemExit(
            f"{tag!r} is not a release tag: use <package>-v<version>, where <package>"
            f" is one of {', '.join(packages)}"
        )
    return packages[match["package"]], match["version"]


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def write_outputs(outputs: dict[str, str]) -> None:
    """Write step outputs to $GITHUB_OUTPUT, or print them."""
    import os

    lines = []
    for key, value in outputs.items():
        if "\n" in value:
            lines += [f"{key}<<OUTPUT_EOF", value, "OUTPUT_EOF"]
        else:
            lines.append(f"{key}={value}")
    text = "\n".join(lines) + "\n"
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as file:
            file.write(text)
    print(text, end="")
