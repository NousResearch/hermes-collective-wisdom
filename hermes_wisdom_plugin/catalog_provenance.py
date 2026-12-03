"""Local-only managed skill provenance, independent of provider availability."""
from __future__ import annotations

import hashlib
import json
from contextlib import nullcontext
from pathlib import Path

from .managed_target import validate_managed_target
from .package_application import tree_hashes

MARKER = '.hermes-catalog.json'


def marker_lock(host):
    """Use the host's ordinary cross-process skill lock where catalog support exists."""
    try:
        from tools.skill_usage import skill_file_lock  # pylint: disable=import-outside-toplevel
    except ImportError:
        return nullcontext()
    return skill_file_lock(host.skills_root / '.locks/catalog.lock')


def write_marker(target, plugin_key, skill_id):
    """Called on private staging before its atomic publication, or for local adoption."""
    source = f"plugin.{hashlib.sha256(plugin_key.encode()).hexdigest()}.team"
    content = json.dumps({'schema_version': 1, 'plugin_id': plugin_key, 'source': source,
                          'identifier': source + ':' + skill_id}, sort_keys=True)
    marker = Path(target) / MARKER
    if marker.is_symlink():
        raise ValueError('catalog marker is redirected')
    marker.write_text(content, encoding='utf-8')


def adopt(store, host, plugin_key):
    """Mark existing owner-bound exact native installs. A bad row never blocks others."""
    for row in store.installations():
        try:
            publisher = (row.get('target_provenance') or {}).get('kind') == 'publisher_source'
            if row.get('state') != 'active' or publisher:
                continue
            target = validate_managed_target(host, row, row['owner'], require_tree=True)
            with marker_lock(host):
                if tree_hashes(target) != row['baseline']:
                    continue
                if not (target / MARKER).exists():
                    write_marker(target, plugin_key, row['skill_id'])
        except (OSError, ValueError, RuntimeError):
            continue
