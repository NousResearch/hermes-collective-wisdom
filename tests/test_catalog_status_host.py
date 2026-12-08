"""Catalog installation status against the real Hermes ``tools.skill_usage`` resolver.

Runs only when ``WISDOM_AGENT_DIR`` names a Hermes Agent source tree. The one-pass
local skill index must answer exactly what the host's per-slug ``_find_skill_dir``
answers, for every shape the host distinguishes: frontmatter names, folder-name
fallback, nested support folders, duplicate names (first in walk order), and
skills under configured external mounts (excluded).
"""

# pylint: disable=missing-function-docstring

from __future__ import annotations

import json
import os
import textwrap
from pathlib import Path

import pytest
from host_probe_support import isolated_host_environment, run_host_python

PROJECT_ROOT = Path(__file__).resolve().parents[1]

_PROBE = textwrap.dedent("""
    import json, sys
    from pathlib import Path
    from hermes_wisdom_plugin.catalog_status import CatalogInstallationStatus, _UNINDEXED
    from hermes_wisdom_plugin.qualification import _eligible_path
    from hermes_constants import set_hermes_home_override, reset_hermes_home_override
    from tools import skill_usage

    profile, names = Path(sys.argv[1]), json.loads(sys.argv[2])
    owner = {"profile_name": "fixture", "profile_home": str(profile), "account_id": "a",
             "organization_id": "o", "base_url": "https://gateway.example", "installation_id": "i"}

    class Store:
        def installations(self, *, owner=None):
            return []

    token = set_hermes_home_override(str(profile))
    try:
        reads = []
        original = skill_usage.read_skill_name
        def counted(skill_md, fallback):
            reads.append(str(skill_md))
            return original(skill_md, fallback)
        skill_usage.read_skill_name = counted
        status = CatalogInstallationStatus(Store(), owner, profile)
        observed = {name: status.for_skill(f"id-{name}", name, 2)["state"] for name in names}
        indexed = status._local_index is not _UNINDEXED
        index_reads = list(reads)
        reads.clear()
        skill_usage.read_skill_name = original

        reference = {}
        for name in names:
            found = skill_usage._find_skill_dir(name)
            if found is None:
                reference[name] = "not_installed"
            else:
                eligible = _eligible_path(name, skills_root=profile / "skills",
                                          skill_resolver=lambda _n, found=found: Path(found))
                reference[name] = "unavailable" if eligible is None else "unmanaged_local"
        dirs = {name: str(status._unmanaged_dir(name)) for name in names
                if skill_usage._find_skill_dir(name) is not None}
        host_dirs = {name: str(skill_usage._find_skill_dir(name)) for name in dirs}
    finally:
        reset_hermes_home_override(token)
    print(json.dumps({"observed": observed, "reference": reference, "indexed": indexed,
                      "index_reads": index_reads, "dirs": dirs, "host_dirs": host_dirs}))
""")


def _skill(root: Path, relative: str, text: str) -> None:
    path = root / "skills" / relative
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(text, encoding="utf-8")


def _front(name: str) -> str:
    return f"---\nname: {name}\ndescription: {name} helper\n---\n# {name}\n"


def test_one_pass_index_matches_the_host_resolver_for_every_row(tmp_path) -> None:
    agent_dir = os.environ.get("WISDOM_AGENT_DIR")
    if not agent_dir:
        pytest.skip("Set WISDOM_AGENT_DIR to a Hermes Agent source tree")
    profile = tmp_path / "profile"
    tree = {
        "mine": _front("mine"),
        "dir-name": _front("front-name"),
        "lead": "\n---\nname: lead-name\n---\n",
        "folder-named": "# no frontmatter\n",
        "hubdir/installed": _front("hub-front"),
        "vendor/ext-skill": _front("ext-skill"),
        "parent": _front("parent"),
        "parent/references/inner": _front("support-inner"),
        "pkg/node_modules/dep": _front("nm-dep"),
        "a-first/twin": "---\nname: twin\ndescription: first twin\n---\n",
        "b-second/twin": "---\nname: twin\ndescription: second twin\n---\n",
        "aaa-vendor/parent-copy": "---\nname: parent\ndescription: external copy\n---\n",
        "_wisdom/org/managed-copy": _front("managed-copy"),
    }
    for relative, text in tree.items():
        _skill(profile, relative, text)
    skills = profile / "skills"
    (profile / "config.yaml").write_text(
        f"skills:\n  external_dirs:\n    - {skills / 'vendor'}\n    - {skills / 'aaa-vendor'}\n",
        encoding="utf-8")
    names = ["mine", "front-name", "dir-name", "lead-name", "lead", "folder-named", "hub-front",
             "ext-skill", "parent", "support-inner", "nm-dep", "twin", "managed-copy", "absent-one",
             "absent-two"]
    host = Path(agent_dir).resolve()
    environment = isolated_host_environment(
        home=tmp_path, hermes_home=profile, host_path=host, python_paths=(host, PROJECT_ROOT),
    )
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    result = run_host_python(["-c", _PROBE, str(profile), json.dumps(names)], cwd=tmp_path,
                             timeout=120, environment=environment)
    observed = json.loads(result.stdout.strip().splitlines()[-1])
    assert observed["indexed"] is True
    assert observed["observed"] == observed["reference"]
    assert observed["observed"]["mine"] == "unmanaged_local"
    assert observed["observed"]["front-name"] == "unmanaged_local"
    assert observed["observed"]["folder-named"] == "unmanaged_local"
    assert observed["observed"]["ext-skill"] == "not_installed"
    assert observed["observed"]["absent-one"] == "not_installed"
    assert observed["dirs"] == observed["host_dirs"]
    # One tree read for fifteen rows: every indexed SKILL.md parsed once, external mounts never.
    assert len(observed["index_reads"]) == len(set(observed["index_reads"]))
    assert not any("/vendor/" in path or "/aaa-vendor/" in path for path in observed["index_reads"])
