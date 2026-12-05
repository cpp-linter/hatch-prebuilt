"""Check an installed include-what-you-use wheel the way a user would use it.

Run it with the Python of the environment the wheel was installed into:

    python tests/smoke_test.py --version 0.27

or, for an installation outside an environment such as `uv tool install` or
`pip install --user`, with the directory the commands were installed into:

    python tests/smoke_test.py --version 0.27 --bin ~/.local/bin

It checks that `include-what-you-use` on PATH is the command from there and
reports the versions in sources.json, that it finds clang's builtin headers,
and that iwyu_tool.py and fix_includes.py remove an unused #include from a
small project.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

WINDOWS = sys.platform == "win32"
ROOT = Path(__file__).resolve().parent.parent
SOURCES = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))

# Only clang's builtin headers, so no system SDK or compiler is needed:
# -nostdlibinc leaves clang's resource directory as the only include path.
SOURCE = """\
#include <stddef.h>
#include <stdint.h>

size_t length = 0;
"""
FLAGS = ["-ffreestanding", "-nostdlibinc"]


def run(*cmd: str, cwd: Path | None = None, stdin: str | None = None) -> str:
    print("+", " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=cwd, input=stdin, capture_output=True, text=True, check=False)
    output = result.stdout + result.stderr
    print(output)
    if "error:" in output or "Traceback" in output:
        raise SystemExit(f"{cmd[0]} reported an error")
    return output


def which(name: str, scripts: Path) -> Path:
    commands = [name]
    if WINDOWS:
        # pip drops a .py extension, so the launcher of iwyu_tool.py is
        # iwyu_tool.exe; other installers may keep it: iwyu_tool.py.exe.
        commands = list(dict.fromkeys([name.removesuffix(".py") + ".exe", name + ".exe"]))
    command = next((c for c in commands if (scripts / c).is_file()), commands[0])
    expected = scripts / command
    # By the full name: on Windows, shutil.which() does not add .exe to a name
    # that has an extension already, like iwyu_tool.py.
    found = shutil.which(command, path=str(scripts) + os.pathsep + os.environ["PATH"])
    if found is None or Path(found).resolve() != expected.resolve():
        raise SystemExit(f"{name} on PATH is {found}, expected {expected}")
    return expected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, help="the wheel version")
    parser.add_argument("--bin", help="the directory the commands were installed into")
    args = parser.parse_args()

    scripts = Path(args.bin or sysconfig.get_path("scripts"))
    iwyu = which("include-what-you-use", scripts)
    iwyu_tool = which("iwyu_tool.py", scripts)
    fix_includes = which("fix_includes.py", scripts)

    version = run(str(iwyu), "--version")
    iwyu_version = SOURCES["iwyu"]["version"]
    if args.version.split(".post")[0] != iwyu_version:
        raise SystemExit(f"wheel {args.version} is not IWYU {iwyu_version} (sources.json)")
    llvm_version = SOURCES["llvm"]["version"]
    if f"include-what-you-use {iwyu_version}" not in version:
        raise SystemExit(f"expected include-what-you-use {iwyu_version}")
    if f"clang version {llvm_version}" not in version:
        raise SystemExit(f"expected clang version {llvm_version}")

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        source = work / "main.c"
        source.write_text(SOURCE, encoding="utf-8")

        # The binary alone: it must find stddef.h in the wheel's lib/clang/.
        output = run(str(iwyu), *FLAGS, "main.c", cwd=work)
        if "main.c should remove these lines" not in output or ("<stdint.h>" not in output):
            raise SystemExit("include-what-you-use did not report the unused include")

        # A project: iwyu_tool.py reads compile_commands.json, fix_includes.py
        # applies the result.
        database = [
            {
                "directory": str(work),
                "file": "main.c",
                "arguments": ["clang", *FLAGS, "-c", "main.c"],
            }
        ]
        (work / "compile_commands.json").write_text(json.dumps(database))
        report = run(str(iwyu_tool), "-p", ".", cwd=work)
        run(str(fix_includes), "--nosafe_headers", cwd=work, stdin=report)
        fixed = source.read_text(encoding="utf-8")
        if "<stdint.h>" in fixed or "<stddef.h>" not in fixed:
            raise SystemExit(f"fix_includes.py did not fix main.c:\n{fixed}")

    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
