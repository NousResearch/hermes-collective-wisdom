"""Real core registration and skill_manage with the installed, unenrolled plugin."""
# pylint: disable=missing-function-docstring,duplicate-code
import os
from pathlib import Path
import subprocess
import sys

import pytest


_HOSTS = [path for path in os.environ.get("WISDOM_HOST_AGENT_DIRS", "").split(os.pathsep)
          if path and (Path(path) / "hermes_cli/skill_catalog/facade.py").is_file()]

_PROBE = r'''
import json
import sys
from pathlib import Path
from types import SimpleNamespace

host, plugin, scenario = sys.argv[1:]
sys.path[:0] = [host, plugin, str(Path(plugin) / "tests")]
from hermes_constants import get_hermes_home
from hermes_cli.plugins_manifest import PluginManifest
from hermes_cli.skill_catalog import registry
from hermes_cli.skill_catalog.projection import Projection
from hermes_wisdom_plugin.catalog_registration import register_catalog
from hermes_wisdom_plugin.runtime import InvocationService
from installed_test_support import JsonState
from test_uninstall_review import _installed
from tools.skill_manager_tool import skill_manage

home = get_hermes_home()
root = home / "plugin-state"
root.mkdir()
state = JsonState(root)
(home / "config.yaml").write_text(''' + '"""' + '''plugins:
  enabled: [collective-wisdom]
  entries:
    collective-wisdom:
      enabled: true
      granted_capabilities: [skills.catalog]
''' + '"""' + ''')
manifest = PluginManifest(name="collective-wisdom", version="1", capabilities=["skills.catalog"])
ctx = SimpleNamespace(manifest=manifest, has_capability=lambda name: name == "skills.catalog")
ctx.register_skill_catalog = lambda provider: registry.register_catalog(ctx, provider, scope=home)
runtime = SimpleNamespace(profile=("default", home), plugin_id="collective-wisdom", registrations=[],
    _service=lambda: InvocationService(root, ("default", home), state=state),
    _close_service=lambda service: service.close())
if scenario == "orphan":
    _, store, _, _, _ = _installed(home / "previous-owner")
    row, = store.installations()
    runtime._service().installed.record_install(row)
before = state.path.read_bytes() if state.path.exists() else None
provider = register_catalog(ctx, runtime)
print("HOST", registry.__file__, "PLUGIN", sys.modules[InvocationService.__module__].__file__)
registry.publish(provider.source, scope=home)
entry, = registry.snapshot(scope=home)
projection = Projection(home)
try:
    result = json.loads(skill_manage("create", "ordinary-local", content=''' + '"""' + '''---
name: ordinary-local
description: A local skill created without Wisdom enrollment.
---
# Local
Keep this skill local.
''' + '"""' + '''))
    doc = projection.read()
    owner = doc["registrations"][entry.registration_id]
    if scenario == "fresh":
        assert result.get("success") is True, result
        assert (home / "skills/ordinary-local/SKILL.md").is_file()
        assert owner["state"] == "ready", doc
        assert not doc["targets"] and not doc["reservations"], doc
    else:
        assert result.get("success") is False, result
        assert "ownership_state_unavailable" in result["error"], result
        assert not (home / "skills/ordinary-local").exists()
        assert owner["state"] == "reconciling", doc
    assert (state.path.read_bytes() if state.path.exists() else None) == before
    print(json.dumps({"scenario": scenario, "result": result, "ownership": owner["state"]}))
finally:
    registry.restore_registration(provider.source, provider, None, scope=home)
'''


@pytest.mark.parametrize("host", _HOSTS or [None])
@pytest.mark.parametrize("scenario", ["fresh", "orphan"])
def test_real_core_unenrolled_inventory_controls_local_creation(host, scenario, tmp_path):
    if host is None:
        pytest.skip("set WISDOM_HOST_AGENT_DIRS to a host with the skill catalog facade")
    home = tmp_path / "isolated-home"
    home.mkdir()
    environment = {key: os.environ[key] for key in ("PATH", "LANG") if key in os.environ}
    environment.update(HOME=str(home), HERMES_HOME=str(home), PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [sys.executable, "-c", _PROBE, host, str(Path(__file__).resolve().parents[1]), scenario],
        cwd=tmp_path, env=environment, text=True, capture_output=True, check=False, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
