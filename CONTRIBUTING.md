# Contributing

Every PyPI package of this repository is one directory under [`packages/`](packages), named
after the package. Everything else is shared:

| What | Where |
| --- | --- |
| Building a wheel from prebuilt binaries | [`packages/hatch-prebuilt`](packages/hatch-prebuilt) |
| Building and testing the wheels of a package on every platform | [`binary-wheels.yml`](.github/workflows/binary-wheels.yml), called by [`ci.yml`](.github/workflows/ci.yml) for each changed package |
| Releases and update pull requests | [`automation.yml`](.github/workflows/automation.yml), with [`scripts/release.py`](scripts/release.py) and [`scripts/update.py`](scripts/update.py) |
| Uploading to PyPI | [`publish.yml`](.github/workflows/publish.yml), for every package |
| What CI builds for a change, a tag or a package | [`scripts/plan.py`](scripts/plan.py) |

A package's directory holds its `pyproject.toml`, `README.md` (its PyPI page), license, version
file, the pinned `sources.json` and `tests/smoke_test.py`. Whatever its CI needs beyond the
defaults goes in `[tool.wheels]` of its `pyproject.toml`; see
[`scripts/_packages.py`](scripts/_packages.py).

## Which tools belong here

A tool is welcome when:

- C and C++ developers use it while writing, checking or building code;
- its license allows redistributing the binaries;
- the binaries come from the upstream project's own releases, or from a cpp-linter build in CI,
  and `sources.json` pins their checksums;
- the wheels cover Linux, macOS and Windows on x86_64, and arm64 where upstream builds it;
- nobody else already maintains it on PyPI under that name.

[Suggest a tool](https://github.com/cpp-linter/wheels/issues/new?title=Package+request%3A+)
with a link to its upstream, or open a pull request that adds it.

## Adding a tool from the static binaries

For a tool that the [static binaries](https://github.com/cpp-linter/clang-tools-static-binaries)
build, such as `clang-query`:

```bash
python -m pip install ./packages/hatch-prebuilt
python scripts/new_package.py clang-query \
  --summary "the LLVM tool that runs AST matchers on C and C++ code"
```

It writes `packages/clang-query/` from [`templates/static-binaries-wheel/`](templates/static-binaries-wheel),
pins every LLVM release of the tool in `sources.json` and sets `llvm_version.txt` to the newest.
`--headers` adds clang's builtin headers, for a tool that parses code like clangd; `--project` and
`--package` set other PyPI and Python package names when the tool's are taken (clangd is
`--project clangd-bin --package clangd_bin`).

Then write the *Usage* section of its `README.md`, and a check in `tests/smoke_test.py` that runs
the tool on a small input. Build and test one wheel:

```bash
cd packages/clang-query
python -m build --wheel
python -m venv .venv && .venv/bin/pip install dist/*.whl
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python tests/smoke_test.py --version "$(cat llvm_version.txt)"
```

A tool from anywhere else needs a recipe in `hatch_build.py` and `[tool.wheels]` settings for
its upstream, its version file and its platforms.

A tool whose upstream ships source code only also builds its binaries in CI: in
`[tool.wheels.binaries]`, `command` builds them for `$PLATFORM` into `binaries/binary-<platform>/`
on each runner of `platforms`, and the binaries are cached by the hash of `cache-files`. See
[`packages/include-what-you-use`](packages/include-what-you-use).

Before a new package merges, a maintainer adds a
[pending trusted publisher](https://pypi.org/manage/account/publishing/) on PyPI (and on
[TestPyPI](https://test.pypi.org/manage/account/publishing/)): owner `cpp-linter`, repository
`wheels`, workflow `publish.yml`, environment `pypi` (`testpypi`). The merge releases it.

## Moving a wheel repository here

For the wheel repositories that still live on their own, one pull request each:

1. Import the history into `packages/<PyPI name>/`, without the old tags:

   ```bash
   git clone https://github.com/cpp-linter/<repo>.git /tmp/import && cd /tmp/import
   git tag | xargs -r git tag -d
   git filter-repo --to-subdirectory-filter packages/<PyPI name>
   cd -  # this repository, on a new branch
   git fetch /tmp/import main:import && git merge --allow-unrelated-histories import
   ```

2. In a second commit, remove the repository files (`.github/`, `.gitignore`, pre-commit,
   CONTRIBUTING), point the README and `project.urls` here, and set `[tool.wheels]`, with
   `moved-from = "cpp-linter/<repo>"`.
3. On PyPI and TestPyPI, replace the project's trusted publisher with this repository's (see
   above). Close the old repository's open update pull request.
4. Merge with **Create a merge commit**, so that the imported history stays.
5. Archive the old repository, with a README note that points here.

## What the bot does

The cpp-linter-publisher GitHub App releases every new upstream version without anyone:

1. Every day, `automation.yml` checks each upstream project (LLVM, ccache, ...) and opens one pull
   request, `feat: update LLVM to <version>`, that updates every package of it, and turns on
   auto-merge.
2. The pull request's CI builds and tests the new wheels. When the required check **All wheels
   pass** passes, it merges.
3. The push to `main` releases each package whose version file has a version that is neither
   released nor on PyPI: `clangd-bin-v23.1.7`, `llvm-cov-v23.1.7`, ...
4. Each release starts `publish.yml`, which builds and tests that package's wheels again, attaches
   them to the release with build provenance attestations and uploads them to PyPI.

## Releases by hand

- **A packaging fix**, same binaries: set the version file to the next packaging version
  (`23.1.6` → `23.1.6.1`, `.post1` for ccache) in the pull request with the fix. The merge
  releases it.
- **Wheels of older versions** in `sources.json`: run **Upload Python Package** on `main` with
  the package, the versions (`21.1.8 20.1.8`) and *pypi* checked. Versions on PyPI are skipped.
  Unchecked, it uploads to TestPyPI.
- **hatch-prebuilt**: publish a release tagged `hatch-prebuilt-v<version>`; the version comes
  from the tag.

| When | What to do |
| --- | --- |
| The update pull request is red | Fix the cause and push to its branch; it merges itself when the check passes. |
| It is green but did not merge | The ruleset has no required check, or auto-merge is off: see below. Merge it by hand. |
| A release stayed a draft | The App's variable or secret is missing: publish the draft by hand. |
| `publish.yml` failed | Fix the cause, then run **Upload Python Package** on `main` with the package and *pypi* checked. Keep the release and its tag. |

## One-time setup

- The **cpp-linter-publisher** App is installed on this repository, and the organization's
  variable `RELEASE_APP_CLIENT_ID` and secret `RELEASE_APP_PRIVATE_KEY` reach it.
- *Settings → General*: *Allow auto-merge* and *Automatically delete head branches* are on.
- *Settings → Rules → Rulesets*, `default-branch`: *Require status checks to pass* with
  **All wheels pass**.

## Code style

pre-commit runs on every pull request; `uv run --group test pytest` runs the tests of `scripts/`,
and `uv run --directory packages/hatch-prebuilt --group test pytest` those of hatch-prebuilt.
