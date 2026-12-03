"""Check an installed clangd-bin wheel the way an editor or a coding agent uses it.

Run it with the Python of the environment the wheel was installed into:

    python tests/smoke_test.py --version 23.1.6

or, for an installation outside an environment such as `uv tool install` or
`pip install --user`, with the directory the command was installed into:

    python tests/smoke_test.py --version 23.1.6 --bin ~/.local/bin

It checks that the command is installed, that `clangd` on PATH, if there is
one, is that command, and that it reports the expected LLVM version. Then it
checks that `clangd --check` parses a file that includes clang's builtin
headers (so the headers were installed where clangd looks for them), and that
clangd answers a language server `initialize` request over stdin and stdout.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

WINDOWS = sys.platform == "win32"
TOOL = "clangd"

# Uses only clang's builtin headers: with -nostdlibinc clangd searches its
# resource directory and nothing else, so this fails with "'stddef.h' file
# not found" when the headers are not installed next to the binary.
SOURCE = """\
#include <limits.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

int sum(int count, ...) {
  va_list args;
  va_start(args, count);
  int total = 0;
  for (int i = 0; i < count; ++i)
    total += va_arg(args, int);
  va_end(args);
  return total;
}

const size_t int_size = sizeof(int32_t);
const bool positive = INT_MAX > 0;
"""
FLAGS = ["-std=c++11", "-ffreestanding", "-nostdlibinc"]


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
    if not expected.is_file():
        raise SystemExit(f"{expected} is not installed")
    # When the tool is on PATH, it must be this one, not another installation.
    found = shutil.which(TOOL)
    if found is not None and Path(found).resolve() != expected.resolve():
        raise SystemExit(f"{TOOL} on PATH is {found}, expected {expected}")
    out = run(str(expected), "--version")
    if not re.search(rf"version (?<![\d.]){re.escape(llvm)}(?![\d.])", out):
        raise SystemExit(f"{TOOL} --version does not report LLVM {llvm}:\n{out}")
    print(f"ok: {expected} is LLVM {llvm}")
    return str(expected)


def check_parse(clangd: str, work: Path) -> None:
    (work / "test.cpp").write_text(SOURCE)
    (work / "compile_flags.txt").write_text("\n".join(FLAGS) + "\n")
    # Exits with an error when the file has one, such as a missing header.
    run(clangd, "--check=test.cpp", cwd=work)
    print("ok: clangd parses a file with clang's builtin headers")


def lsp_message(payload: dict) -> bytes:
    body = json.dumps(payload).encode()
    return b"Content-Length: %d\r\n\r\n%s" % (len(body), body)


def check_lsp(clangd: str, work: Path) -> None:
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"processId": None, "rootUri": work.as_uri(), "capabilities": {}},
        },
        {"jsonrpc": "2.0", "id": 2, "method": "shutdown"},
        {"jsonrpc": "2.0", "method": "exit"},
    ]
    stdin = b"".join(lsp_message(r) for r in requests)
    print(f"+ {clangd} (initialize, shutdown, exit)", flush=True)
    result = subprocess.run(
        [clangd], input=stdin, cwd=work, capture_output=True, timeout=60, check=False
    )
    out = result.stdout.decode(errors="replace")
    if result.returncode != 0 or '"capabilities"' not in out:
        print(out, result.stderr.decode(errors="replace"), sep="\n")
        raise SystemExit("clangd did not answer the initialize request")
    print("ok: clangd answers as a language server")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True, help="wheel or LLVM version")
    parser.add_argument("--bin", help="the directory the command was installed into")
    args = parser.parse_args()

    llvm = ".".join(args.version.split(".")[:3])
    clangd = check_installed(llvm, args.bin)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        check_parse(clangd, work)
        check_lsp(clangd, work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
