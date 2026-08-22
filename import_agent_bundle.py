#!/usr/bin/env python3
"""Import legacy Cursor or provider-neutral work-package planning bundles.

This entry point wraps the established transactional
``import_chatgpt_bundle.py`` workflow without duplicating it. The only behavioral
extension is bundle-type compatibility:

- ``cursor-work-package-project-layer`` remains accepted for existing projects;
- ``work-package-project-layer`` is the neutral type written by new planning prompts.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast

LEGACY_IMPORTER = Path(__file__).resolve().with_name("import_chatgpt_bundle.py")
LEGACY_BUNDLE_TYPE = "cursor-work-package-project-layer"
NEUTRAL_BUNDLE_TYPE = "work-package-project-layer"
ACCEPTED_BUNDLE_TYPES = frozenset({LEGACY_BUNDLE_TYPE, NEUTRAL_BUNDLE_TYPE})
MANIFEST_NAME = "_bundle_manifest.json"


class BundleArchive(Protocol):
    """Minimal archive surface used by the existing bundle engine."""

    def infolist(self) -> list[Any]:
        """Return archive entries."""

    def read(self, member: str | Any) -> bytes:
        """Read one entry as bytes."""


def load_module(path: Path, name: str) -> ModuleType:
    """Load one repository-owned Python module from an exact path."""
    if not path.is_file():
        raise RuntimeError(f"Missing required importer module: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load importer module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def read_declared_bundle_type(archive: BundleArchive) -> str | None:
    """Read only the manifest bundle type, leaving full validation to the engine."""
    entries = [
        info
        for info in archive.infolist()
        if getattr(info, "filename", None) == MANIFEST_NAME
    ]
    if len(entries) != 1:
        return None
    try:
        raw: object = json.loads(archive.read(entries[0]).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError):
        return None
    if not isinstance(raw, dict):
        return None
    value = cast(dict[str, Any], raw).get("bundle_type")
    return value if isinstance(value, str) else None


def enable_bundle_type_compatibility(engine: ModuleType) -> ModuleType:
    """Patch one loaded legacy engine instance to accept both stable bundle types."""
    original = getattr(engine, "load_bundle_manifest", None)
    if not callable(original):
        raise TypeError("Bundle engine lacks callable load_bundle_manifest().")

    def compatible_load_bundle_manifest(archive: BundleArchive) -> Any:
        declared_type = read_declared_bundle_type(archive)
        previous_type = getattr(engine, "BUNDLE_TYPE", LEGACY_BUNDLE_TYPE)
        if declared_type in ACCEPTED_BUNDLE_TYPES:
            setattr(engine, "BUNDLE_TYPE", declared_type)  # noqa: B010
        try:
            return original(archive)
        finally:
            setattr(engine, "BUNDLE_TYPE", previous_type)  # noqa: B010

    setattr(engine, "load_bundle_manifest", compatible_load_bundle_manifest)  # noqa: B010
    return engine


def patch_legacy_workflow(workflow: ModuleType) -> ModuleType:
    """Wrap the legacy workflow's engine loader with compatibility behavior."""
    original_loader = getattr(workflow, "load_bundle_engine", None)
    if not callable(original_loader):
        raise TypeError("Legacy importer lacks callable load_bundle_engine().")

    def load_compatible_engine(repo_root: Path) -> ModuleType:
        engine = original_loader(repo_root)
        if not isinstance(engine, ModuleType):
            raise TypeError("Legacy bundle engine loader returned an invalid module.")
        return enable_bundle_type_compatibility(engine)

    setattr(workflow, "load_bundle_engine", load_compatible_engine)  # noqa: B010
    return workflow


def main(argv: Sequence[str] | None = None) -> int:
    """Run the established transactional importer with dual bundle-type support."""
    try:
        workflow = patch_legacy_workflow(
            load_module(LEGACY_IMPORTER, "agent_bundle_import_workflow_runtime")
        )
        workflow_main = getattr(workflow, "main", None)
        if not callable(workflow_main):
            raise TypeError("Legacy importer lacks callable main().")
        typed_main = cast(Callable[[Sequence[str] | None], int], workflow_main)
        return typed_main(argv)
    except (RuntimeError, TypeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
