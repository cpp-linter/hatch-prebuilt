"""Check an installed {{project}} wheel the way a user would use it.

Run it with the Python of the environment the wheel was installed into:

    python tests/smoke_test.py --version 23.1.6

or, for an installation outside an environment such as `uv tool install` or
`pip install --user`, with the directory the command was installed into:

    python tests/smoke_test.py --version 23.1.6 --bin ~/.local/bin

It checks that `{{tool}}` on PATH is the command from this environment and
reports the expected LLVM version. Add a check that runs the tool on a small
input, the way clang-include-cleaner-wheel and clang-apply-replacements-wheel
do: --version alone does not show that the tool works.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

WINDOWS = sys.platform == "win32"
TOOL = "{{tool}}"


def run(*cmd: str) -> str:
    print("+", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(result.stdout, result.stderr, sep="\n")
        raise SystemExit(f"command failed with exit code {result.returncode}")
    return result.stdout + result.stderr


def check_installed(llvm: str, bin_dir: str | None) -> str:
    """Return the path of the tool, after checking it is the one in bin_dir
    (default: this environment's scripts directory)."""
    scripts = Path(bin_dir or sysconfig.get_path("scripts"))
    expected = scripts / (f"{TOOL}.exe" if WINDOWS else TOOL)
    found = shutil.which(TOOL, path=str(scripts) + os.pathsep + os.environ["PATH"])
    if (
        not expected.is_file()
        or found is None
        or Path(found).resolve() != expected.resolve()
    ):
        raise SystemExit(f"{TOOL} on PATH is {found}, expected {expected}")
    out = run(found, "--version")
    if not re.search(rf"version (?<![\d.]){re.escape(llvm)}(?![\d.])", out):
        raise SystemExit(f"{TOOL} --version does not report LLVM {llvm}:\n{out}")
    print(f"ok: {found} is LLVM {llvm}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, help="wheel or LLVM version")
    parser.add_argument("--bin", help="the directory the command was installed into")
    args = parser.parse_args()

    llvm = ".".join(args.version.split(".")[:3])
    check_installed(llvm, args.bin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
