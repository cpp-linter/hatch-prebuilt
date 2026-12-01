# clang-include-cleaner

[![PyPI](https://img.shields.io/pypi/v/clang-include-cleaner?labelColor=454a63&color=007ec6)](https://pypi.org/project/clang-include-cleaner/)
[![ci](https://img.shields.io/github/actions/workflow/status/cpp-linter/clang-include-cleaner-wheel/test.yml?branch=main&label=ci&labelColor=454a63)](https://github.com/cpp-linter/clang-include-cleaner-wheel/actions/workflows/test.yml)
[![part of cpp-linter](https://img.shields.io/badge/part%20of-cpp--linter-ffc20a?labelColor=454a63)](https://cpp-linter.github.io/)

`clang-include-cleaner`, the LLVM tool that finds unused and missing `#include` directives in C
and C++ files, as Python wheels on PyPI. One `pip install` gives you the command on Linux, macOS
and Windows, x86_64 and arm64, with no LLVM installation needed.

[Website](https://cpp-linter.github.io/) ·
[PyPI](https://pypi.org/project/clang-include-cleaner/) ·
[Get started](https://cpp-linter.github.io/getting-started/#just-the-clang-tools) ·
[Discussions](https://github.com/orgs/cpp-linter/discussions)

## Quick start

```bash
pip install clang-include-cleaner        # or: uv tool install clang-include-cleaner
clang-include-cleaner --version
```

> [!TIP]
> In CI, `pipx run clang-include-cleaner` needs no install step.
> [GitHub-hosted runners](https://github.com/actions/runner-images) ship with `pipx`.

## Usage

`clang-include-cleaner` reads the compile commands from a `compile_commands.json`. Point `-p` at
the directory that holds it, for example `build/` after
`cmake -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON`:

```bash
clang-include-cleaner -p build --print=changes src/main.cpp
```

```text
- <vector> @Line:2
```

- `-` lines are includes the file does not use. `+` lines are headers the file uses but only
  includes indirectly.
- `--edit` applies the changes to the file. Without `--print`, `--edit` or `--html`, the tool
  prints nothing. `--print` and `--html` take a single source file.
- On macOS, set `SDKROOT=$(xcrun --show-sdk-path)` if the compile commands have no `-isysroot`
  and standard headers such as `<string>` are not found.

Run `clang-include-cleaner --help` for all options. The clang-tidy check
[misc-include-cleaner](https://clang.llvm.org/extra/clang-tidy/checks/misc/include-cleaner.html)
runs the same analysis.

The wheel keeps the `clang-include-cleaner` executable and clang's builtin headers (`stddef.h` and
the like) together in its package, where the tool finds the headers, and a small `clang-include-cleaner`
command starts it. This works however you install it, including `uv tool install` and
`pip install --user` on Windows.

## Supported platforms

| Platform | Architecture | Wheel tag |
|----------|-------------|-----------|
| **Linux** (glibc 2.17+ and musl) | x86_64 | `manylinux_2_17_x86_64.manylinux2014_x86_64.musllinux_1_1_x86_64` |
| **Linux** (glibc 2.17+ and musl) | aarch64 | `manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64` |
| **macOS** 15+ | Intel (x86_64) | `macosx_15_0_x86_64` |
| **macOS** 11+ | Apple Silicon (arm64) | `macosx_11_0_arm64` |
| **Windows** | x86_64 | `win_amd64` |
| **Windows** | ARM64 | `win_arm64` |

The Linux binaries are fully static, so one wheel works on both glibc and musl distributions.
The macOS tags carry the minimum macOS version that the binaries declare.

The wheel version is the LLVM version, for example `23.1.6`. A packaging-only fix is released as
`23.1.6.1`. The static binaries have clang-include-cleaner for LLVM 18 to 23.

## Where the binaries come from

The wheels contain the `clang-include-cleaner` binary and clang's builtin headers from the
[clang-tools-static-binaries](https://github.com/cpp-linter/clang-tools-static-binaries) releases,
unchanged. Those are built from the official LLVM source releases, with build provenance
attestations. `sources.json` pins the SHA-512 of every file, and the build refuses any download
that does not match.

This is not an official LLVM project, so report problems with the tool itself
[upstream](https://github.com/llvm/llvm-project/issues).

## Contributing

[Open an issue](https://github.com/cpp-linter/clang-include-cleaner-wheel/issues) for packaging bugs
and feature requests. The [contributing guide](https://github.com/cpp-linter/.github/blob/main/CONTRIBUTING.md)
covers setup and code style, and the [wheel runbooks](https://github.com/cpp-linter/wheels/tree/main/runbooks)
how the wheels are built and released: a bot releases every new LLVM version on its own.

## License

The build scripts and workflows in this repository are released under the
[Apache License 2.0](https://github.com/cpp-linter/clang-include-cleaner-wheel/blob/main/LICENSE.md).
LLVM, and so the wheels, are under the
[Apache License 2.0 with LLVM Exceptions](https://llvm.org/LICENSE.txt); the wheels carry its
license file.
