"""Owner-scoped, advisory catalog installation status."""

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from installed_test_support import installed_store
from test_direct_services import Account, Client, ConflictOnceClient
from test_uninstall_review import _installed

from hermes_wisdom_plugin.catalog_status import CatalogInstallationStatus
from hermes_wisdom_plugin.contract import org_directory_name
from hermes_wisdom_plugin.direct_services import DirectState, EnrollmentService
from hermes_wisdom_plugin.install_execution import InstallExecutor
from hermes_wisdom_plugin.managed_target import validate_managed_target
from hermes_wisdom_plugin.package import PackagePolicyError
from hermes_wisdom_plugin.package_application import tree_hashes
from hermes_wisdom_plugin.skill_catalog import WisdomCatalog
from hermes_wisdom_plugin.uninstall_review import UninstallReceipts, UninstallReviewer


def _owner(profile: Path, *, account="account-1", organization="org-1"):
    return {
        "profile_name": "fixture", "profile_home": str(profile),
        "account_id": account, "organization_id": organization,
        "base_url": "https://gateway.example", "installation_id": "install-1",
    }


def _record(owner, target, **overrides):
    value = {
        "skill_id": "skill-1", "slug": "incident-handoff", "version": 1,
        "content_hash": "sha256:one", "baseline": {"SKILL.md": "sha256:one"},
        "target_path": str(target), "update_mode": "MANUAL", "state": "active",
        "owner": owner,
    }
    value.update(overrides)
    return value


def _publisher_record(owner, target, **overrides):
    value = _record(
        owner, target,
        content_hash="sha256:" + "d" * 64,
        manifest_hash="sha256:" + "b" * 64,
        baseline=tree_hashes(target),
    )
    value["target_provenance"] = {
        "kind": "publisher_source", "owner": owner,
        "source_path": str(target), "source_hash": "sha256:" + "a" * 64,
        "publication": {
            "operation_id": "publication-1", "remote_draft_id": "draft-1",
            "proposal_id": 1, "skill_id": value["skill_id"], "version": 1,
            "content_hash": value["content_hash"],
            "commit": "sha256:" + "c" * 64,
            "manifest_hash": value["manifest_hash"],
        },
    }
    value.update(overrides)
    return value


def _managed_target(profile, owner, slug="incident-handoff"):
    return profile / "skills" / "_wisdom" / org_directory_name(owner["organization_id"]) / slug


def _resolver(monkeypatch, result):
    monkeypatch.setattr(
        "hermes_wisdom_plugin.catalog_status.import_module",
        lambda _name: SimpleNamespace(_find_skill_dir=lambda _slug: result),
    )


def test_no_record_distinguishes_absent_and_unmanaged_profile_copy(tmp_path, monkeypatch):
    """An authored copy is available locally but has no managed version claim."""
    profile = tmp_path / "profile"
    owner = _owner(profile)
    _resolver(monkeypatch, None)
    status = CatalogInstallationStatus(installed_store(tmp_path / "state"), owner, profile)

    assert status.for_skill("skill-1", "incident-handoff", 2)["text"] == "Not installed"

    authored = profile / "skills" / "ops" / "incident-handoff"
    authored.mkdir(parents=True)
    (authored / "SKILL.md").write_text("# Owner copy\n", encoding="utf-8")
    _resolver(monkeypatch, authored)
    status = CatalogInstallationStatus(installed_store(tmp_path / "state"), owner, profile)

    result = status.for_skill("skill-1", "incident-handoff", 2)
    assert result["state"] == "unmanaged_local"
    assert result["text"] == "Local copy · published version unknown"
    assert result["installed_version"] is None


def test_missing_or_wrong_owner_managed_record_is_never_claimed_installed(tmp_path, monkeypatch):
    """Missing files and foreign ownership cannot establish an installed version."""
    profile = tmp_path / "profile"
    owner_a = _owner(profile)
    owner_b = _owner(profile, account="account-2", organization="org-2")
    store = installed_store(tmp_path / "state")
    missing = _managed_target(profile, owner_a)
    missing.mkdir(parents=True)
    (missing / "SKILL.md").write_text("# Managed\n", encoding="utf-8")
    store.record_install(_record(
        owner_a, missing,
        baseline={"SKILL.md": "sha256:one", "references/missing.md": "sha256:missing"},
    ))
    _resolver(monkeypatch, None)

    unavailable = CatalogInstallationStatus(store, owner_a, profile).for_skill(
        "skill-1", "incident-handoff", 2
    )
    isolated = CatalogInstallationStatus(store, owner_b, profile).for_skill(
        "skill-1", "incident-handoff", 2
    )

    assert unavailable["text"] == "Installation status unavailable"
    assert isolated["text"] == "Installation status unavailable"


@pytest.mark.parametrize("state", ["active", "inactive"])
@pytest.mark.parametrize("owner_shape", ["owner_foreign", "owner_missing"])
@pytest.mark.parametrize("resolver_finds_tree", [False, True])
@pytest.mark.parametrize("tree_present", [False, True])
def test_foreign_owner_record_has_no_catalog_actions(
    tmp_path, monkeypatch, state, owner_shape, resolver_finds_tree, tree_present,
):
    """Owner refusal cannot become an Install offer through a filtered read."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    executor, store, _client, owner, target = _installed(tmp_path)
    if state == "inactive":
        assert executor.uninstall("skill-1")["uninstalled"]
    snapshot = store.state.get("installed-core")
    record = snapshot["installations"]["skill-1"]
    if owner_shape == "owner_missing":
        record.pop("owner")
    else:
        record["owner"] = {**owner, "account_id": "another-account"}
    store.state.set("installed-core", snapshot)
    if tree_present and not target.exists():
        target.mkdir()
        (target / "SKILL.md").write_text("# Retained tree\n", encoding="utf-8")
    elif not tree_present and target.exists():
        shutil.rmtree(target)
    _resolver(monkeypatch, target if resolver_finds_tree and tree_present else None)

    _assert_foreign_catalog_status(store, owner, tmp_path)


def _assert_foreign_catalog_status(store, owner, profile):
    snapshot = store.state.get("installed-core")
    status = CatalogInstallationStatus(store, owner, profile).for_skill(
        "skill-1", "managed-skill", 2,
    )
    assert status == {
        "state": "unavailable", "text": "Installation status unavailable",
        "installed_version": None, "latest_version": 2,
    }
    provider = WisdomCatalog(None, "collective-wisdom", None)
    entry = provider.entry({
        "id": "skill-1", "slug": "managed-skill", "latest_version": 2,
        "installation_status": status,
    })
    assert {
        key: entry["provider"][key] for key in ("managed_state", "actions")
    } == {"managed_state": "unavailable", "actions": []}
    assert store.state.get("installed-core") == snapshot


@pytest.mark.parametrize("state", ["active", "inactive"])
@pytest.mark.parametrize("transition", ["A-B-A", "identity_conflict"])
@pytest.mark.parametrize("resolver_finds_tree", [False, True])
def test_reenrollment_keeps_previous_installation_unavailable(
    tmp_path, monkeypatch, state, transition, resolver_finds_tree,
):
    """Real setup rotates the owner but must not manufacture a new Install offer."""
    # pylint: disable=too-many-locals
    executor, store, _client, original, target = _installed(tmp_path)
    if state == "inactive":
        assert executor.uninstall("skill-1")["uninstalled"]
    direct = DirectState(store.state, store.root)
    account = Account()
    for key, value in original.items():
        if key != "installation_id":
            setattr(account, key, value)
    enrollment = EnrollmentService(direct, account, Client())
    enrollment.setup(True)
    first_owner = enrollment.owner()
    record = store.installation("skill-1")
    assert record is not None
    record = {**record, "owner": first_owner}
    store.record_install(record)
    _resolver(monkeypatch, target if resolver_finds_tree and target.exists() else None)
    validate_managed_target(executor.host, record, first_owner, require_tree=False)
    before = CatalogInstallationStatus(store, first_owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )
    assert before["state"] == ("installed" if state == "active" else "not_installed")
    enrollment.setup(True)
    assert enrollment.owner() == first_owner  # Same-owner active setup keeps its ID.

    if transition == "A-B-A":
        other = Account()
        other.profile_home = str(tmp_path)
        other.account_id = "another-account"
        other.organization_id = "another-org"
        EnrollmentService(direct, other, Client()).setup(True)
        enrollment = EnrollmentService(direct, account, Client())
    else:
        direct.set_identity({**direct.identity(), "state": "registering"})
        enrollment = EnrollmentService(direct, account, ConflictOnceClient())
    enrollment.setup(True)
    current = enrollment.owner()
    assert current["installation_id"] != first_owner["installation_id"]
    assert {**current, "installation_id": first_owner["installation_id"]} == first_owner
    retained = store.installation("skill-1")
    assert retained is not None and retained["owner"] == first_owner

    _assert_foreign_catalog_status(store, current, tmp_path)


def test_local_edits_remain_installed_with_integrity_checked_separately(tmp_path):
    """Presence uses the recorded version, matching the existing installed listing."""
    profile = tmp_path / "profile"
    owner = _owner(profile)
    target = _managed_target(profile, owner)
    target.mkdir(parents=True)
    skill = target / "SKILL.md"
    skill.write_text("# Original installed skill\n", encoding="utf-8")
    store = installed_store(tmp_path / "state")
    store.record_install(_record(owner, target, baseline=tree_hashes(target)))
    skill.write_text("# Owner-local refinement\n", encoding="utf-8")

    catalog = CatalogInstallationStatus(store, owner, profile).for_skill(
        "skill-1", "incident-handoff", 2,
    )
    executor = InstallExecutor(
        SimpleNamespace(installations=lambda _identity: []), store,
        None, None, None, lambda: owner,
    )
    inspected = executor.installed()[0]

    assert catalog["state"] == "installed"
    assert catalog["installed_version"] == inspected["version"] == 1
    assert inspected["state"] == "active" and inspected["modified"] is True
    assert "modified" not in catalog and "ready_to_use" not in catalog


def test_uninstalled_record_offers_install_again_like_a_never_installed_skill(
    tmp_path, monkeypatch,
):
    """A Wisdom uninstall leaves an inactive record; the skill must not read as unavailable."""
    executor, store, _client, owner, target = _installed(tmp_path)
    _resolver(monkeypatch, None)
    before = CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )
    assert before["state"] == "installed" and before["installed_version"] == 2

    reviewer = UninstallReviewer(
        store, UninstallReceipts(store, lambda: dict(owner)), executor.host, lambda: dict(owner),
    )
    assert executor.uninstall_reviewed(reviewer.plan("skill-1")["receipt"])["uninstalled"]
    assert store.installation("skill-1")["state"] == "inactive" and not target.exists()

    after = CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )
    assert after == {
        "state": "not_installed", "text": "Not installed",
        "installed_version": None, "latest_version": 2,
    }

    # A same-slug copy outside Wisdom is still the owner's local copy, never a claim.
    authored = tmp_path / "skills" / "ops" / "managed-skill"
    authored.mkdir(parents=True)
    (authored / "SKILL.md").write_text("# Owner copy\n", encoding="utf-8")
    _resolver(monkeypatch, authored)
    local = CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )
    assert local["state"] == "unmanaged_local" and local["installed_version"] is None


def test_damaged_inactive_record_stays_unavailable_instead_of_offering_a_refused_install(
    tmp_path, monkeypatch,
):
    """Install is offered only when a reinstall confirm would accept the history record."""
    executor, store, _client, owner, _target = _installed(tmp_path)
    _resolver(monkeypatch, None)
    reviewer = UninstallReviewer(
        store, UninstallReceipts(store, lambda: dict(owner)), executor.host, lambda: dict(owner),
    )
    assert executor.uninstall_reviewed(reviewer.plan("skill-1")["receipt"])["uninstalled"]
    inactive = store.installation("skill-1")
    assert inactive["state"] == "inactive"

    store.record_install({**inactive, "target_path": str(tmp_path / "skills" / "elsewhere")})
    with pytest.raises(PackagePolicyError):  # The confirm this record would meet.
        validate_managed_target(executor.host, store.installation("skill-1"), owner,
                                require_tree=False)
    damaged = CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )
    assert damaged == {
        "state": "unavailable", "text": "Installation status unavailable",
        "installed_version": None, "latest_version": 2,
    }

    store.record_install(inactive)
    repaired = CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )
    assert repaired["state"] == "not_installed"

    # The guard is about the record not being active, not about one spelling of it.
    for state in ("removed", None):
        store.record_install({
            **{key: value for key, value in inactive.items() if key != "state"},
            **({"state": state} if state is not None else {}),
            "target_path": str(tmp_path / "skills" / "elsewhere"),
        })
        assert CatalogInstallationStatus(store, owner, tmp_path).for_skill(
            "skill-1", "managed-skill", 2,
        )["state"] == "unavailable", state

    # A host that cannot validate the target (not a policy verdict) fails closed too.
    store.record_install(inactive)

    def unreadable(_target):
        raise OSError("unreadable")

    failing = SimpleNamespace(skills_root=executor.host.skills_root, validate_target=unreadable)
    assert CatalogInstallationStatus(store, owner, tmp_path, host=failing).for_skill(
        "skill-1", "managed-skill", 2,
    )["state"] == "unavailable"


def test_inactive_record_with_something_at_its_target_stays_unavailable(tmp_path, monkeypatch):
    """The reinstall confirm also refuses a valid history record whose target is occupied."""
    executor, store, _client, owner, target = _installed(tmp_path)
    _resolver(monkeypatch, None)
    reviewer = UninstallReviewer(
        store, UninstallReceipts(store, lambda: dict(owner)), executor.host, lambda: dict(owner),
    )
    assert executor.uninstall_reviewed(reviewer.plan("skill-1")["receipt"])["uninstalled"]
    assert not target.exists()
    assert CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )["state"] == "not_installed"

    occupied = {"state": "unavailable", "text": "Installation status unavailable",
                "installed_version": None, "latest_version": 2}
    target.mkdir()
    (target / "SKILL.md").write_text("# recreated by hand\n", encoding="utf-8")
    record = store.installation("skill-1")
    # The record itself still validates; only the occupied target refuses the confirm.
    assert validate_managed_target(executor.host, record, owner, require_tree=False) == target
    with pytest.raises(PackagePolicyError, match="inactive managed target still exists"):
        executor._begin_install(  # pylint: disable=protected-access
            {"skill_id": "skill-1"}, "receipt-x", owner, False, None,
        )
    assert CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    ) == occupied

    shutil.rmtree(target)
    target.symlink_to(tmp_path / "nowhere")  # A link at the target fails validation itself.
    assert CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    ) == occupied

    target.unlink()
    assert CatalogInstallationStatus(store, owner, tmp_path).for_skill(
        "skill-1", "managed-skill", 2,
    )["state"] == "not_installed"


def test_exact_publisher_source_record_is_managed_without_canonical_reinstall(tmp_path):
    """Recognize a proven publisher source without requiring a canonical copy."""

    profile = tmp_path / "profile"
    owner = _owner(profile)
    target = profile / "skills" / "authored" / "incident-handoff"
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("# Published source\n", encoding="utf-8")
    store = installed_store(tmp_path / "state")
    store.record_install(_publisher_record(owner, target))

    status = CatalogInstallationStatus(store, owner, profile).for_skill(
        "skill-1", "incident-handoff", 2,
    )

    assert status == {
        "state": "installed", "text": "Installed v1 · update to v2 available",
        "installed_version": 1, "latest_version": 2,
    }


def test_malformed_remote_slug_cannot_be_resolved_as_a_path(tmp_path, monkeypatch):
    """Reject traversal before calling the local skill resolver."""
    profile = tmp_path / "profile"
    owner = _owner(profile)
    calls = []
    monkeypatch.setattr(
        "hermes_wisdom_plugin.catalog_status.import_module",
        lambda _name: SimpleNamespace(
            _find_skill_dir=lambda slug: calls.append(slug) or tmp_path
        ),
    )
    status = CatalogInstallationStatus(installed_store(tmp_path / "state"), owner, profile)

    result = status.for_skill("skill-1", "../../outside", 2)

    assert result["text"] == "Installation status unavailable"
    assert not calls


def test_unavailable_local_aggregate_fails_unknown_not_not_installed(tmp_path):
    """Unreadable local state is unknown, not evidence of absence."""
    def broken_installations(*, owner):
        del owner
        raise RuntimeError("state unavailable")

    profile = tmp_path / "profile"
    store = SimpleNamespace(installations=broken_installations)
    result = CatalogInstallationStatus(store, _owner(profile), profile).for_skill(
        "skill-1", "incident-handoff", 2
    )

    assert result["text"] == "Installation status unavailable"


def test_unavailable_host_skill_inspection_fails_unknown(tmp_path, monkeypatch):
    """Missing host inspection support does not manufacture a Not installed label."""
    profile = tmp_path / "profile"
    monkeypatch.setattr(
        "hermes_wisdom_plugin.catalog_status.import_module",
        lambda _name: (_ for _ in ()).throw(ImportError("host helper unavailable")),
    )
    status = CatalogInstallationStatus(
        installed_store(tmp_path / "state"), _owner(profile), profile
    )

    result = status.for_skill("skill-1", "incident-handoff", 2)

    assert result["text"] == "Installation status unavailable"


def _host_tools(tmp_path, tree, external=(), *, resolver=None):
    """Fake host modules: the per-slug resolver plus the primitives it is built from."""
    base = tmp_path / "profile" / "skills"
    counts = {"iter": 0, "read": 0, "resolver": 0}
    for relative, text in tree.items():
        (base / relative).mkdir(parents=True, exist_ok=True)
        (base / relative / "SKILL.md").write_text(text, encoding="utf-8")

    def read_skill_name(skill_md, fallback):
        counts["read"] += 1
        head = skill_md.read_text(encoding="utf-8").split("\n")
        names = (line.split(":", 1)[1].strip() for line in head if line.startswith("name:"))
        return next(names, fallback)

    def iter_skill_index_files(skills_dir, filename):
        counts["iter"] += 1
        assert skills_dir == base and filename == "SKILL.md"
        return iter(sorted(skills_dir.rglob(filename)))

    def find_skill_dir(slug):
        counts["resolver"] += 1
        return resolver(slug) if resolver else None

    tools = SimpleNamespace(
        _find_skill_dir=find_skill_dir, _skills_dir=lambda: base, read_skill_name=read_skill_name,
        iter_skill_index_files=iter_skill_index_files,
        is_external_skill_path=lambda path: any(base / item in path.parents for item in external),
    )
    return base, tools, counts


def test_unmanaged_lookups_read_the_local_skills_tree_once_per_reader(tmp_path, monkeypatch):
    """Twenty rows cost one tree walk and one frontmatter read per SKILL.md, not twenty walks.

    The host's per-slug resolver walks the whole skills tree and parses every
    frontmatter on each call; a discovery page of twenty rows made the Skills tab
    pay that twenty times per route.
    """
    tree = {
        "ops/incident-handoff": "---\nname: incident-handoff\n---\n# ops copy\n",
        "duplicate-named": "---\nname: incident-handoff\n---\n# second copy, first wins\n",
        "folder-named": "# no frontmatter: the folder name is the skill name\n",
        "mounted/external-one": "---\nname: external-one\n---\n# excluded by the host\n",
    }
    base, tools, counts = _host_tools(tmp_path, tree, external=("mounted",))
    monkeypatch.setattr("hermes_wisdom_plugin.catalog_status.import_module", lambda _name: tools)
    profile = tmp_path / "profile"
    status = CatalogInstallationStatus(
        installed_store(tmp_path / "state"), _owner(profile), profile)

    states = {slug: status.for_skill(f"skill-{index}", slug, 2)["state"]
              for index, slug in enumerate(["incident-handoff", "folder-named", "external-one"]
                                           + [f"absent-{index}" for index in range(17)])}

    assert states["incident-handoff"] == "unmanaged_local"
    assert states["folder-named"] == "unmanaged_local"
    assert states["external-one"] == "not_installed"
    assert all(states[f"absent-{index}"] == "not_installed" for index in range(17))
    assert counts == {"iter": 1, "read": 3, "resolver": 0}, counts
    first = base / "duplicate-named"
    assert status._unmanaged_dir("incident-handoff") == first  # pylint: disable=protected-access


def test_unmanaged_lookup_falls_back_to_the_host_resolver_without_index(tmp_path, monkeypatch):
    """An older host that offers only ``_find_skill_dir`` keeps the per-slug path."""
    profile = tmp_path / "profile"
    authored = profile / "skills" / "ops" / "incident-handoff"
    authored.mkdir(parents=True)
    (authored / "SKILL.md").write_text("# Owner copy\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(
        "hermes_wisdom_plugin.catalog_status.import_module",
        lambda _name: SimpleNamespace(_find_skill_dir=lambda slug: calls.append(slug) or authored),
    )
    status = CatalogInstallationStatus(
        installed_store(tmp_path / "state"), _owner(profile), profile)

    assert status.for_skill("skill-1", "incident-handoff", 2)["state"] == "unmanaged_local"
    assert status.for_skill("skill-2", "other", 2)["state"] == "unmanaged_local"
    assert calls == ["incident-handoff", "other"]


def test_unreadable_skills_tree_fails_unknown_for_every_row(tmp_path, monkeypatch):
    """A tree walk that raises is unknown status, never a Not installed label."""
    base, tools, _counts = _host_tools(tmp_path, {"ops/one": "---\nname: one\n---\n"})

    def broken(_skills_dir, _filename):
        raise OSError("skills tree unreadable")
    tools.iter_skill_index_files = broken
    monkeypatch.setattr("hermes_wisdom_plugin.catalog_status.import_module", lambda _name: tools)
    profile = tmp_path / "profile"
    status = CatalogInstallationStatus(
        installed_store(tmp_path / "state"), _owner(profile), profile)

    assert status.for_skill("skill-1", "one", 2)["text"] == "Installation status unavailable"
    assert status.for_skill("skill-2", "two", 2)["text"] == "Installation status unavailable"
    assert base.is_dir()
