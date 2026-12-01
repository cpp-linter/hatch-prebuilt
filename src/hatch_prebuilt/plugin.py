"""The ``prebuilt`` hatchling hooks: a wheel repository configures its recipe
in pyproject.toml and needs no hatch_build.py.

For tools from the cpp-linter/clang-tools-static-binaries releases::

    [build-system]
    requires = ["hatchling>=1.27", "hatch-prebuilt>=0.3,<1"]
    build-backend = "hatchling.build"

    [project]
    dynamic = ["version", "scripts"]
    license-files = ["upstream/LICENSE.TXT"]

    [tool.hatch.metadata.hooks.prebuilt]
    recipe = "static-binaries"
    tools = ["clang-include-cleaner"]
    resource-headers = true

    [tool.hatch.build.targets.wheel]
    bypass-selection = true

    [tool.hatch.build.targets.wheel.hooks.prebuilt]

The options of ``[tool.hatch.metadata.hooks.prebuilt]``:

``recipe``
    Where the files come from. ``static-binaries`` (the default) is the only
    one so far; a tool from anywhere else subclasses :class:`~hatch_prebuilt.Recipe`
    in hatch_build.py.
``tools``
    The executables to package, e.g. ``["clang-include-cleaner"]``.
``name``
    The name for messages; the first tool by default.
``resource-headers``
    Add clang's builtin headers, for clangd and clang-include-cleaner. The
    tools then go into a Python package, see :attr:`~hatch_prebuilt.Recipe.package`;
    list ``scripts`` in ``project.dynamic``.
``package``
    The name of that package; the first tool's name with ``_`` for ``-`` by
    default.
``min-major``
    The oldest LLVM major version that ``update`` adds to sources.json (12).

``python -m hatch_prebuilt`` runs the recipe's commands (``info``,
``platforms``, ``versions``, ``update``) from the repository.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface
from hatchling.metadata.plugin.interface import MetadataHookInterface
from hatchling.plugin import hookimpl

from . import Recipe

PLUGIN_NAME = "prebuilt"
# Options that hatchling itself reads from every hook table.
HATCH_OPTIONS = {"dependencies", "require-runtime-dependencies", "enable-by-default"}
OPTIONS = {"recipe", "tools", "name", "resource-headers", "package", "min-major"}


def load_recipe(root: Path, config: dict[str, Any]) -> Recipe:
    """The recipe that ``[tool.hatch.metadata.hooks.prebuilt]`` describes."""
    unknown = sorted(set(config) - OPTIONS - HATCH_OPTIONS)
    if unknown:
        raise ValueError(
            f"unknown option {', '.join(unknown)} in [tool.hatch.metadata.hooks.prebuilt];"
            f" choose from {', '.join(sorted(OPTIONS))}"
        )
    kind = config.get("recipe", "static-binaries")
    if kind != "static-binaries":
        raise ValueError(
            f"unknown recipe {kind!r}: the only built-in recipe is static-binaries; for"
            " other tools, subclass hatch_prebuilt.Recipe in hatch_build.py"
        )
    from .static_binaries import StaticBinariesRecipe

    tools = config.get("tools")
    if not tools or not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        raise ValueError(
            'set tools in [tool.hatch.metadata.hooks.prebuilt], e.g. tools = ["clangd"]'
        )
    attributes: dict[str, Any] = {
        "name": config.get("name", tools[0]),
        "tools": tuple(tools),
        "resource_headers": bool(config.get("resource-headers", False)),
    }
    if "package" in config:
        attributes["package"] = config["package"]
    if "min-major" in config:
        attributes["min_major"] = int(config["min-major"])
    recipe_class = type("ConfiguredStaticBinariesRecipe", (StaticBinariesRecipe,), attributes)
    return recipe_class(root)


class PrebuiltMetadataHook(MetadataHookInterface):
    """Set the version and stage the files of the configured recipe."""

    PLUGIN_NAME = PLUGIN_NAME

    def update(self, metadata: dict) -> None:
        load_recipe(Path(self.root), self.config).update_metadata(metadata)


class PrebuiltBuildHook(BuildHookInterface):
    """Put the files that the metadata hook staged into the wheel."""

    PLUGIN_NAME = PLUGIN_NAME

    def initialize(self, version: str, build_data: dict) -> None:
        # The metadata hook staged everything; its manifest says what to add.
        Recipe(Path(self.root)).initialize_build(self.target_name, build_data)


@hookimpl
def hatch_register_metadata_hook() -> type[MetadataHookInterface]:
    return PrebuiltMetadataHook


@hookimpl
def hatch_register_build_hook() -> type[BuildHookInterface]:
    return PrebuiltBuildHook
