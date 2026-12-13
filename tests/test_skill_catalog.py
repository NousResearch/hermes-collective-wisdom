"""Provider wire reads against a fake host, with no core feature checkout."""
# pylint: disable=missing-function-docstring,too-few-public-methods,protected-access
# pylint: disable=redefined-outer-name,import-outside-toplevel,duplicate-code

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from test_uninstall_review import _installed

from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomUnavailable


CONTEXT = {"profile_key": "profile_fixture_01", "plugin_key": "collective-wisdom",
           "request_id": "request_fixture_01",
           "deadline_ms": 9999999999999}


def request(**fields):
    return {"context": dict(CONTEXT), **fields}


@pytest.fixture
def catalog(tmp_path):
    from hermes_wisdom_plugin.skill_catalog import WisdomCatalog

    executor, store, _client, owner, target = _installed(tmp_path)
    rows = [{"id": f"skill-{index}", "slug": f"skill-{index}",
             "author_description": f"Description {index}", "latest_version": 2,
             "created_by_display_name": "A teammate", "tags": ["team"],
             "installation_status": {"state": "not_installed"}}
            for index in range(45)]
    closed = []
    service = SimpleNamespace(
        profile=("default", tmp_path), native_owner=lambda: dict(owner), installed=store,
        search_skills=lambda query: [row for row in rows if query in row["slug"]],
        check_owner=lambda: None, executor=executor, probe_discovery=lambda: None,
        list_skills=lambda: pytest.fail("availability lists rows it discards"),
        resolve_skill=lambda _id: pytest.fail("the catalog reads exact ids, never slug searches"),
        may_publish=lambda: True,
    )

    @contextmanager
    def services():
        try:
            yield service
        finally:
            closed.append(True)

    provider = WisdomCatalog(services, "collective-wisdom", executor.host)
    return provider, service, rows, target, closed


def test_search_maps_existing_catalog_and_pages_past_twenty(catalog):
    provider, _service, _rows, _target, closed = catalog
    first = provider.search(request(query="", limit=20, cursor=None))
    assert first["ok"]
    page = first["data"]
    assert len(page["items"]) == 20 and page["next_cursor"]
    second = provider.search(request(query="", limit=20, cursor=page["next_cursor"]))["data"]
    third = provider.search(request(query="", limit=20, cursor=second["next_cursor"]))["data"]
    all_rows = page["items"] + second["items"] + third["items"]
    assert len({row["identifier"] for row in all_rows}) == 45
    assert third["next_cursor"] is None
    row = all_rows[0]
    assert row["provider"] == {
        "id": "team", "plugin_id": "collective-wisdom", "label": "Team Skills",
        "version": "2", "author": "A teammate", "managed_state": "not_installed",
        "scan_verdict": "unknown", "actions": ["install"],
    }
    assert row["name"] == "skill-0" and row["description"] == "Description 0"
    assert row["identifier"] == provider.source + ":skill-0"
    assert row["repo"] is row["path"] is None and row["trust_level"] == "community"
    assert len(closed) == 3


def test_rows_carry_team_usage_and_gateway_category(catalog):
    provider, _service, rows, _target, _closed = catalog
    rows[0].update(install_count=7, category="devops")
    rows[1].update(install_count=7, members_30d=12, category="x" * 65)
    rows[2].update(install_count=True, category="line\nbreak")
    # Below Gateway's privacy minimum the member count is null: hidden, not the install count.
    rows[3].update(install_count=9, members_30d=None)
    first, second, third, hidden = provider.search(request(query="", limit=4))["data"]["items"]
    assert (first["usage"], first["category"]) == (7, "devops")
    assert (second["usage"], second["category"]) == (12, None)
    assert (third["usage"], third["category"]) == (None, None)
    assert hidden["usage"] is None
    # The install count rides beside either usage, so a list can still rank by installs.
    assert [row["installs"] for row in (first, second, third, hidden)] == [7, 7, None, 9]
    assert "share" not in first["provider"]["actions"]


def test_rows_carry_the_version_the_team_recommends(catalog):
    provider, _service, rows, _target, _closed = catalog
    rows[0]["recommendation"] = {"version": 1, "source": "admin_approval"}
    rows[1]["recommendation"] = None
    rows[2]["recommendation"] = {"version": True}
    first, second, third = provider.search(request(query="", limit=3))["data"]["items"]
    assert first["recommended_version"] == "1"
    assert second["recommended_version"] is third["recommended_version"] is None
    # A row shows the version Install gets: the recommended one, else the latest.
    assert [row["provider"]["version"] for row in (first, second, third)] == ["1", "2", "2"]


def test_rows_name_their_publisher_once_and_the_viewer_as_you(catalog):
    provider, service, rows, _target, _closed = catalog
    viewer = service.native_owner()["account_id"]
    for row in rows:
        del row["created_by_display_name"]
        row["created_by_user_id"] = "someone-else"
    rows[0]["created_by_user_id"] = viewer
    calls = []

    def publishers(references, *, timeout):
        calls.append([ref["skill_id"] for ref in references])
        assert timeout == (2, 3)
        return {(ref["skill_id"], ref["version"]):
                {"publisher_display_name": "Ada " + ref["skill_id"]} for ref in references}

    service.notice_publishers = publishers
    items = provider.search(request(query="", limit=20))["data"]["items"]
    assert items[0]["provider"]["author"] == "You"
    assert items[1]["provider"]["author"] == "Ada skill-1"
    assert [len(batch) for batch in calls] == [8, 8, 3]
    provider.search(request(query="", limit=20))
    assert len(calls) == 3


def test_an_unreachable_portal_leaves_publishers_unnamed_without_failing_search(catalog):
    provider, service, rows, _target, _closed = catalog
    for row in rows:
        del row["created_by_display_name"]
    calls = []

    def unreachable(references, *, timeout):
        calls.append((references, timeout))
        raise WisdomAuthError("Portal origin is unavailable")

    service.notice_publishers = unreachable
    result = provider.search(request(query="", limit=20))
    assert result["ok"] and len(calls) == 1
    assert {item["provider"]["author"] for item in result["data"]["items"]} == {None}


def test_ready_source_offers_share_only_with_share_authority(catalog):
    provider, service, _rows, _target, _closed = catalog
    assert provider.availability(request())["data"] == {
        "state": "ready", "message": "", "shares": True, "organization": None, "role": "member"}
    service.may_publish = lambda: False
    assert provider.availability(request())["data"]["shares"] is False


def test_search_cursor_is_bound_to_query_and_owner(catalog):
    provider, service, _rows, _target, _closed = catalog
    cursor = provider.search(request(query="", limit=20))["data"]["next_cursor"]
    result = provider.search(request(query="skill", cursor=cursor))
    assert result["error"]["code"] == "invalid_request"
    original = service.native_owner()
    service.native_owner = lambda: {**original, "account_id": "other-account"}
    assert provider.search(request(query="", cursor=cursor))["error"]["code"] == "invalid_request"


def test_gateway_failure_is_unavailable_not_an_empty_library(catalog):
    provider, service, _rows, _target, _closed = catalog

    def unavailable(_query):
        raise WisdomUnavailable()

    service.search_skills = unavailable
    result = provider.search(request(query=""))
    assert result["ok"] is False and result["error"]["code"] == "provider_unavailable"


def test_known_ineligible_accounts_hide_source_but_network_failure_does_not(catalog):
    provider, service, _rows, _target, _closed = catalog

    def no_access():
        raise WisdomAuthError("No wisdom scope")

    service.native_owner = no_access
    assert provider.availability(request())["data"]["state"] == "hidden"

    def network_failure():
        raise WisdomUnavailable()

    service.native_owner = network_failure
    assert provider.availability(request())["data"]["state"] == "unavailable"


def test_availability_probes_gateway_and_hides_setup_pending(catalog):
    from hermes_wisdom_plugin.errors import WisdomValidationError

    provider, service, _rows, _target, _closed = catalog
    probes = []
    service.probe_discovery = lambda: probes.append(True)
    assert provider.availability(request())["data"] == {
        "state": "ready", "message": "", "shares": True, "organization": None, "role": "member"}
    assert probes == [True]  # one bounded probe; the discarded rows are never listed or enriched

    def lost():
        raise WisdomUnavailable()

    service.probe_discovery = lost
    assert provider.availability(request())["data"]["state"] == "unavailable"

    def pending():
        raise WisdomValidationError("setup is missing", code="setup_required")

    service.native_owner = pending
    assert provider.availability(request())["data"]["state"] == "hidden"


def test_installed_is_local_only_and_edited_trees_stay_managed(catalog):
    provider, service, _rows, target, _closed = catalog
    original = service.installed._read()
    first = provider.installed(request(limit=20, cursor=None))["data"]["items"][0]
    assert first["managed_state"] == "installed"
    assert (first["target_relative_path"]
        == target.relative_to(service.profile[1] / "skills").as_posix())
    assert first["installed_version"] == "2" and first["installation_revision"]
    (target / "SKILL.md").write_text("replaced while the provider was disabled")
    # Like bundled and hub skills, an edited copy stays tracked: the review
    # decides what update or uninstall does with the edits, not the listing.
    edited = provider.installed(request())["data"]["items"][0]
    assert edited["managed_state"] == "installed"
    assert edited["actions"] == first["actions"] == ["update", "uninstall"]
    assert edited["installed_version"] == "2"
    backup = target.with_name("backup")
    target.rename(backup)
    removed = provider.installed(request())["data"]["items"][0]
    assert removed["managed_state"] == "removed" and removed["actions"] == ["install"]
    target.symlink_to(backup, target_is_directory=True)
    refused = provider.installed(request())["data"]["items"][0]
    assert refused["managed_state"] == "unavailable" and refused["actions"] == []
    assert service.installed._read() == original
    assert (backup / "SKILL.md").read_text() == "replaced while the provider was disabled"


@pytest.mark.parametrize("damage", ["skill_md_deleted", "folder_emptied", "over_ten_megabytes"])
def test_installed_edited_tree_that_is_no_longer_a_package_offers_only_uninstall(catalog, damage):
    """An edited tree the package check refuses stays managed, but update cannot be reviewed."""
    provider, service, _rows, target, _closed = catalog
    original = service.installed._read()
    if damage == "skill_md_deleted":
        (target / "SKILL.md").unlink()
    elif damage == "folder_emptied":
        for path in sorted(target.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            else:
                path.rmdir()
    else:
        (target / "huge.bin").write_bytes(b"\0" * (11 * 1024 * 1024))
    row = provider.installed(request())["data"]["items"][0]
    assert row["managed_state"] == "installed"
    assert row["actions"] == ["uninstall"]
    assert row["installed_version"] == "2"
    assert service.installed._read() == original


def test_installed_refuses_inner_symlinks_and_file_replacement_instead_of_removed(catalog):
    provider, _service, _rows, target, _closed = catalog
    original = target / "SKILL.md"
    original.unlink()
    original.symlink_to(target.parent / "outside")
    row = provider.installed(request())["data"]["items"][0]
    assert row["managed_state"] == "unavailable" and row["actions"] == []
    backup = target.with_name("backup")
    target.rename(backup)
    target.write_text("a regular file is not absence")
    row = provider.installed(request())["data"]["items"][0]
    assert row["managed_state"] == "unavailable" and row["actions"] == []


def test_inspect_uses_exact_downloaded_bytes_but_never_creates_install_receipt(catalog):
    from test_install_review import Client

    provider, service, _rows, target, _closed = catalog
    client = Client()
    service.client = client
    service.skill_detail = lambda _id: {
        "skill": {"id": "skill-1", "slug": "managed-skill"},
        "latest_version_detail": {"version": {"version": 2}},
    }
    original = service.installed._read()
    preview = provider.inspect(request(id="skill-1", version="1"))
    assert preview["ok"]
    data = preview["data"]
    assert data["entry"]["provider"]["version"] == "1"
    expected = next(body.decode() for path, _mode, body in client.files if path == "SKILL.md")
    assert data["skill_md"] == expected
    assert data["preview_complete"] is True
    assert {row["path"]: row["size"] for row in data["files"]} == {
        path: len(body) for path, _mode, body in client.files
    }
    assert ("version", "skill-1", 1) in client.calls
    assert service.installed._read() == original and target.is_dir()


def test_inspect_without_a_version_previews_the_one_the_team_recommends(catalog):
    from test_install_review import Client

    provider, service, _rows, _target, _closed = catalog
    client = Client()
    service.client = client
    service.skill_detail = lambda _id: {
        "skill": {"id": "skill-1", "slug": "managed-skill",
                  "recommendation": {"version": 1, "source": "admin_approval"}},
        "latest_version_detail": {"version": {"version": 2}},
    }
    preview = provider.inspect(request(id="skill-1"))
    assert preview["ok"] and preview["data"]["entry"]["provider"]["version"] == "1"
    assert ("version", "skill-1", 1) in client.calls


@pytest.mark.parametrize("status, actions", [
    ({"state": "installed", "installed_version": 2, "latest_version": 2}, ["uninstall"]),
    ({"state": "installed", "installed_version": 2, "latest_version": 3}, ["update", "uninstall"]),
    ({"state": "installed", "installed_version": 2, "latest_version": None},
     ["update", "uninstall"]),
    ({"state": "installed", "installed_version": None, "latest_version": 2},
     ["update", "uninstall"]),
    ({"state": "not_installed"}, ["install"]),
    ({"state": "removed", "installed_version": 1, "latest_version": 1}, ["install"]),
    ({"state": "unmanaged_local"}, []),
    ({"state": "unavailable"}, []),
])
def test_entry_offers_update_only_when_a_newer_version_is_known(catalog, status, actions):
    provider, _service, rows, _target, _closed = catalog
    entry = provider.entry({**rows[0], "installation_status": status})
    assert entry["provider"]["managed_state"] == status["state"]
    assert entry["provider"]["actions"] == actions


def test_uninstalled_skill_is_searchable_and_offered_install_again(catalog):
    from hermes_wisdom_plugin.catalog_status import CatalogInstallationStatus
    from hermes_wisdom_plugin.uninstall_review import UninstallReceipts, UninstallReviewer

    provider, service, rows, _target, _closed = catalog
    store, owner = service.installed, service.native_owner()

    def status(skill_id, slug, latest):  # The runtime builds one per discovery read.
        reader = CatalogInstallationStatus(store, owner, service.profile[1])
        reader._find_skill_dir = lambda _slug: None
        return reader.for_skill(skill_id, slug, latest)

    service.search_skills = lambda _query: [{
        **rows[0], "id": "skill-1", "slug": "managed-skill",
        "installation_status": status("skill-1", "managed-skill", 2),
    }]
    installed = provider.search(request(query=""))["data"]["items"][0]["provider"]
    assert installed["managed_state"] == "installed" and installed["actions"] == ["uninstall"]
    assert provider.installed(request())["data"]["items"][0]["actions"] == ["update", "uninstall"]

    reviewer = UninstallReviewer(
        store, UninstallReceipts(store, lambda: dict(owner)), provider.host, lambda: dict(owner),
    )
    assert service.executor.uninstall_reviewed(reviewer.plan("skill-1")["receipt"])["uninstalled"]

    after = provider.search(request(query=""))["data"]["items"][0]["provider"]
    assert after["managed_state"] == "not_installed" and after["actions"] == ["install"]
    assert provider.installed(request())["data"]["items"] == []


@pytest.mark.parametrize("changes", [
    {"limit": True}, {"limit": 101}, {"query": None}, {"cursor": "unknown"},
    {"extra": "unknown"}, {"context": {**CONTEXT, "plugin_key": "another-plugin"}},
])
def test_malformed_requests_refuse_without_discovery(catalog, changes):
    provider, service, _rows, _target, _closed = catalog
    service.search_skills = lambda _query: pytest.fail("malformed request reached discovery")
    assert provider.search({**request(), **changes})["error"]["code"] == "invalid_request"
