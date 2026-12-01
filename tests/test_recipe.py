import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from fakes import elf, macho, pe

from hatch_prebuilt import Platform, Recipe, Staged

PLATFORMS = [
    Platform("linux-x86_64", "manylinux_2_17_x86_64", "elf-x86_64", "linux", "x86_64"),
    Platform("macos-arm64", "macosx_{macos}_arm64", "macho-arm64", "macos", "arm64"),
    Platform("windows-x86_64", "win_amd64", "pe-x86_64", "windows", "x86_64"),
]
BINARIES = {
    "linux-x86_64": elf(62),
    "macos-arm64": macho(0x0100000C, "11.3"),
    "windows-x86_64": pe(0x8664),
}


PYPROJECT = """
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "faketool-bin"
dynamic = ["version"]
license-files = ["upstream/LICENSE"]

[tool.hatch.metadata.hooks.custom]

[tool.hatch.build.targets.wheel]
bypass-selection = true

[tool.hatch.build.targets.wheel.hooks.custom]
"""


class FakeTool(Recipe):
    name = "faketool"
    version_file = "version.txt"
    version_variable = "FAKETOOL_VERSION"
    platform_variable = "FAKETOOL_PLATFORM"
    platforms = PLATFORMS

    def stage(self, platform, version):
        return Staged(
            scripts={f"faketool{platform.exe}": BINARIES[platform.name]},
            licenses={"LICENSE": b"MIT\n"},
            data={"share/man/man1/faketool.1": b".TH FAKETOOL 1\n"},
        )


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "version.txt").write_text("1.2.3\n")
    (tmp_path / "pyproject.toml").write_text(PYPROJECT)
    (tmp_path / "hatch_build.py").write_text(
        "from pathlib import Path\n"
        "from test_recipe import FakeTool\n"
        "RECIPE = FakeTool(Path(__file__).parent)\n"
        "get_metadata_hook, get_build_hook = RECIPE.hooks()\n"
    )
    monkeypatch.delenv("FAKETOOL_VERSION", raising=False)
    monkeypatch.delenv("FAKETOOL_PLATFORM", raising=False)
    return tmp_path


def test_versions(project, monkeypatch):
    recipe = FakeTool(project)
    assert recipe.wheel_version() == "1.2.3"
    monkeypatch.setenv("FAKETOOL_VERSION", "1.2.4.post1")
    assert recipe.wheel_version() == "1.2.4.post1"
    assert recipe.upstream_version("1.2.4.post1") == "1.2.4"
    monkeypatch.setenv("FAKETOOL_VERSION", "1.2.4; rm -rf /")
    with pytest.raises(ValueError, match="bad version"):
        recipe.wheel_version()


def test_platforms(project, monkeypatch):
    recipe = FakeTool(project)
    with pytest.raises(ValueError, match="choose one of linux-x86_64"):
        recipe.get_platform("linux-riscv64")
    monkeypatch.setattr("platform.machine", lambda: "AMD64")
    monkeypatch.setattr("sys.platform", "win32")
    assert recipe.selected_platform().name == "windows-x86_64"
    monkeypatch.setattr("platform.machine", lambda: "arm64")
    monkeypatch.setattr("sys.platform", "darwin")
    assert recipe.host_platform().name == "macos-arm64"
    monkeypatch.setattr("sys.platform", "linux")
    with pytest.raises(ValueError, match="no platform for this machine"):
        recipe.host_platform()
    monkeypatch.setenv("FAKETOOL_PLATFORM", "linux-x86_64")
    assert recipe.selected_platform().name == "linux-x86_64"


def test_wrong_binary(project):
    recipe = FakeTool(project)
    with pytest.raises(ValueError, match="faketool.exe for windows-x86_64"):
        recipe.build_stage(
            Platform("windows-x86_64", "win_amd64", "pe-arm64", "windows", "x86_64"), "1.2.3"
        )


def test_main(project, capsys):
    assert FakeTool(project).main(["platforms"]) == 0
    assert capsys.readouterr().out.split() == [p.name for p in PLATFORMS]
    assert FakeTool(project).main(["nope"]) == 2


@pytest.mark.parametrize(
    "platform, tag, script",
    [
        ("linux-x86_64", "manylinux_2_17_x86_64", "faketool"),
        ("macos-arm64", "macosx_11_0_arm64", "faketool"),
        ("windows-x86_64", "win_amd64", "faketool.exe"),
    ],
)
def test_build_wheel(project, monkeypatch, platform, tag, script):
    from hatchling.builders.wheel import WheelBuilder

    monkeypatch.setenv("FAKETOOL_PLATFORM", platform)
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    if os.name == "nt" and not platform.startswith("windows"):
        with pytest.raises(ValueError, match="executable bit"):
            next(WheelBuilder(str(project)).build(directory=str(project / "dist")))
        return
    wheel = Path(next(WheelBuilder(str(project)).build(directory=str(project / "dist"))))
    assert wheel.name == f"faketool_bin-1.2.3-py3-none-{tag}.whl"
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        data = "faketool_bin-1.2.3.data"
        assert f"{data}/scripts/{script}" in names
        assert archive.read(f"{data}/scripts/{script}") == BINARIES[platform]
        if not platform.startswith("windows"):  # Windows has no executable bit
            assert archive.getinfo(f"{data}/scripts/{script}").external_attr >> 16 & 0o111
        assert f"{data}/data/share/man/man1/faketool.1" in names
        assert "faketool_bin-1.2.3.dist-info/licenses/upstream/LICENSE" in names
        wheel_file = archive.read("faketool_bin-1.2.3.dist-info/WHEEL").decode()
        assert f"Tag: py3-none-{tag}" in wheel_file
        assert "Root-Is-Purelib: false" in wheel_file
        assert not [n for n in names if n.endswith(".py")]
    assert json.loads((project / "upstream" / "wheel.json").read_text())["tag"] == tag


class PackagedTool(FakeTool):
    package = "faketool"


@pytest.mark.parametrize(
    "platform, script", [("linux-x86_64", "faketool"), ("windows-x86_64", "faketool.exe")]
)
def test_build_packaged_wheel(project, monkeypatch, platform, script):
    from hatchling.builders.wheel import WheelBuilder

    if os.name == "nt" and not platform.startswith("windows"):
        pytest.skip("Windows builds only the Windows wheels")
    (project / "pyproject.toml").write_text(
        PYPROJECT.replace('dynamic = ["version"]', 'dynamic = ["version", "scripts"]')
    )
    (project / "hatch_build.py").write_text(
        (project / "hatch_build.py").read_text().replace("FakeTool", "PackagedTool")
    )
    monkeypatch.setenv("FAKETOOL_PLATFORM", platform)
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    wheel = Path(next(WheelBuilder(str(project)).build(directory=str(project / "dist"))))
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert f"faketool/data/bin/{script}" in names
        assert archive.read(f"faketool/data/bin/{script}") == BINARIES[platform]
        if not platform.startswith("windows"):
            assert archive.getinfo(f"faketool/data/bin/{script}").external_attr >> 16 & 0o111
        assert "faketool/data/share/man/man1/faketool.1" in names
        assert "faketool/__init__.py" in names
        assert not [n for n in names if ".data/" in n]
        entry_points = archive.read("faketool_bin-1.2.3.dist-info/entry_points.txt").decode()
        assert "faketool = faketool:faketool" in entry_points
        wheel_file = archive.read("faketool_bin-1.2.3.dist-info/WHEEL").decode()
        assert "Root-Is-Purelib: false" in wheel_file


def test_packaged_wheel_needs_dynamic_scripts(project, monkeypatch):
    from hatchling.builders.wheel import WheelBuilder

    (project / "hatch_build.py").write_text(
        (project / "hatch_build.py").read_text().replace("FakeTool", "PackagedTool")
    )
    monkeypatch.setenv("FAKETOOL_PLATFORM", "windows-x86_64")
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    with pytest.raises(ValueError, match='add "scripts" to project.dynamic'):
        next(WheelBuilder(str(project)).build(directory=str(project / "dist")))


def test_bad_package_name(project):
    class BadPackage(FakeTool):
        package = "fake-tool"

    with pytest.raises(ValueError, match="not a Python package name"):
        BadPackage(project).build_stage(PLATFORMS[2], "1.2.3")


def test_launcher(tmp_path):
    """The generated __init__.py starts the executable with the arguments and
    exits with its exit code."""
    from hatch_prebuilt import _launcher

    package = tmp_path / "faketool"
    (package / "data" / "bin").mkdir(parents=True)
    if os.name == "nt":
        # cmd.exe runs from any directory: it stands in for the tool.
        script = "faketool.exe"
        shutil.copy(
            Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe",
            package / "data" / "bin" / script,
        )
        args = ["/c", "echo", "hello", "&", "exit", "3"]
    else:
        script = "faketool"
        tool = package / "data" / "bin" / script
        tool.write_text('#!/bin/sh\necho "$@"\nexit 3\n')
        tool.chmod(0o755)
        args = ["hello"]
    (package / "__init__.py").write_text(_launcher("faketool", {script: b""}))
    result = subprocess.run(
        [sys.executable, "-c", "import faketool; faketool.faketool()", *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 3, result.stderr
    assert result.stdout.strip() == "hello"
    sys.path.insert(0, str(tmp_path))
    try:
        import faketool

        # The name and the return type of the 23.1.5 clang-include-cleaner wheels.
        assert faketool.get_executable("faketool") == package / "data" / "bin" / script
    finally:
        sys.path.remove(str(tmp_path))
        sys.modules.pop("faketool", None)
