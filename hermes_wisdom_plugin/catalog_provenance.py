"""Local-only managed skill provenance, independent of provider availability."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from contextlib import nullcontext
from pathlib import Path

from .managed_target import validate_managed_target
from .package_application import fsync_directory

MARKER = '.hermes-catalog.json'
SETTING = 'catalog.local_edits'


def marker_lock(host):
    """Use the host's ordinary cross-process skill lock where catalog support exists."""
    try:
        from tools.skill_usage import skill_file_lock  # pylint: disable=import-outside-toplevel
    except ImportError:
        return nullcontext()
    return skill_file_lock(host.skills_root / '.locks/catalog.lock')


def local_edits(get_config):
    """The plugin setting decides; absent or unrecognised values keep local edits allowed."""
    value = get_config(SETTING, 'allow') if callable(get_config) else 'allow'
    return value if value in ('allow', 'refuse') else 'allow'


def bind(executor, plugin_key, get_config):
    """Mark an executor's publications as catalog-managed under the current setting."""
    executor.marker_plugin = plugin_key
    executor.marker_edits = local_edits(get_config)


def _content(plugin_key, skill_id, edits):
    source = f"plugin.{hashlib.sha256(plugin_key.encode()).hexdigest()}.team"
    return json.dumps({'schema_version': 1, 'plugin_id': plugin_key, 'source': source,
                       'identifier': source + ':' + skill_id, 'local_edits': edits},
                      sort_keys=True).encode()


def write_marker(target, plugin_key, skill_id, edits='allow'):
    """Atomically and durably publish the marker; a crash leaves the old marker or none."""
    target = Path(target)
    marker = target / MARKER
    if marker.is_symlink():
        raise ValueError('catalog marker is redirected')
    # A sibling of the skill directory keeps an interrupted write out of its tree.
    temporary = target.parent / f".{target.name}.{uuid.uuid4().hex}.catalog.tmp"
    try:
        with temporary.open('xb') as stream:
            stream.write(_content(plugin_key, skill_id, edits))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, marker)
        fsync_directory(target)
    finally:
        temporary.unlink(missing_ok=True)


def strip_marker(target):
    """A preserved local copy is the user's skill, never provider-managed."""
    marker = Path(target) / MARKER
    if marker.is_symlink() or marker.exists():
        marker.unlink()
        fsync_directory(Path(target))


def adopt(store, host, plugin_key, edits='allow'):
    """Mark every active owned install and repair our markers. A bad row never blocks others.

    An edited tree stays managed, like an edited bundled or hub skill in Hermes, so it gets
    the same marker protection as an unedited one; the update or uninstall review is where
    the edits are decided on. Inactive records and publisher sources are never claimed.
    """
    for row in store.installations():
        try:
            publisher = (row.get('target_provenance') or {}).get('kind') == 'publisher_source'
            if row.get('state') != 'active' or publisher:
                continue
            target = validate_managed_target(host, row, row['owner'], require_tree=True)
            marker = target / MARKER
            with marker_lock(host):
                if not marker.is_file() or marker.is_symlink() or marker.read_bytes() != _content(
                        plugin_key, row['skill_id'], edits):
                    write_marker(target, plugin_key, row['skill_id'], edits)
        except (OSError, ValueError, RuntimeError):
            continue
