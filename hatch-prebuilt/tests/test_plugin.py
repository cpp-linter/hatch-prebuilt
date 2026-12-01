import json
import os
import zipfile
from pathlib import Path

import pytest
from test_static_binaries import FAKE, release  # noqa: F401 (fixture)

from hatch_prebuilt.__main__ import main
from hatch_prebuilt.plugin import load_recipe

PYPROJECT = """
[build-system]
requires = ["hatchling", "hatch-prebuilt"]
build-backend = "hatchling.build"

[project]
name = "clangd-bin"
dynamic = ["version", "scripts"]
license-files = ["upstream/LICENSE.TXT"]

[tool.hatch.metadata.hooks.prebuilt]
tools = ["clangd"]
resource-headers = true
package = "clangd_bin"
min-major = 18

[tool.hatch.build.targets.wheel]
bypass-selection = true

[tool.hatch.build.targets.wheel.hooks.prebuilt]
"""


@pytest.fixture
def project(tmp_path, monkeypatch, release):  # noqa: F811
    (tmp_path / "pyproject.toml").write_text(PYPROJECT)
    (tmp_path / "llvm_version.txt").write_text("23.1.6\n")
    monkeypatch.delenv("LLVM_VERSION", raising=False)
    monkeypatch.delenv("LLVM_PLATFORM", raising=False)
    return tmp_path


def test_commands(project, capsys):
    assert main(["update"], root=project) == 0
    assert capsys.readouterr().out.split() == ["23.1.6"]
    assert main(["versions"], root=project) == 0
    assert capsys.readouterr().out.split() == ["23.1.6"]
    assert main(["platforms"], root=project) == 0
    assert "windows-arm64" in capsys.readouterr().out.split()
    assert main(["info"], root=project) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["name"] == "clangd"
    assert info["version-file"] == "llvm_version.txt"
    assert info["platform-variable"] == "LLVM_PLATFORM"
    assert "aarch64-pc-windows-msvc" in info["uv-targets"].split()
    assert info["macosx-deployment-target"] == "15.0"
    assert info["static-binaries-tools"] == ["clangd"]
    assert main(["release-notes"], root=project) == 0
    notes = capsys.readouterr().out
    assert notes.startswith(
        "Python wheels of `clangd` from [LLVM 23.1.6]"
        "(https://github.com/llvm/llvm-project/releases/tag/llvmorg-23.1.6), repackaged"
        " unchanged from the [static binaries release llvm-23.1.6]"
    )
    assert ", with clang's builtin headers.\n" in notes
    assert "pip install clangd-bin==23.1.6\n" in notes
    assert main(["release-notes", "23.1.6.1"], root=project) == 0
    assert "clangd-bin/23.1.6.1/" in capsys.readouterr().out
    assert main(["nope"], root=project) == 2
    assert "usage: python -m hatch_prebuilt" in capsys.readouterr().err


def test_hatch_build_fallback(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "mytool-bin"\n')
    (tmp_path / "hatch_build.py").write_text(
        "from pathlib import Path\n"
        "from hatch_prebuilt import Recipe\n"
        "class Tool(Recipe):\n"
        "    name = 'mytool'\n"
        "    version_file = 'mytool_version.txt'\n"
        "RECIPE = Tool(Path(__file__).parent)\n"
    )
    assert main(["info"], root=tmp_path) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["name"] == "mytool"
    assert info["version-file"] == "mytool_version.txt"
    assert "static-binaries-tools" not in info
    assert main(["release-notes", "1.2.3.post1"], root=tmp_path) == 0
    notes = capsys.readouterr().out
    assert notes.startswith("Python wheels of `mytool` 1.2.3, repackaged unchanged.")
    assert "pip install mytool-bin==1.2.3.post1" in notes


def test_no_recipe(tmp_path):
    with pytest.raises(SystemExit, match="no recipe"):
        main(["info"], root=tmp_path)


@pytest.mark.parametrize(
    "config, error",
    [
        ({"tools": ["clangd"], "colour": "red"}, "unknown option colour"),
        ({"recipe": "github", "tools": ["clangd"]}, "unknown recipe 'github'"),
        ({}, "set tools"),
        ({"tools": "clangd"}, "set tools"),
    ],
)
def test_bad_config(tmp_path, config, error):
    with pytest.raises(ValueError, match=error):
        load_recipe(tmp_path, config)


def test_default_package(tmp_path):
    recipe = load_recipe(tmp_path, {"tools": ["clang-include-cleaner"], "resource-headers": True})
    assert recipe.package == "clang_include_cleaner"
    assert recipe.name == "clang-include-cleaner"
    assert not load_recipe(tmp_path, {"tools": ["clang-apply-replacements"]}).package


@pytest.mark.parametrize(
    "platform, tag, script",
    [
        ("linux-amd64", "manylinux_2_17_x86_64", "clangd"),
        ("windows-arm64", "win_arm64", "clangd.exe"),
    ],
)
def test_build_wheel(project, monkeypatch, platform, tag, script):
    """pyproject.toml alone configures the build: no hatch_build.py."""
    from hatchling.builders.wheel import WheelBuilder

    if os.name == "nt" and not platform.startswith("windows"):
        pytest.skip("Windows builds only the Windows wheels")
    assert main(["update"], root=project) == 0
    monkeypatch.setenv("LLVM_PLATFORM", platform)
    wheel = Path(next(WheelBuilder(str(project)).build(directory=str(project / "dist"))))
    assert wheel.name.startswith("clangd_bin-23.1.6-py3-none-")
    assert tag in wheel.name
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert archive.read(f"clangd_bin/data/bin/{script}") == FAKE[platform]
        assert "clangd_bin/data/lib/clang/23/include/stddef.h" in names
        assert "clangd_bin/__init__.py" in names
        assert "clangd_bin-23.1.6.dist-info/licenses/upstream/LICENSE.TXT" in names
        entry_points = archive.read("clangd_bin-23.1.6.dist-info/entry_points.txt").decode()
        assert "clangd = clangd_bin:clangd" in entry_points
