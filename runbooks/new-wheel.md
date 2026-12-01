# A new wheel repository

For a tool that the [static binaries](https://github.com/cpp-linter/clang-tools-static-binaries)
build, such as `clang-query`. A tool from anywhere else needs a recipe in `hatch_build.py`
instead; start from [ccache-wheel](https://github.com/cpp-linter/ccache-wheel).

## 1. The repository

Create `cpp-linter/<tool>-wheel`: public, empty, no README. Repositories are named after the
tool with `-wheel`; the PyPI project keeps the tool's name.

## 2. The files

```bash
cd wheels                       # this repository
python -m pip install 'hatch-prebuilt>=0.3'
python runbooks/new-wheel.py clang-query \
  --summary "the LLVM tool that runs AST matchers on C and C++ code" \
  --out ../clang-query-wheel
```

It writes the files from [`templates/static-binaries-wheel/`](templates/static-binaries-wheel),
pins every LLVM release of the tool in `sources.json` and sets `llvm_version.txt` to the newest.
Options:

- `--headers` adds clang's builtin headers, for a tool that parses code and needs them, like
  clangd and clang-include-cleaner.
- `--project` sets another name on PyPI, when the tool's name is taken, and `--package` another
  Python package for the tool, when its default (the tool's name with `_`) is taken too: clangd
  is `--project clangd-bin --package clangd_bin`.

Then, in the new repository (`cd ../clang-query-wheel`):

1. In `README.md`, write the *Usage* section: one real example with its output.
2. In `tests/smoke_test.py`, add a check that runs the tool on a small input. `--version` alone
   does not show that the tool works.
3. Build one wheel and run the test:

   ```bash
   python -m build --wheel
   python -m venv .venv && .venv/bin/pip install dist/*.whl
   PATH="$PWD/.venv/bin:$PATH" .venv/bin/python tests/smoke_test.py --version "$(cat llvm_version.txt)"
   ```

Do not push yet: with the App, the first push releases, so PyPI must be ready for it.

## 3. PyPI

Add a [pending trusted publisher](https://pypi.org/manage/account/publishing/) on PyPI, and one on
[TestPyPI](https://test.pypi.org/manage/account/publishing/):

| Field | PyPI | TestPyPI |
| --- | --- | --- |
| Project name | the tool's name, or `--project` | the same |
| Owner | `cpp-linter` | `cpp-linter` |
| Repository | `<tool>-wheel` | `<tool>-wheel` |
| Workflow | `publish.yml` | `publish.yml` |
| Environment | `pypi` | `testpypi` |

## 4. The App and the branch rule

Steps 3 and 4 of the [one-time setup](one-time-setup.md#for-each-wheel-repository), and step 1
if the App is not installed on all repositories.

## 5. The first release

Push to `main`. The push drafts `v<version>`, and the App publishes it, which uploads the wheels
to PyPI. Without the App, publish the draft by hand.

Then upload the wheels of the older LLVM versions in `sources.json`, see
[release.md](release.md#wheels-of-older-versions). Finally, add the repository to the list in the
[README](../README.md#the-wheel-repositories).
