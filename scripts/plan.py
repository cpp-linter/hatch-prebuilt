"""Work out what a workflow run builds, as step outputs.

    python scripts/plan.py --base SHA --head SHA   # ci.yml: the packages a change touches
    python scripts/plan.py --all                   # ci.yml, by hand: every package
    python scripts/plan.py --tag clangd-bin-v23.1.6               # publish.yml, on a release
    python scripts/plan.py --package clangd-bin --versions "22.1.8"  # publish.yml, by hand
    python scripts/plan.py --upstreams             # automation.yml: the upstream projects

Outputs (to $GITHUB_OUTPUT in a workflow):
  wheels     JSON list of binary-wheels.yml inputs, one per package to build
  extras     JSON list of the extra smoke tests of those packages
  package, kind (plugin or wheel), versions, tag     for --tag and --package
  upstreams  JSON list of upstream names, for --upstreams
"""

from __future__ import annotations

import argparse
import json
import subprocess

import _packages
from _packages import PLUGIN, Package

# A change to one of these can break any package, so it builds them all.
SHARED = (
    f"packages/{PLUGIN}/",
    "scripts/",
    ".github/workflows/binary-wheels.yml",
    ".github/workflows/ci.yml",
)


def changed_files(base: str, head: str) -> list[str] | None:
    """The files that differ between base and head, or None for everything."""
    if not base or set(base) == {"0"}:
        return None  # a new branch: no base to compare with
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(f"::warning::git diff {base}...{head} failed, building everything")
        return None
    return result.stdout.split()


def affected(files: list[str] | None, packages: dict[str, Package]) -> list[Package]:
    """The wheel packages that a change to files can break."""
    every = _packages.wheels(packages)
    if files is None:
        return every
    names = set()
    for file in files:
        if file.startswith(SHARED):
            return every
        parts = file.split("/")
        if len(parts) > 2 and parts[0] == "packages" and parts[1] in packages:
            names.add(parts[1])
    return [package for package in every if package.name in names]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", help="the commit to compare with")
    parser.add_argument("--head", default="HEAD", help="the commit to build")
    parser.add_argument("--all", action="store_true", help="build every package")
    parser.add_argument("--tag", help="a release tag, e.g. clangd-bin-v23.1.6")
    parser.add_argument("--package", help="the package to publish by hand")
    parser.add_argument("--versions", default="", help="the versions to build")
    parser.add_argument("--upstreams", action="store_true", help="list the upstream projects")
    args = parser.parse_args(argv)
    packages = _packages.load()

    if args.upstreams:
        names = sorted({package.upstream for package in _packages.wheels(packages)})
        _packages.write_outputs({"upstreams": json.dumps(names)})
        return 0

    if args.tag or args.package:
        if args.tag:
            package, version = _packages.parse_tag(args.tag, packages)
            versions = version
        elif args.package in packages:
            package = packages[args.package]
            versions = " ".join(v.removeprefix("v") for v in args.versions.split())
        else:
            raise SystemExit(f"no package {args.package!r}: one of {', '.join(packages)}")
        if not package.is_plugin:
            current = package.version()
            if not versions:
                versions = current
            if args.tag and versions != current:
                raise SystemExit(
                    f"{args.tag} releases {versions}, but {package.directory}/"
                    f"{package.version_file} says {current}"
                )
        elif args.package:
            # Built off a tag, hatch-vcs makes a local version (0.3.1.dev7+g1234abc)
            # that neither PyPI nor TestPyPI takes.
            raise SystemExit(f"release {PLUGIN} with a {PLUGIN}-v<version> release")
        _packages.write_outputs(
            {
                "package": package.name,
                "kind": "plugin" if package.is_plugin else "wheel",
                "versions": versions,
                "tag": args.tag or "",
                "wheels": json.dumps([] if package.is_plugin else [package.matrix()]),
            }
        )
        return 0

    files = None if args.all else changed_files(args.base or "", args.head)
    found = affected(files, packages)
    _packages.write_outputs(
        {
            "wheels": json.dumps([package.matrix() for package in found]),
            "extras": json.dumps([test for package in found for test in package.extra_tests()]),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
