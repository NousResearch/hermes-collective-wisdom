"""The Desktop test toolchain must not look like a runtime Node dependency to Hermes.

Hermes treats a ``package.json`` at the plugin root as a Node sidecar declaration: install
asks to run ``npm ci`` and update reruns it whenever the manifest or lock changes. The
plugin has no runtime Node dependencies, so the test-only manifest lives under
``tests/desktop``.
"""

from __future__ import annotations

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DESKTOP_TESTS = PROJECT_ROOT / "tests" / "desktop"


def test_plugin_root_declares_no_node_dependencies() -> None:
    """No root manifest or lock, so hosts never offer or rerun ``npm ci`` for the plugin."""
    assert not (PROJECT_ROOT / "package.json").exists()
    assert not (PROJECT_ROOT / "package-lock.json").exists()
    assert "include package.json" not in (PROJECT_ROOT / "MANIFEST.in").read_text(encoding="utf-8")


def test_desktop_test_manifest_is_private_and_dev_only() -> None:
    """The moved manifest keeps the pinned test toolchain and runs the same test files."""
    manifest = json.loads((DESKTOP_TESTS / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((DESKTOP_TESTS / "package-lock.json").read_text(encoding="utf-8"))
    assert manifest["private"] is True
    assert "dependencies" not in manifest
    assert set(manifest["devDependencies"]) == {
        "@tanstack/react-query", "jsdom", "react", "react-dom",
    }
    assert lock["packages"][""]["devDependencies"] == manifest["devDependencies"]
    assert "tests/desktop/*.test.mjs" in manifest["scripts"]["test"]
