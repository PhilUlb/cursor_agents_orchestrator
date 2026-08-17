from __future__ import annotations

import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
IMPORTER_PATH = REPO_ROOT / "import_agent_bundle.py"


def load_importer() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "agent_bundle_compat_under_test", IMPORTER_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def bundle_archive(bundle_type: str) -> zipfile.ZipFile:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr(
            "_bundle_manifest.json",
            json.dumps(
                {
                    "format_version": 1,
                    "bundle_type": bundle_type,
                    "add_or_replace": [],
                    "delete": [],
                }
            ),
        )
    payload.seek(0)
    return zipfile.ZipFile(payload)


def fake_legacy_engine() -> ModuleType:
    engine = ModuleType("fake_legacy_bundle_engine")
    engine.BUNDLE_TYPE = "cursor-work-package-project-layer"

    def load_bundle_manifest(archive: zipfile.ZipFile) -> str:
        data = json.loads(archive.read("_bundle_manifest.json"))
        if data["bundle_type"] != engine.BUNDLE_TYPE:
            raise ValueError("wrong bundle type")
        return str(data["bundle_type"])

    engine.load_bundle_manifest = load_bundle_manifest
    return engine


@pytest.mark.parametrize(
    "bundle_type",
    ["cursor-work-package-project-layer", "work-package-project-layer"],
)
def test_compatibility_wrapper_accepts_legacy_and_neutral_types(
    bundle_type: str,
) -> None:
    importer = load_importer()
    engine = fake_legacy_engine()
    patched = importer.enable_bundle_type_compatibility(engine)

    with bundle_archive(bundle_type) as archive:
        loaded = patched.load_bundle_manifest(archive)

    assert loaded == bundle_type
    assert engine.BUNDLE_TYPE == "cursor-work-package-project-layer"


def test_compatibility_wrapper_does_not_hide_unknown_type_errors() -> None:
    importer = load_importer()
    engine = importer.enable_bundle_type_compatibility(fake_legacy_engine())

    with (
        bundle_archive("unknown-type") as archive,
        pytest.raises(ValueError, match="wrong bundle type"),
    ):
        engine.load_bundle_manifest(archive)
