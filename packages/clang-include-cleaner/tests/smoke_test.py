"""Check an installed clang-include-cleaner wheel the way a user would use it.

Run it with the Python of the environment the wheel was installed into:

    python tests/smoke_test.py --version 23.1.6

or, for an installation outside an environment such as `uv tool install` or
`pip install --user`, with the directory the command was installed into:

    python tests/smoke_test.py --version 23.1.6 --bin ~/.local/bin

It checks that `clang-include-cleaner` on PATH is the command from this
environment and reports the expected LLVM version, then runs it on a small
file that includes one unused header and one builtin header (<stddef.h>,
which only resolves when the tool finds the clang headers from the wheel).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

WINDOWS = sys.platform == "win32"
TOOL = "clang-include-cleaner"

SOURCES = {
    "used.h": "#pragma once\nint used();\n",
    "unused.h": "#pragma once\nint unused();\n",
    "main.c": (
        "#include <stddef.h>\n"
        '#include "used.h"\n'
        '#include "unused.h"\n'
        "size_t answer(void) { return (size_t)used(); }\n"
    ),
}


def run(*cmd: str, cwd: Path | None = None) -> str:
    print("+", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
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
    if f"LLVM version {llvm}" not in out:
        raise SystemExit(f"{TOOL} --version does not report LLVM {llvm}:\n{out}")
    print(f"ok: {found} is LLVM {llvm}")
    return found


def check_unused_include(tool: str, work: Path) -> None:
    for name, text in SOURCES.items():
        (work / name).write_text(text)
    out = run(tool, "--print=changes", "main.c", "--", "-xc", cwd=work)
    print(out)
    changes = [line.strip() for line in out.splitlines() if line.strip()]
    if changes != ['- "unused.h" @Line:3']:
        raise SystemExit(f"unexpected changes, expected only unused.h to go:\n{out}")
    print(
        "ok: clang-include-cleaner finds the unused include, with the builtin headers"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, help="wheel or LLVM version")
    parser.add_argument("--bin", help="the directory the command was installed into")
    args = parser.parse_args()

    llvm = ".".join(args.version.split(".")[:3])
    tool = check_installed(llvm, args.bin)
    with tempfile.TemporaryDirectory() as tmp:
        check_unused_include(tool, Path(tmp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
