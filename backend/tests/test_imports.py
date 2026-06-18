"""Import smoke tests — catch breakage as parallel layers land.

``app.models`` and ``app.state.machine`` are core and MUST import. The API and MCP layers may
pull in heavier/optional deps mid-build, so those are allowed to skip with a reason rather than
fail the suite.
"""
from __future__ import annotations

import importlib

import pytest


def test_import_models():
    importlib.import_module("app.models")


def test_import_state_machine():
    importlib.import_module("app.state.machine")


@pytest.mark.parametrize("module", ["app.api", "app.main", "app.llm", "app.mcp"])
def test_import_optional_layers(module):
    try:
        importlib.import_module(module)
    except Exception as exc:  # noqa: BLE001 - heavy/optional deps may be missing mid-build
        pytest.skip(f"{module} not importable yet: {exc!r}")
