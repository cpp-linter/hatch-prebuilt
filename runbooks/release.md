# Releases by hand

A new LLVM release needs no one, see the [README](README.md#what-the-bot-does). This page is for
everything else.

## A packaging fix

A change to how a wheel is built, with the same binaries, is released as the next packaging
version: `23.1.6` → `23.1.6.1` → `23.1.6.2` (`.post1` for ccache-wheel).

1. Open a pull request with the fix that also sets the version file to the new version.
2. Merge it. The App publishes `v23.1.6.1`, and the wheels go to PyPI.

To try the wheels first, run **Upload Python Package** on `main` with *pypi* unchecked: it
uploads them to TestPyPI.

## A new LLVM major version

Nothing to do: when the static binaries add LLVM 24, the daily update picks it up like any other
version. Only check that the new version's wheels look right on PyPI, and add the major version to
the version ranges in the [docs](https://cpp-linter.github.io/getting-started/) and the
clang-tools-pip README.

## Wheels of older versions

`sources.json` pins one release of every LLVM major version, but only versions that reach
`llvm_version.txt` get a GitHub release. To upload the others, run **Upload Python Package** on
`main` with the versions, for example `21.1.8 20.1.8 19.1.7`, and *pypi* checked. Versions already
on PyPI are skipped.

## When a release fails

| Where | What to do |
| --- | --- |
| The update pull request is red | Fix the cause in the repository (or in hatch-prebuilt or `binary-wheels.yml`) and push to the pull request's branch; it merges itself when the check passes. |
| The pull request is green but did not merge | The ruleset has no required check, or auto-merge is off: see the [one-time setup](one-time-setup.md). Merge it by hand. |
| The release stayed a draft | The App is missing in this repository: publish the draft by hand. |
| `publish.yml` failed | Fix the cause, then run **Upload Python Package** on `main` with the version and *pypi* checked. Do not delete and recreate the release: its tag stays. |
