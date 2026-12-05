# include-what-you-use

[![PyPI](https://img.shields.io/pypi/v/include-what-you-use?labelColor=454a63&color=007ec6)](https://pypi.org/project/include-what-you-use/)
[![ci](https://img.shields.io/github/actions/workflow/status/cpp-linter/wheels/ci.yml?branch=main&label=ci&labelColor=454a63)](https://github.com/cpp-linter/wheels/actions/workflows/ci.yml)
[![part of cpp-linter](https://img.shields.io/badge/part%20of-cpp--linter-ffc20a?labelColor=454a63)](https://cpp-linter.github.io/)

[include-what-you-use](https://include-what-you-use.org) (IWYU), the tool that tells you which
`#include` lines a C or C++ file needs and which it does not, as Python wheels on PyPI. Upstream
publishes source code only; these wheels contain a ready-to-run binary with everything it needs.

[Website](https://cpp-linter.github.io/) ·
[PyPI](https://pypi.org/project/include-what-you-use/) ·
[IWYU documentation](https://github.com/include-what-you-use/include-what-you-use/tree/master/docs) ·
[Discussions](https://github.com/orgs/cpp-linter/discussions)

## Quick start

```bash
pip install include-what-you-use     # or: uv tool install include-what-you-use
include-what-you-use --version
```

Run it on one file, with the flags you compile it with:

```bash
include-what-you-use -std=c++17 -Iinclude src/main.cpp
```

Or on a whole project, from its `compile_commands.json`, and apply the suggestions:

```bash
iwyu_tool.py -p build > iwyu.out
fix_includes.py < iwyu.out
```

With CMake, run it during the build:

```bash
cmake -B build -DCMAKE_CXX_INCLUDE_WHAT_YOU_USE=include-what-you-use
```

## What the wheel installs

| Command | What it runs |
|---|---|
| `include-what-you-use` | the IWYU binary (`include_what_you_use/data/bin/`) |
| `iwyu_tool.py`, `fix_includes.py` | the upstream helper scripts, with the environment's Python; `iwyu_tool.py` uses the binary of this wheel unless `IWYU_BINARY` is set |

On Windows, pip installs these two as `iwyu_tool` and `fix_includes`: it drops the `.py`.

Everything else stays together in the `include_what_you_use` package, under `data/`: clang's
builtin headers (`lib/clang/<LLVM major>/include/`, where the binary looks for them), the
upstream mapping files for `--mapping_file` (`share/include-what-you-use/*.imp`) and the man
page. So the commands work the same with `pip install`, `uv tool install` and `pip install
--user`, which put the commands in different places.

IWYU parses code the way clang does, so it needs clang's builtin headers next to it. Without them
it stops at the first standard header with `'stddef.h' file not found`. The wheel installs them
where the binary looks for them, so it works anywhere the wheel is installed.

## Supported platforms

| Platform | Architecture | Wheel tag |
|----------|--------------|-----------|
| **Linux** (glibc 2.17+ and musl) | x86_64 | `manylinux_2_17_x86_64.manylinux2014_x86_64.musllinux_1_1_x86_64` |
| **Linux** (glibc 2.17+ and musl) | aarch64 | `manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64` |
| **macOS** 11.0+ | Intel (x86_64) | `macosx_11_0_x86_64` |
| **macOS** 11.0+ | Apple Silicon (arm64) | `macosx_11_0_arm64` |
| **Windows** | x86_64 | `win_amd64` |
| **Windows** | ARM64 | `win_arm64` |

The Linux binaries are statically linked, so one wheel works on glibc and musl distributions. The
macOS binaries only use system libraries, and the Windows binaries link the C runtime statically.

## Versions

Every IWYU release is built against one LLVM version, so each wheel version holds one pair:

| Wheel | include-what-you-use | LLVM / clang |
|-------|----------------------|--------------|
| `0.27` | 0.27 | 23.1.6 |

The wheel version is the IWYU version. A packaging-only fix is released as `0.27.post1`.

The binaries on their own are attached to every
[release](https://github.com/cpp-linter/wheels/releases?q=include-what-you-use), with their
`SHA256SUMS`. They need clang's builtin headers in `../lib/clang/<LLVM major>/include` next to
them, for example from the `clang-resource-headers-<major>.tar.gz` of the matching
[static binaries release](https://github.com/cpp-linter/clang-tools-static-binaries/releases).

## How the binaries are built

[`iwyu_build.py`](iwyu_build.py) builds IWYU inside the LLVM source tree, with the flags that
[clang-tools-static-binaries](https://github.com/cpp-linter/clang-tools-static-binaries) uses
for clang-tidy. The sources are pinned in [`sources.json`](sources.json): the LLVM release
tarball by its sha256, IWYU by the commit of its release tag, and clang's builtin headers by their
sha512. CI builds every platform from source, checks that the binary needs no libraries a clean
machine may lack, and installs and tests every wheel before it is published, with the shared
workflows in [cpp-linter/wheels](https://github.com/cpp-linter/wheels). Every release carries
build provenance attestations for its wheels and binaries. A bot opens a pull request for every
new IWYU release, which merges and releases itself once the tests pass.

## Acknowledgements

[include-what-you-use](https://github.com/include-what-you-use/include-what-you-use) is written
by the include-what-you-use authors. This is not an official IWYU project, so report problems
with IWYU itself [upstream](https://github.com/include-what-you-use/include-what-you-use/issues).

## Contributing

This package lives in [cpp-linter/wheels](https://github.com/cpp-linter/wheels), with the other
C and C++ tools that cpp-linter packages as wheels.
[Open an issue](https://github.com/cpp-linter/wheels/issues) for packaging bugs and feature
requests, and see the [contributing guide](https://github.com/cpp-linter/wheels/blob/main/CONTRIBUTING.md)
for how the wheels are built and released. To build a wheel locally:

```bash
python iwyu_build.py                 # about an hour; needs CMake and a C++ compiler
python -m pip install --group build
python -m build --wheel
```

## License

The files in this directory are released under the
[MIT License](https://github.com/cpp-linter/wheels/blob/main/packages/include-what-you-use/LICENSE).
include-what-you-use is under the
[University of Illinois/NCSA Open Source License](https://github.com/include-what-you-use/include-what-you-use/blob/master/LICENSE.TXT),
and the binary also contains LLVM and clang, under the
[Apache License 2.0 with LLVM exceptions](https://llvm.org/LICENSE.txt). The wheels carry both
license files.
