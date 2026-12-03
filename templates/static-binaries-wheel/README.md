# {{project}}

[![PyPI](https://img.shields.io/pypi/v/{{project}}?labelColor=454a63&color=007ec6)](https://pypi.org/project/{{project}}/)
[![ci](https://img.shields.io/github/actions/workflow/status/cpp-linter/wheels/ci.yml?branch=main&label=ci&labelColor=454a63)](https://github.com/cpp-linter/wheels/actions/workflows/ci.yml)
[![part of cpp-linter](https://img.shields.io/badge/part%20of-cpp--linter-ffc20a?labelColor=454a63)](https://cpp-linter.github.io/)

`{{tool}}`, {{summary}}, as Python wheels on PyPI. One `pip install` gives you the command on
Linux, macOS and Windows, x86_64 and arm64, with no LLVM installation needed.

[Website](https://cpp-linter.github.io/) ·
[PyPI](https://pypi.org/project/{{project}}/) ·
[Get started](https://cpp-linter.github.io/getting-started/#just-the-clang-tools) ·
[Discussions](https://github.com/orgs/cpp-linter/discussions)

## Quick start

```bash
pip install {{project}}        # or: uv tool install {{project}}
{{tool}} --version
```

> [!TIP]
> In CI, `pipx run --spec {{project}} {{tool}}` needs no install step.
> [GitHub-hosted runners](https://github.com/actions/runner-images) ship with `pipx`.

## Usage

Run `{{tool}} --help` for all options.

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
`23.1.6.1`.

## Where the binaries come from

The wheels contain the `{{tool}}` binary from the
[clang-tools-static-binaries](https://github.com/cpp-linter/clang-tools-static-binaries) releases,
unchanged. Those are built from the official LLVM source releases, with build provenance
attestations. `sources.json` pins the SHA-512 of every file, and the build refuses any download
that does not match.

This is not an official LLVM project, so report problems with the tool itself
[upstream](https://github.com/llvm/llvm-project/issues).

## Contributing

This package lives in [cpp-linter/wheels](https://github.com/cpp-linter/wheels), with the other
C and C++ tools that cpp-linter packages as wheels.
[Open an issue](https://github.com/cpp-linter/wheels/issues) for packaging bugs and feature
requests, and see the [contributing guide](https://github.com/cpp-linter/wheels/blob/main/CONTRIBUTING.md)
for how the wheels are built and released: a bot releases every new LLVM version on its own.

## License

The files in this directory are released under the
[Apache License 2.0](https://github.com/cpp-linter/wheels/blob/main/packages/{{project}}/LICENSE.md).
LLVM, and so the wheels, are under the
[Apache License 2.0 with LLVM Exceptions](https://llvm.org/LICENSE.txt); the wheels carry its
license file.
