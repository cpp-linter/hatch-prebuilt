# wheels

[![ci](https://img.shields.io/github/actions/workflow/status/cpp-linter/wheels/ci.yml?branch=main&label=ci&labelColor=454a63)](https://github.com/cpp-linter/wheels/actions/workflows/ci.yml)
[![part of cpp-linter](https://img.shields.io/badge/part%20of-cpp--linter-ffc20a?labelColor=454a63)](https://cpp-linter.github.io/)

C and C++ developer tools as Python wheels on PyPI. One `pip install` or `uv tool install` gives you
the tool on Linux, macOS and Windows, x86_64 and arm64, with nothing else to install.

```bash
uv tool install clangd-bin
clangd --version
```

## Packages

**LLVM tools**, repackaged unchanged from the
[static binaries](https://github.com/cpp-linter/clang-tools-static-binaries):

| Package | Tools | |
| --- | --- | --- |
| [clang-apply-replacements](packages/clang-apply-replacements) | clang-apply-replacements | [![PyPI](https://img.shields.io/pypi/v/clang-apply-replacements?label=&labelColor=454a63&color=007ec6)](https://pypi.org/project/clang-apply-replacements/) |
| [clang-include-cleaner](packages/clang-include-cleaner) | clang-include-cleaner | [![PyPI](https://img.shields.io/pypi/v/clang-include-cleaner?label=&labelColor=454a63&color=007ec6)](https://pypi.org/project/clang-include-cleaner/) |
| [clangd-bin](packages/clangd-bin) | clangd | [![PyPI](https://img.shields.io/pypi/v/clangd-bin?label=&labelColor=454a63&color=007ec6)](https://pypi.org/project/clangd-bin/) |
| [llvm-cov](packages/llvm-cov) | llvm-cov, llvm-profdata | [![PyPI](https://img.shields.io/pypi/v/llvm-cov?label=&labelColor=454a63&color=007ec6)](https://pypi.org/project/llvm-cov/) |

**Other tools**, repackaged unchanged from their upstream releases:

| Package | Tools | |
| --- | --- | --- |
| [ccache-bin](packages/ccache-bin) | ccache | [![PyPI](https://img.shields.io/pypi/v/ccache-bin?label=&labelColor=454a63&color=007ec6)](https://pypi.org/project/ccache-bin/) |

**Build tooling**:

| Package | What it is | |
| --- | --- | --- |
| [hatch-prebuilt](packages/hatch-prebuilt) | The hatchling plugin that builds every wheel here from prebuilt binaries | [![PyPI](https://img.shields.io/pypi/v/hatch-prebuilt?label=&labelColor=454a63&color=007ec6)](https://pypi.org/project/hatch-prebuilt/) |

Moving here next: [include-what-you-use](https://github.com/cpp-linter/include-what-you-use-wheel).

Each package's releases are tagged `<package>-v<version>`: see
[the releases of clangd-bin](https://github.com/cpp-linter/wheels/releases?q=clangd-bin), for
example. Every wheel carries a build provenance attestation.

## Missing a tool?

[Suggest one](https://github.com/cpp-linter/wheels/issues/new?title=Package+request%3A+),
or add it yourself: see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

The build tooling is [MIT](LICENSE); each package says its own license in its directory, and the
wheels carry the tool's.
