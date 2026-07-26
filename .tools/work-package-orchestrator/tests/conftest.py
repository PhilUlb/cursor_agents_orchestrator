from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest


TOOL_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_ROOT.parents[1]


def load_module(name: str, path: Path) -> ModuleType:
    """Load a standalone script as an importable test module."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def installer_module() -> ModuleType:
    return load_module("apply_to_repo_for_tests", TOOL_ROOT / "apply_to_repo.py")


@pytest.fixture(scope="session")
def orchestrator_module() -> ModuleType:
    return load_module(
        "run_work_packages_for_tests",
        TOOL_ROOT / "run_work_packages.py",
    )


@pytest.fixture(scope="session")
def bundle_installer_module() -> ModuleType:
    return load_module(
        "apply_project_bundle_for_tests",
        TOOL_ROOT / "apply_project_bundle.py",
    )


@pytest.fixture(scope="session")
def root_bundle_importer_module() -> ModuleType:
    return load_module(
        "import_chatgpt_bundle_for_tests",
        REPO_ROOT / "import_chatgpt_bundle.py",
    )
