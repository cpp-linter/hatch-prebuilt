"""Build Python wheels that install prebuilt executables unchanged.

A wheel repository describes its tool in a small `hatch_build.py`: a
:class:`Recipe` subclass that lists the platforms and says how to get the
files for one version and platform. This package does the rest: picks the
version and platform, checks every executable, works out the wheel tag, and
gives hatchling the files, so pip and uv install the executables unchanged
into the environment's bin/ (Scripts\\ on Windows), with no Python wrapper in
between. A tool that finds its own files next to it (clang's builtin headers)
sets :attr:`Recipe.package` instead: see there::

    # hatch_build.py
    from pathlib import Path
    from hatch_prebuilt import Platform, Recipe, Staged

    class MyTool(Recipe):
        name = "mytool"
        version_file = "mytool_version.txt"
        platform_variable = "MYTOOL_PLATFORM"
        platforms = (Platform("linux-x86_64", "manylinux_2_17_x86_64", "elf-x86_64", "linux", "x86_64"),)

        def stage(self, platform, version):
            ...
            return Staged(scripts={"mytool": binary}, licenses={"LICENSE": text})

    RECIPE = MyTool(Path(__file__).parent)
    get_metadata_hook, get_build_hook = RECIPE.hooks()

    if __name__ == "__main__":
        raise SystemExit(RECIPE.main())

and pyproject.toml enables both hooks::

    [project]
    dynamic = ["version"]
    license-files = ["upstream/LICENSE"]

    [tool.hatch.metadata.hooks.custom]
    [tool.hatch.build.targets.wheel]
    bypass-selection = true
    [tool.hatch.build.targets.wheel.hooks.custom]

`python hatch_build.py platforms` prints the platform names, one per line,
for CI to build each one with ``<platform_variable>=<name> python -m build
--wheel``.
"""

from __future__ import annotations

import json
import os
import platform as host
import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .binary import check_binary, extract, macos_tag
from .download import cached_download, check_sha512, http_get, log, verify_minisign

__all__ = [
    "Platform",
    "Recipe",
    "Staged",
    "cached_download",
    "check_binary",
    "check_sha512",
    "extract",
    "http_get",
    "log",
    "macos_tag",
    "verify_minisign",
]


@dataclass(frozen=True)
class Platform:
    """One wheel: a platform the recipe has executables for."""

    name: str
    """The platform's name in the repository, e.g. ``linux-amd64``."""
    tag: str
    """The wheel's platform tag (a compressed tag set is fine). ``{macos}`` is
    replaced with the minimum macOS version that the executables declare."""
    check: str
    """What every executable must be, see :func:`check_binary`."""
    os: str
    """``linux``, ``macos`` or ``windows``: picks the platform of the build
    machine when no platform is given."""
    arch: str
    """``x86_64``, ``arm64``, ``riscv64``, ``s390x`` or ``universal`` (macOS)."""
    extra: Mapping[str, Any] = field(default_factory=dict)
    """Anything else the recipe needs, e.g. the upstream archive name."""

    @property
    def exe(self) -> str:
        """The executable suffix: ``.exe`` on Windows."""
        return ".exe" if self.os == "windows" else ""


@dataclass
class Staged:
    """The files of one wheel, as :meth:`Recipe.stage` returns them."""

    scripts: dict[str, bytes]
    """Executables, by file name (with .exe on Windows), for bin/."""
    licenses: dict[str, bytes] = field(default_factory=dict)
    """License files, by file name. They are written to upstream/, where
    pyproject.toml's ``license-files`` finds them."""
    data: dict[str, bytes] = field(default_factory=dict)
    """Other files, by path in the environment, e.g. share/man/man1/x.1."""


class Recipe:
    """What a wheel repository packages. Subclass it in hatch_build.py."""

    name: str = ""
    """The tool's name, for messages."""
    version_file: str = ""
    """The file that holds the wheel version, relative to the repository."""
    version_variable: str = ""
    """An environment variable that overrides the version file, so CI can
    build other versions. Empty means the version file only."""
    version_pattern: str = r"\d+(\.\d+)+(\.post\d+)?"
    """What a wheel version looks like."""
    platform_variable: str = ""
    """The environment variable that names the platform to build."""
    platforms: Sequence[Platform] = ()
    package: str = ""
    """A Python package name, for a tool that finds its own files through the
    path of its executable, e.g. clang's builtin headers in
    ``../lib/clang/<major>/include``.

    By default the executables go to the environment's bin/ and the data
    files to its root, and the tool finds them from there. But some
    installers put the scripts somewhere else: ``uv tool install`` copies
    them to ``~/.local/bin`` on Windows, and ``pip install --user`` on Windows
    puts them under ``%APPDATA%\\Python\\Python3xx\\Scripts``, away from the
    data. With a package, the executables go to ``<package>/data/bin/`` and
    the data files to ``<package>/data/``, which always stay together, and
    each executable gets a console script that starts it: ``os.execv`` on
    Linux and macOS, so no Python process stays around, and a child process
    on Windows. Data files of two such wheels can no longer clash either."""
    uv_targets: Sequence[str] = ()
    """``uv --python-platform`` targets that must each find one of the wheels,
    for CI to check."""
    macosx_deployment_target: str = ""
    """The oldest macOS that the macOS wheels run on, when it is newer than
    uv assumes, for CI's uv check."""
    project: str = ""
    """The project's name on PyPI, from pyproject.toml, for the release notes.
    ``python -m hatch_prebuilt`` sets it."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.stage_dir = self.root / "upstream"
        self.cache = self.root / ".cache" / "downloads"

    # --- what a recipe implements ------------------------------------------

    def stage(self, platform: Platform, version: str) -> Staged:
        """Download and verify the files of one version for one platform."""
        raise NotImplementedError

    def upstream_version(self, version: str) -> str:
        """The upstream version inside a wheel version: 4.14.3.post1 -> 4.14.3."""
        return version.split(".post")[0]

    def release_notes(self, version: str) -> str:
        """The Markdown at the top of the GitHub release of a version."""
        project = self.project or self.name
        return (
            f"Python wheels of `{self.name}` {self.upstream_version(version)}, repackaged"
            " unchanged.\n\n"
            f"```bash\npip install {project}=={version}\n```\n\n"
            f"The wheels are on [PyPI](https://pypi.org/project/{project}/{version}/) and"
            " attached below.\n"
        )

    def commands(self) -> dict[str, Callable[[list[str]], int]]:
        """Extra commands for ``python hatch_build.py <command> [args]``."""
        return {}

    # --- versions and platforms --------------------------------------------

    def wheel_version(self) -> str:
        version = os.environ.get(self.version_variable, "") if self.version_variable else ""
        if not version:
            version = (self.root / self.version_file).read_text().strip()
        if not re.fullmatch(self.version_pattern, version):
            raise ValueError(f"bad version {version!r} for {self.name}")
        return version

    def get_platform(self, name: str) -> Platform:
        for platform in self.platforms:
            if platform.name == name:
                return platform
        choices = ", ".join(p.name for p in self.platforms)
        raise ValueError(f"{self.name} has no platform {name!r}; choose one of {choices}")

    def host_platform(self) -> Platform:
        machine = host.machine().lower()
        arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
        os_name = {"darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform)
        if os_name.startswith("linux"):
            os_name = "linux"
        for platform in self.platforms:
            if platform.os == os_name and platform.arch in (arch, "universal"):
                return platform
        raise ValueError(
            f"{self.name} has no platform for this machine ({os_name} {arch}); "
            f"set {self.platform_variable} to one of " + ", ".join(p.name for p in self.platforms)
        )

    def selected_platform(self) -> Platform:
        name = os.environ.get(self.platform_variable, "") if self.platform_variable else ""
        return self.get_platform(name) if name else self.host_platform()

    # --- staging -------------------------------------------------------------

    def build_stage(self, platform: Platform, version: str) -> str:
        """Stage the files of one wheel in upstream/; return its platform tag."""
        log(f"{self.name} {version} for {platform.name}")
        if os.name == "nt" and platform.os != "windows":
            # The wheel takes each file's mode from the file system, and
            # Windows has no executable bit to give the scripts.
            raise ValueError(
                f"build the {platform.name} wheel on Linux or macOS: on Windows its "
                "executables would lose their executable bit"
            )
        staged = self.stage(platform, version)
        if not staged.scripts:
            raise ValueError(f"{self.name}: no executables for {platform.name}")
        minimums: set[str] = set()
        for script, data in staged.scripts.items():
            try:
                minimum = check_binary(data, platform.check)
            except ValueError as exc:
                raise ValueError(f"{script} for {platform.name}: {exc}") from None
            if minimum:
                minimums.add(minimum)
        tag = macos_tag(platform.tag, minimums)

        shutil.rmtree(self.stage_dir, ignore_errors=True)
        if self.package:
            if not self.package.isidentifier():
                raise ValueError(f"{self.package!r} is not a Python package name")
            bin_dir = f"package/{self.package}/data/bin"
            data_dir = f"package/{self.package}/data"
            launcher = self.stage_dir / "package" / self.package / "__init__.py"
            launcher.parent.mkdir(parents=True)
            launcher.write_text(_launcher(self.name, staged.scripts), encoding="utf-8")
        else:
            bin_dir, data_dir = "bin", "data"
        for subdir, files in (
            (bin_dir, staged.scripts),
            (data_dir, staged.data),
            ("", staged.licenses),
        ):
            for name, data in files.items():
                if ".." in Path(name).parts or Path(name).is_absolute():
                    raise ValueError(f"unsafe path {name!r}")
                path = self.stage_dir / subdir / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                if subdir == bin_dir:
                    path.chmod(0o755)
        manifest = {
            "tag": tag,
            "package": self.package,
            "scripts": sorted(staged.scripts),
            "data": sorted(staged.data),
        }
        (self.stage_dir / "wheel.json").write_text(json.dumps(manifest, indent=2))
        return tag

    def staged_scripts(self) -> list[str]:
        """The executables staged by :meth:`build_stage`."""
        return json.loads((self.stage_dir / "wheel.json").read_text())["scripts"]

    # --- hatchling hooks ---------------------------------------------------

    def update_metadata(self, metadata: dict) -> None:
        """The metadata hook: set the version and stage the files, before
        hatchling reads ``license-files``."""
        version = self.wheel_version()
        metadata["version"] = version
        self.build_stage(self.selected_platform(), version)
        if self.package:
            if "scripts" not in metadata.get("dynamic", ()):
                raise ValueError(
                    f"{self.name} installs its executables through console "
                    'scripts: add "scripts" to project.dynamic in pyproject.toml'
                )
            metadata["scripts"] = {
                _command(name): f"{self.package}:{_function(name)}"
                for name in self.staged_scripts()
            }

    def initialize_build(self, target_name: str, build_data: dict) -> None:
        """The build hook: put the files staged by the metadata hook into the wheel."""
        if target_name != "wheel":
            raise RuntimeError(f"{self.name or 'this project'} is published as wheels only")
        manifest_file = self.stage_dir / "wheel.json"
        if not manifest_file.is_file():
            raise RuntimeError(f"{manifest_file} is missing; the metadata hook did not run")
        manifest = json.loads(manifest_file.read_text())
        build_data["pure_python"] = False
        build_data["tag"] = f"py3-none-{manifest['tag']}"
        if manifest["package"]:
            package = manifest["package"]
            build_data["force_include"][str(self.stage_dir / "package" / package)] = package
            return
        for name in manifest["scripts"]:
            build_data["shared_scripts"][str(self.stage_dir / "bin" / name)] = name
        for name in manifest["data"]:
            build_data["shared_data"][str(self.stage_dir / "data" / name)] = name

    def hooks(self) -> tuple[Callable[[], type], Callable[[], type]]:
        """The hatchling hooks, as ``get_metadata_hook, get_build_hook``, for
        a recipe in hatch_build.py. A recipe that pyproject.toml configures
        uses the ``prebuilt`` hooks instead, see :mod:`hatch_prebuilt.plugin`.

        hatchling is only imported when it asks for a hook, so
        ``python hatch_build.py`` works without it.
        """
        return self._metadata_hook, self._build_hook

    def _metadata_hook(self) -> type:
        from hatchling.metadata.plugin.interface import MetadataHookInterface

        recipe = self

        class PrebuiltMetadataHook(MetadataHookInterface):
            def update(self, metadata: dict) -> None:
                recipe.update_metadata(metadata)

        return PrebuiltMetadataHook

    def _build_hook(self) -> type:
        from hatchling.builders.hooks.plugin.interface import BuildHookInterface

        recipe = self

        class PrebuiltBuildHook(BuildHookInterface):
            def initialize(self, version: str, build_data: dict) -> None:
                recipe.initialize_build(self.target_name, build_data)

        return PrebuiltBuildHook

    # --- command line ------------------------------------------------------

    def main(self, argv: list[str] | None = None, prog: str = "python hatch_build.py") -> int:
        """``python hatch_build.py info | platforms | <recipe command> [args]``."""
        args = sys.argv[1:] if argv is None else argv
        commands: dict[str, Callable[[list[str]], int]] = {
            "info": self._print_info,
            "platforms": self._print_platforms,
            "release-notes": self._print_release_notes,
            **self.commands(),
        }
        if not args or args[0] not in commands:
            print(f"usage: {prog} {' | '.join(commands)}", file=sys.stderr)
            return 2
        return commands[args[0]](args[1:])

    def info(self) -> dict[str, Any]:
        """What CI needs to know to build and test the wheels."""
        return {
            "name": self.name,
            "version-file": self.version_file,
            "version-variable": self.version_variable,
            "platform-variable": self.platform_variable,
            "uv-targets": " ".join(self.uv_targets),
            "macosx-deployment-target": self.macosx_deployment_target,
        }

    def _print_info(self, args: list[str]) -> int:
        print(json.dumps(self.info(), indent=2))
        return 0

    def _print_release_notes(self, args: list[str]) -> int:
        """``release-notes [VERSION]``, by default the wheel version."""
        print(self.release_notes(args[0] if args else self.wheel_version()), end="")
        return 0

    def _print_platforms(self, args: list[str]) -> int:
        print("\n".join(p.name for p in self.platforms))
        return 0


def _command(script: str) -> str:
    """The command of an executable: mytool.exe -> mytool."""
    return script.removesuffix(".exe")


def _function(script: str) -> str:
    """The launcher function of an executable: clang-include-cleaner -> clang_include_cleaner."""
    return re.sub(r"\W", "_", _command(script))


def _launcher(name: str, scripts: Mapping[str, bytes]) -> str:
    """The __init__.py of a package that holds the executables (Recipe.package)."""
    functions = "".join(
        f"\n\ndef {_function(script)}():\n    _run({json.dumps(script)})\n"
        for script in sorted(scripts)
    )
    return f'''"""Start the {name} executables that this package holds in data/bin/.

The console scripts of this package call these functions. Generated by
hatch-prebuilt.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "bin")


def get_executable(name):
    """The path of one of the executables in this package, by command name."""
    suffix = ".exe" if sys.platform == "win32" and not name.endswith(".exe") else ""
    return Path(BIN, name + suffix)


def _run(script):
    path = os.path.join(BIN, script)
    args = [path] + sys.argv[1:]
    if sys.platform != "win32":
        os.execv(path, args)
    # Windows has no exec: run the executable as a child process. Ctrl+C
    # reaches it directly, so this process waits for it to exit instead.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    sys.exit(subprocess.call(args))
{functions}'''
