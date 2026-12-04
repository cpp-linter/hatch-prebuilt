"""Release every wheel package whose version file has a new version.

    python scripts/release.py [--draft] [--dry-run]

Runs on main after each push (automation.yml). For every wheel package, the
release is <package>-v<version>, from its version file. When neither that
release nor that version on PyPI exists yet, it creates the release, with the
install notes from the recipe and the changes to the package's directory since
its previous release. Published with the cpp-linter-publisher App's token, the
release starts publish.yml, which uploads the wheels to PyPI. With --draft
(no App), it leaves a draft for a person to publish.

Needs GH_TOKEN and GITHUB_REPOSITORY, a checkout with the tags, and
hatch-prebuilt installed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

import _packages
from _packages import Package


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def gh_api(path: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", "api", path, *args], capture_output=True, text=True, check=False)


def released(repository: str, tag: str) -> bool:
    """Whether the release exists (a draft has no tag yet, so it does not count)."""
    return gh_api(f"repos/{repository}/releases/tags/{tag}", "--silent").returncode == 0


def drafts(repository: str) -> set[str]:
    """The tags of the release drafts, so that a run without the App drafts each
    release once."""
    result = gh_api(
        f"repos/{repository}/releases?per_page=100",
        "--paginate",
        "--jq",
        ".[] | select(.draft) | .tag_name",
    )
    return set(result.stdout.split()) if result.returncode == 0 else set()


def on_pypi(package: Package, version: str) -> bool:
    url = f"https://pypi.org/pypi/{package.name}/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=60):
            return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


def previous_tag(package: Package) -> str:
    """The package's newest release tag in this repository, if any."""
    tags = git("tag", "--list", f"{package.name}-v*").split()
    tags = [tag for tag in tags if _packages.TAG.match(tag)]
    return max(tags, key=lambda tag: _packages.version_key(tag), default="")


def notes(package: Package, version: str, repository: str) -> str:
    # A package's own commands do not need the App's token.
    env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    command = package.config.get("release-notes-command")
    if command:
        header = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", command],
            cwd=package.path,
            env={**env, "VERSION": version},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    else:
        header = subprocess.run(
            [sys.executable, "-m", "hatch_prebuilt", "release-notes", version],
            cwd=package.path,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    parts = [header.strip()]
    previous = previous_tag(package)
    if previous:
        log = git("log", "--format=- %s", f"{previous}..HEAD", "--", package.directory)
        if log:
            parts.append("## Changes\n\n" + log)
        parts.append(
            f"**Full changelog**: https://github.com/{repository}/compare/"
            f"{previous}...{package.tag(version)}"
        )
    elif package.config.get("moved-from"):
        moved = package.config["moved-from"]
        parts.append(
            f"Earlier releases are in [{moved}](https://github.com/{moved}/releases),"
            " where this package lived before."
        )
    return "\n\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--draft", action="store_true", help="leave drafts, do not publish")
    parser.add_argument("--dry-run", action="store_true", help="only print what it would do")
    args = parser.parse_args(argv)
    repository = os.environ.get("GITHUB_REPOSITORY", "cpp-linter/wheels")
    target = os.environ.get("GITHUB_SHA") or git("rev-parse", "HEAD")

    drafted = drafts(repository)
    for package in _packages.wheels(_packages.load()):
        version = package.version()
        tag = package.tag(version)
        if released(repository, tag):
            print(f"{tag}: released")
            continue
        if tag in drafted:
            print(f"::notice::{tag} is drafted: publish the draft to release it")
            continue
        if on_pypi(package, version):
            print(f"{tag}: {package.name} {version} is on PyPI already, no release")
            continue
        body = notes(package, version, repository)
        if args.dry_run:
            print(f"{tag}: would release\n{body}")
            continue
        fields = {
            "tag_name": tag,
            "target_commitish": target,
            "name": f"{package.name} {version}",
            "body": body,
            "draft": args.draft,
            # One repository, many packages: no release is "the latest".
            "make_latest": "false",
        }
        result = subprocess.run(
            ["gh", "api", f"repos/{repository}/releases", "--input", "-"],
            input=json.dumps(fields),
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            print(result.stdout, result.stderr, file=sys.stderr)
            raise SystemExit(f"::error::Could not create the release {tag}")
        if args.draft:
            print(
                f"::notice::Drafted {tag}. Publish it by hand: without the"
                " cpp-linter-publisher App, a release published here would not start"
                " publish.yml."
            )
        else:
            print(f"{tag}: released")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
