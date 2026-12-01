"""Write a new wheel repository for a tool from the static binaries.

    python runbooks/new-wheel.py clang-query --summary "the LLVM tool that runs AST matchers" \
        --out ../clang-query-wheel

writes the files of cpp-linter/clang-query-wheel from templates/static-binaries-wheel/,
then pins the tool's releases in sources.json and sets llvm_version.txt to the
newest one, with `python -m hatch_prebuilt update` (install hatch-prebuilt 0.3 or
later first). See new-wheel.md for the rest: the repository, PyPI and the App.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATE = Path(__file__).parent / "templates" / "static-binaries-wheel"


def toml_text(value: str) -> str:
    """value, escaped for the inside of a TOML basic string."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def render(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    left = sorted(set(re.findall(r"\{\{([a-z]+)\}\}", text)))
    if left:
        raise SystemExit(f"no value for {', '.join(left)}")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "tool", help="the tool's name in the static binaries, e.g. clang-query"
    )
    parser.add_argument(
        "--summary",
        required=True,
        help='what the tool does, after "the tool, ", e.g. "the LLVM tool that runs AST matchers"',
    )
    parser.add_argument("--project", help="the name on PyPI (default: the tool's name)")
    parser.add_argument("--repo", help="the repository's name (default: <tool>-wheel)")
    parser.add_argument(
        "--headers",
        action="store_true",
        help="add clang's builtin headers, for a tool that parses code like clangd",
    )
    parser.add_argument(
        "--package",
        help="with --headers, the Python package of the tool, when the default"
        " (the tool's name with _) is taken on PyPI, e.g. clangd_bin",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="the new repository's directory"
    )
    parser.add_argument(
        "--no-update",
        action="store_true",
        help="do not pin the releases in sources.json",
    )
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z][a-z0-9-]*", args.tool):
        raise SystemExit(f"{args.tool!r} does not look like a tool name")
    values = {
        "tool": args.tool,
        "project": args.project or args.tool,
        "repo": args.repo or f"{args.tool}-wheel",
        "summary": args.summary,
        "recipe": "".join(
            f"{line}\n"
            for line in (
                "resource-headers = true" if args.headers else "",
                f'package = "{args.package}"' if args.package else "",
            )
            if line
        ),
    }
    out: Path = args.out
    if out.exists() and any(p.name != ".git" for p in out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    for source in sorted(TEMPLATE.rglob("*")):
        if source.is_dir():
            continue
        # pyproject.toml.in is not valid TOML until its placeholders are filled.
        target = out / source.relative_to(TEMPLATE).with_name(
            source.name.removesuffix(".in")
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.name == "LICENSE.md":
            shutil.copyfile(source, target)
        elif source.name == "pyproject.toml.in":
            toml_values = {key: toml_text(value) for key, value in values.items()}
            # The recipe lines are TOML already.
            toml_values["recipe"] = values["recipe"]
            target.write_text(
                render(source.read_text(encoding="utf-8"), toml_values),
                encoding="utf-8",
            )
        else:
            target.write_text(
                render(source.read_text(encoding="utf-8"), values), encoding="utf-8"
            )
        print(f"wrote {target}")

    pin = (
        f"cd {out} && python -m hatch_prebuilt update, then write the newest version"
        " it prints to llvm_version.txt"
    )
    if args.no_update:
        print(f"Next: {pin}")
        return 0
    (out / "llvm_version.txt").write_text("0.0.0\n")
    result = subprocess.run(
        [sys.executable, "-m", "hatch_prebuilt", "update"],
        cwd=out,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        raise SystemExit(
            "python -m hatch_prebuilt update failed. The files are written: install"
            f" hatch-prebuilt 0.3 or later (pip install 'hatch-prebuilt>=0.3'), then {pin}"
        )
    versions = result.stdout.split()
    if not versions:
        raise SystemExit(f"the static binaries have no release of {args.tool}")
    newest = max(versions, key=lambda v: tuple(int(part) for part in v.split(".")))
    (out / "llvm_version.txt").write_text(newest + "\n")
    print(
        f"pinned LLVM {', '.join(versions)} in sources.json; llvm_version.txt is {newest}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
