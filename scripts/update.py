"""Update the packages of one upstream project to its latest release.

    python scripts/update.py LLVM

For every package whose [tool.wheels] upstream is LLVM (the default for the
static binaries), find the latest version (the static binaries' index.json, or
the package's latest-command), and when it is newer than the version file,
update the package (`python -m hatch_prebuilt update`, or its update-command)
and write the version file. automation.yml then opens one pull request with
all of them. Run it from the root of the repository, with hatch-prebuilt
installed.

Outputs (to $GITHUB_OUTPUT in a workflow): updated (true or false), branch,
title, and body, the pull request's.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request

import _packages
from _packages import Package

_index: dict | None = None


def static_binaries_latest(tool: str) -> str:
    """The newest version of tool in the static binaries."""
    global _index
    if _index is None:
        with urllib.request.urlopen(_packages.STATIC_BINARIES_INDEX, timeout=60) as response:
            _index = json.load(response)
    entries = _index["versions"]
    if isinstance(entries, dict):  # keyed by LLVM major version
        entries = entries.values()
    versions = [entry["version"] for entry in entries if tool in entry.get("tools", {})]
    if not versions:
        raise SystemExit(f"the static binaries have no release of {tool}")
    return max(versions, key=_packages.version_key)


def run(command: str, package: Package, **env: str) -> str:
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", command],
        cwd=package.path,
        env={**os.environ, "VERSION_FILE": package.version_file, **env},
        capture_output=True,
        text=True,
        check=False,
    )
    sys.stderr.write(result.stderr)
    if result.returncode != 0:
        raise SystemExit(f"{package.directory}: `{command}` failed")
    return result.stdout.strip()


def latest(package: Package) -> str:
    command = package.config.get("latest-command")
    if command:
        version = run(command, package).removeprefix("v")
    else:
        version = static_binaries_latest(package.tools[0])
    if not version.replace(".", "").isdigit():
        raise SystemExit(f"{package.directory}: unexpected {package.upstream} version {version!r}")
    return version


def is_newer(latest: str, packaged: str) -> bool:
    """Whether the upstream version latest is newer than the packaged one,
    comparing only the upstream part: 23.1.6.1 and 23.1.6.post1 package 23.1.6."""
    upstream = packaged.split(".post")[0].split(".")[: len(latest.split("."))]
    return _packages.version_key(latest) > _packages.version_key(".".join(upstream))


def update(package: Package, version: str) -> None:
    command = package.config.get("update-command")
    if command:
        run(command, package, VERSION=version)
    elif package.static_binaries:
        run(f'"{sys.executable}" -m hatch_prebuilt update', package)
    (package.path / package.version_file).write_text(version + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("upstream", help="the upstream project, e.g. LLVM or ccache")
    args = parser.parse_args(argv)

    packages = [
        package
        for package in _packages.wheels(_packages.load())
        if package.upstream == args.upstream
    ]
    if not packages:
        raise SystemExit(f"no package has upstream {args.upstream!r}")
    changes = []
    for package in packages:
        packaged, new = package.version(), latest(package)
        print(f"{package.name}: {packaged}, latest {args.upstream} release {new}", file=sys.stderr)
        if is_newer(new, packaged):
            update(package, new)
            changes.append((package, packaged, new))

    if not changes:
        _packages.write_outputs({"updated": "false"})
        return 0
    versions = sorted({new for _, _, new in changes}, key=_packages.version_key)
    title = f"feat: update {args.upstream} to {' and '.join(versions)}"
    lines = [
        f"{args.upstream} {', '.join(versions)} is out. This updates:",
        "",
        *(f"- `{package.name}` {old} → {new}" for package, old, new in changes),
        "",
        (
            "The CI builds and tests the new wheels. Once this merges, automation.yml"
            " releases each new version, which uploads its wheels to PyPI."
        ),
    ]
    _packages.write_outputs(
        {
            "updated": "true",
            "branch": "update-" + args.upstream.lower().replace(" ", "-"),
            "title": title,
            "body": "\n".join(lines),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
