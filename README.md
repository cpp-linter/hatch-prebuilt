# wheels

[![ci](https://img.shields.io/github/actions/workflow/status/cpp-linter/wheels/test.yml?branch=main&label=ci&labelColor=454a63)](https://github.com/cpp-linter/wheels/actions/workflows/test.yml)
[![hatch-prebuilt](https://img.shields.io/pypi/v/hatch-prebuilt?label=hatch-prebuilt&labelColor=454a63&color=007ec6)](https://pypi.org/project/hatch-prebuilt/)
[![part of cpp-linter](https://img.shields.io/badge/part%20of-cpp--linter-ffc20a?labelColor=454a63)](https://cpp-linter.github.io/)

Everything the [cpp-linter](https://github.com/cpp-linter) wheel repositories share: they put
LLVM tools and ccache on PyPI as Python wheels, and hold almost nothing themselves. A fix here
reaches every one of them on its next run, and a bot releases each new upstream version without
anyone.

| | |
| --- | --- |
| [`hatch-prebuilt/`](hatch-prebuilt) | The hatchling plugin that builds a wheel from prebuilt binaries ([PyPI](https://pypi.org/project/hatch-prebuilt/)) |
| [`binary-wheels.yml`](.github/workflows/binary-wheels.yml) | Builds the wheels and tests them on every platform, with pip, uv, `uv tool` and `pip --user` |
| [`wheel-automation.yml`](.github/workflows/wheel-automation.yml) | Checks and labels pull requests, drafts and publishes releases, opens a pull request for each new upstream release |
| [`monitor-upstream.yml`](.github/workflows/monitor-upstream.yml) | That last part: the update pull request, opened by the cpp-linter-publisher App, which merges itself |
| [`wheel-release.yml`](.github/workflows/wheel-release.yml) | Checks the release tag, attests the files and attaches them to the release |
| [`runbooks/`](runbooks) | What the bot does, what a person still does, and `new-wheel.py`, which writes a new wheel repository |

## The wheel repositories

| Repository | On PyPI | Tools |
| --- | --- | --- |
| [clang-include-cleaner-wheel](https://github.com/cpp-linter/clang-include-cleaner-wheel) | [clang-include-cleaner](https://pypi.org/project/clang-include-cleaner/) | clang-include-cleaner |
| [clang-apply-replacements-wheel](https://github.com/cpp-linter/clang-apply-replacements-wheel) | [clang-apply-replacements](https://pypi.org/project/clang-apply-replacements/) | clang-apply-replacements |
| [llvm-cov-wheel](https://github.com/cpp-linter/llvm-cov-wheel) | [llvm-cov](https://pypi.org/project/llvm-cov/) | llvm-cov, llvm-profdata |
| [ccache-wheel](https://github.com/cpp-linter/ccache-wheel) | [ccache-bin](https://pypi.org/project/ccache-bin/) | ccache |

[clangd-wheel](https://github.com/cpp-linter/clangd-wheel) and
[include-what-you-use-wheel](https://github.com/cpp-linter/include-what-you-use-wheel) join with
their first releases.

The LLVM tools come from the
[clang-tools-static-binaries](https://github.com/cpp-linter/clang-tools-static-binaries)
releases, unchanged, so such a repository needs only the tool's name in its `pyproject.toml`.
A tool whose upstream publishes its own binaries, like ccache, says where they come from in a
small `hatch_build.py`. A tool with no binaries anywhere, like include-what-you-use, builds them
in its own workflow and hands them to `binary-wheels.yml` as artifacts.

A wheel repository is a `pyproject.toml`, the pinned `sources.json`, its version file, a README, a
smoke test and three short workflows that call the ones here. To start one, see
[runbooks/new-wheel.md](runbooks/new-wheel.md).

## Contributing

See the [contributing guide](https://github.com/cpp-linter/.github/blob/main/CONTRIBUTING.md).
Every pull request runs hatch-prebuilt's tests, and writes a wheel repository with
`runbooks/new-wheel.py`, builds a wheel of it with hatch-prebuilt from the same commit and runs
its smoke test.

## License

[MIT](LICENSE)
