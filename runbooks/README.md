# Wheel runbooks

How the cpp-linter wheel repositories work, and the few things a person still does by hand.

The wheel repositories ([clang-include-cleaner-wheel](https://github.com/cpp-linter/clang-include-cleaner-wheel),
[clang-apply-replacements-wheel](https://github.com/cpp-linter/clang-apply-replacements-wheel),
[ccache-wheel](https://github.com/cpp-linter/ccache-wheel) and the rest) hold almost no logic: a
`pyproject.toml` that names the tool, the pinned `sources.json`, the version file, a smoke test and
three short workflows. Everything else lives in one place, so a fix here reaches every repository on
its next run:

| What | Where |
| --- | --- |
| Building a wheel from the prebuilt binaries | [hatch-prebuilt](../hatch-prebuilt) |
| Building and testing every wheel on every platform | [`binary-wheels.yml`](../.github/workflows/binary-wheels.yml) |
| Checks, labels, release drafts, releases, update pull requests | [`wheel-automation.yml`](../.github/workflows/wheel-automation.yml) |
| Attesting and attaching the release files | [`wheel-release.yml`](../.github/workflows/wheel-release.yml) |
| Uploading to PyPI | each repository's `publish.yml` (PyPI trusted publishing does not work from a shared workflow) |

## What the bot does

The cpp-linter-publisher GitHub App releases every
new upstream version without anyone:

1. Every day, `automation.yml` looks for a release of the tool in the static binaries newer than
   `llvm_version.txt`.
2. If there is one, the App opens `feat: update LLVM to <version>`, which pins it in `sources.json`
   and sets `llvm_version.txt`, and turns on auto-merge.
3. The pull request's CI builds and tests the wheels on every platform. When the required check
   **All wheels pass** passes, it merges.
4. The push to `main` drafts the `v<version>` release, and since that version has no release yet,
   the App publishes it.
5. The release starts `publish.yml`, which tests the wheels again, attaches them to the release
   with build provenance attestations and uploads them to PyPI.

If a step fails, it stops there and GitHub notifies the maintainers: a pull request whose required
check fails is never merged, and a version that is not merged is never released. Only **All wheels
pass** is required; pre-commit and the labels do not block the update, because it changes only
`sources.json` and the version file.

## What a person does

- [One-time setup](one-time-setup.md): the App, its variable and secret, and the branch rule. Once
  for the organization, then once for each new repository.
- [A new wheel repository](new-wheel.md): about ten minutes with `new-wheel.py`.
- [Releases by hand](release.md): a packaging fix (`23.1.6.1`), wheels of older versions, and what
  to do when a release fails.
