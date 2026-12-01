"""``python -m hatch_prebuilt <command>``: the recipe's commands, run from a
wheel repository.

The recipe is the one that pyproject.toml configures in
``[tool.hatch.metadata.hooks.prebuilt]``, or else ``RECIPE`` in the
repository's hatch_build.py. ``info`` prints what CI needs as JSON,
``platforms`` the platforms to build, ``release-notes [VERSION]`` the top of
a GitHub release; a static binaries recipe adds ``versions`` and ``update``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from . import Recipe

if sys.version_info >= (3, 11):
    import tomllib
else:  # hatchling depends on tomli there
    import tomli as tomllib


def find_recipe(root: Path) -> Recipe:
    recipe = _find_recipe(root)
    pyproject = root / "pyproject.toml"
    if pyproject.is_file() and not recipe.project:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        recipe.project = data.get("project", {}).get("name", "")
    return recipe


def _find_recipe(root: Path) -> Recipe:
    pyproject = root / "pyproject.toml"
    config = None
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        hooks = data.get("tool", {}).get("hatch", {}).get("metadata", {}).get("hooks", {})
        config = hooks.get("prebuilt")
    if config is not None:
        from .plugin import load_recipe

        return load_recipe(root, config)
    hatch_build = root / "hatch_build.py"
    if hatch_build.is_file():
        spec = importlib.util.spec_from_file_location("hatch_build", hatch_build)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        recipe = getattr(module, "RECIPE", None)
        if isinstance(recipe, Recipe):
            return recipe
        raise SystemExit(f"{hatch_build} has no RECIPE")
    raise SystemExit(
        f"no recipe in {root}: configure [tool.hatch.metadata.hooks.prebuilt] in"
        " pyproject.toml or add a hatch_build.py"
    )


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    recipe = find_recipe((root or Path.cwd()).resolve())
    return recipe.main(sys.argv[1:] if argv is None else argv, prog="python -m hatch_prebuilt")


if __name__ == "__main__":
    raise SystemExit(main())
