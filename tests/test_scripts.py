"""Tests of scripts/: the plan of a CI run, release tags, versions, and the
packages themselves."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import _packages
import plan
import pytest
import update

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = _packages.load()


@pytest.mark.parametrize("name", sorted(PACKAGES))
def test_package_directory(name):
    assert PACKAGES[name].problems() == []


def test_plugin_is_a_package():
    assert _packages.PLUGIN in PACKAGES
    assert all(not package.is_plugin for package in _packages.wheels(PACKAGES))


def write_package(root: Path, name: str, wheels: str = "") -> None:
    path = root / "packages" / name
    (path / "tests").mkdir(parents=True)
    (path / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\n'
        '[tool.hatch.metadata.hooks.prebuilt]\nrecipe = "static-binaries"\ntools = ["x"]\n'
        + wheels,
        encoding="utf-8",
    )
    (path / "llvm_version.txt").write_text("23.1.6\n")
    (path / "tests" / "smoke_test.py").write_text("")


@pytest.fixture
def packages(tmp_path):
    write_package(tmp_path, "hatch-prebuilt")
    write_package(tmp_path, "clangd-bin")
    write_package(
        tmp_path,
        "ccache-bin",
        '[tool.wheels]\nupstream = "ccache"\nversion-file = "llvm_version.txt"\nmsvc = true\n'
        'latest-command = "echo 4.14.4"\n',
    )
    return _packages.load(tmp_path)


def names(found):
    return [package.name for package in found]


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (None, ["ccache-bin", "clangd-bin"]),
        ([], []),
        (["README.md", "CONTRIBUTING.md"], []),
        (["packages/clangd-bin/README.md"], ["clangd-bin"]),
        (["packages/clangd-bin/a", "packages/ccache-bin/b"], ["ccache-bin", "clangd-bin"]),
        (["packages/hatch-prebuilt/src/hatch_prebuilt/plugin.py"], ["ccache-bin", "clangd-bin"]),
        ([".github/workflows/binary-wheels.yml"], ["ccache-bin", "clangd-bin"]),
        (["scripts/_packages.py"], ["ccache-bin", "clangd-bin"]),
        ([".github/workflows/automation.yml"], []),
        # A package that a change removes has nothing left to build.
        (["packages/gone/pyproject.toml"], []),
    ],
)
def test_affected(packages, files, expected):
    assert names(plan.affected(files, packages)) == expected


def test_matrix(packages):
    entry = packages["ccache-bin"].matrix()
    assert entry["directory"] == "packages/ccache-bin"
    assert entry["msvc"] is True
    assert json.loads(entry["runners"]) == _packages.DEFAULT_RUNNERS
    assert packages["clangd-bin"].upstream == "LLVM"
    assert packages["ccache-bin"].upstream == "ccache"
    assert entry["binaries-command"] == ""
    assert json.loads(entry["binaries-platforms"]) == []


BINARIES = """
[tool.wheels.binaries]
command = 'python3 build.py "$PLATFORM"'
cache-files = ["build.py"]
platforms = [{ platform = "linux-amd64", runner = "ubuntu-22.04" }]
"""


def test_binaries(tmp_path):
    write_package(tmp_path, "iwyu", BINARIES)
    build = tmp_path / "packages" / "iwyu" / "build.py"
    build.write_text("1")
    package = _packages.load(tmp_path)["iwyu"]
    assert package.problems() == []
    entry = package.matrix()
    assert entry["binaries-command"] == 'python3 build.py "$PLATFORM"'
    assert json.loads(entry["binaries-platforms"]) == [
        {"platform": "linux-amd64", "runner": "ubuntu-22.04"}
    ]
    key = entry["binaries-cache-key"]
    assert key.startswith("iwyu-")
    # A change to what goes into the binaries changes the key.
    build.write_text("2")
    assert package.matrix()["binaries-cache-key"] != key


def test_binaries_problems(tmp_path):
    write_package(tmp_path, "iwyu", BINARIES.replace(', runner = "ubuntu-22.04"', ""))
    problems = _packages.load(tmp_path)["iwyu"].problems()
    assert any("platforms" in problem for problem in problems)
    assert any("build.py" in problem for problem in problems)


@pytest.mark.parametrize(
    ("tag", "package", "version"),
    [
        ("clangd-bin-v23.1.6", "clangd-bin", "23.1.6"),
        ("hatch-prebuilt-v0.4.0", "hatch-prebuilt", "0.4.0"),
        ("ccache-bin-v4.14.4.post1", "ccache-bin", "4.14.4.post1"),
    ],
)
def test_parse_tag(packages, tag, package, version):
    found, found_version = _packages.parse_tag(tag, packages)
    assert (found.name, found_version) == (package, version)


@pytest.mark.parametrize("tag", ["v23.1.6", "clangd-v23.1.6", "clangd-bin-23.1.6", "clangd-bin-vx"])
def test_parse_bad_tag(packages, tag):
    with pytest.raises(SystemExit):
        _packages.parse_tag(tag, packages)


@pytest.mark.parametrize(
    ("latest", "packaged", "newer"),
    [
        ("23.1.7", "23.1.6", True),
        ("23.1.6", "23.1.6", False),
        ("23.1.6", "23.1.6.1", False),
        ("23.1.6", "23.1.6.post1", False),
        ("23.1.5", "23.1.6", False),
        ("4.15", "4.14.4", True),
        ("24.1.0", "23.1.9", True),
    ],
)
def test_is_newer(latest, packaged, newer):
    assert update.is_newer(latest, packaged) is newer


def run_plan(*args):
    result = subprocess.run(
        [sys.executable, "scripts/plan.py", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": ""},
    )
    return result


def test_plan_tag_must_match_the_version_file():
    package = PACKAGES["clangd-bin"]
    good = run_plan("--tag", package.tag(package.version()))
    assert good.returncode == 0, good.stderr
    assert "kind=wheel" in good.stdout
    bad = run_plan("--tag", package.tag("1.0.0"))
    assert bad.returncode != 0


def test_plan_plugin_only_from_a_tag():
    assert run_plan("--package", "hatch-prebuilt").returncode != 0
    assert run_plan("--tag", "hatch-prebuilt-v0.4.0").returncode == 0


def test_new_package(tmp_path):
    out = tmp_path / "clang-query"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/new_package.py",
            "clang-query",
            "--summary",
            "a test",
            "--out",
            str(out),
            "--no-update",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    (out / "llvm_version.txt").write_text("23.1.6\n")
    package = _packages.Package(
        "clang-query", out, _packages.tomllib.loads((out / "pyproject.toml").read_text())
    )
    assert package.problems() == []
