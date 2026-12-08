"""Team update discovery delegates to the authoritative existing checker, not reviews."""
# pylint: disable=missing-function-docstring,protected-access,import-outside-toplevel
# pylint: disable=redefined-outer-name,unused-import,duplicate-code,missing-class-docstring
from contextlib import contextmanager

import pytest
from test_update_execution import executor as update_executor
from test_skill_catalog import request
from hermes_wisdom_plugin.catalog_provider import CatalogProvider
from hermes_wisdom_plugin.update_review import UpdateReviewer
from hermes_wisdom_plugin.errors import WisdomUnavailable


@pytest.mark.parametrize("state,expected", [("current", "current"),
    ("update_available", "update_available"), ("removed", "removed"),
    ("unverifiable", "unavailable"), ("taken_down", "blocked"), ("archived", "blocked")])
def test_check_maps_authoritative_status_without_preparing_a_review(
    update_executor, state, expected,
):
    executor, store, _client, _receipts, _plan, _target, owner = update_executor
    calls = []
    class Service:
        installed = store
        def native_owner(self):
            return dict(owner)
        def check_installed_update(self, skill_id):
            calls.append(skill_id)
            return {"state": state, "installed_version": 1, "latest_version": 2}
    @contextmanager
    def services():
        yield Service()
    provider = CatalogProvider(services, "collective-wisdom", executor.host)
    result = provider.check(request(ids=["skill-1"], cursor=None))
    assert result["ok"], result
    assert result["data"] == {"items": [{"identifier": provider.source + ":skill-1",
        "installed_version": "1", "latest_version": "2", "state": expected,
        "installation_revision": provider.installation(store.installation("skill-1"), owner)[
            "installation_revision"]}], "next_cursor": None}
    assert calls == ["skill-1"]
    assert not store.pending_operations()


def test_check_uses_real_existing_checker(update_executor):
    from types import SimpleNamespace
    executor, store, client, receipts, _plan, _target, owner = update_executor
    checker = UpdateReviewer(client, store, receipts, executor.host, lambda: dict(owner))
    service = SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              check_installed_update=checker.check)
    @contextmanager
    def services():
        yield service
    provider = CatalogProvider(services, "collective-wisdom", executor.host)
    result = provider.check(request(ids=["skill-1"]))
    assert result["ok"] and result["data"]["items"][0]["state"] == "update_available"
    assert result["data"]["items"][0]["latest_version"] == "2"
    assert not client.record_calls and not store.pending_operations()


def test_check_reports_an_edited_tree_against_the_gateway_like_an_unedited_one(update_executor):
    from types import SimpleNamespace
    executor, store, client, receipts, _plan, target, owner = update_executor
    checker = UpdateReviewer(client, store, receipts, executor.host, lambda: dict(owner))
    service = SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              check_installed_update=checker.check)
    @contextmanager
    def services():
        yield service
    provider = CatalogProvider(services, "collective-wisdom", executor.host)
    (target / "SKILL.md").write_text("# locally refined\n")
    result = provider.check(request(ids=["skill-1"]))
    assert result["ok"], result
    assert result["data"]["items"][0]["state"] == "update_available"
    assert result["data"]["items"][0]["latest_version"] == "2"
    assert (target / "SKILL.md").read_text() == "# locally refined\n"
    assert not client.record_calls and not store.pending_operations()


def _second_installed_tree(store, target, owner):
    """A second active record beside skill-1, with its own tree."""
    from test_update_execution import V1, _hash
    second = target.with_name("second-skill")
    second.mkdir()
    (second / "SKILL.md").write_bytes(V1)
    store.record_install({
        "skill_id": "skill-2", "org_id": owner["organization_id"], "slug": "second-skill",
        "version": 1, "content_hash": "sha256:second", "baseline": {"SKILL.md": _hash(V1)},
        "target_path": str(second), "update_mode": "MANUAL", "state": "active", "owner": owner,
    })
    return second


def _damage(tree, damage):
    if damage == "skill_md_deleted":
        (tree / "SKILL.md").unlink()
    else:
        (tree / "huge.bin").write_bytes(b"\0" * (11 * 1024 * 1024))


@pytest.mark.parametrize("damage", ["skill_md_deleted", "over_ten_megabytes"])
def test_check_isolates_an_unreviewable_edited_tree_from_the_other_skills(update_executor, damage):
    """One damaged edited tree answers unavailable; every other skill keeps its real state."""
    from types import SimpleNamespace
    executor, store, client, receipts, _plan, target, owner = update_executor
    _damage(_second_installed_tree(store, target, owner), damage)
    checked = []
    checker = UpdateReviewer(client, store, receipts, executor.host, lambda: dict(owner))
    @contextmanager
    def services():
        yield SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              check_installed_update=lambda skill_id: (checked.append(skill_id),
                                                             checker.check(skill_id))[1])
    for ids in ([], ["skill-1", "skill-2"], ["skill-2", "skill-1"]):
        result = CatalogProvider(services, "collective-wisdom", executor.host).check(
            request(ids=ids))
        assert result["ok"], (ids, result)
        assert {row["identifier"].rsplit(":", 1)[1]: (row["state"], row["latest_version"])
                for row in result["data"]["items"]} == {
                    "skill-1": ("update_available", "2"), "skill-2": ("unavailable", None)}
    # The listing already said the damaged tree has no update: the checker is never asked.
    assert checked == ["skill-1"] * 3
    assert not client.record_calls and not store.pending_operations()


def test_check_maps_a_package_refusal_from_the_checker_to_that_item_only(update_executor):
    """A refusal raised while checking one skill never fails the whole batch."""
    from hermes_wisdom_plugin.package import PackagePolicyError
    executor, store, _client, _receipts, _plan, target, owner = update_executor
    _second_installed_tree(store, target, owner)
    calls = []
    class Service:
        installed = store
        def native_owner(self):
            return dict(owner)
        def check_installed_update(self, skill_id):
            calls.append(skill_id)
            if skill_id == "skill-2":
                raise PackagePolicyError("skill root must be a regular directory")
            return {"state": "current", "installed_version": 1, "latest_version": 1}
    @contextmanager
    def services():
        yield Service()
    result = CatalogProvider(services, "collective-wisdom", executor.host).check(request(ids=[]))
    assert result["ok"], result
    assert [(row["state"], row["latest_version"]) for row in result["data"]["items"]] == [
        ("current", "1"), ("unavailable", None)]
    assert calls == ["skill-1", "skill-2"]


@pytest.mark.parametrize("ids", [["unowned-id"], ["skill-1", "skill-1"], [None], "skill-1"])
def test_check_rejects_unowned_or_malformed_ids_without_remote_read(update_executor, ids):
    from types import SimpleNamespace
    executor, store, _client, _receipts, _plan, _target, owner = update_executor
    service = SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              check_installed_update=lambda *_a: pytest.fail("remote read"))
    @contextmanager
    def services():
        yield service
    result = CatalogProvider(services, "collective-wisdom", executor.host).check(request(ids=ids))
    assert result["ok"] is False
