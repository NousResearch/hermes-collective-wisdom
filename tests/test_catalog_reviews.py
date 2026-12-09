"""Exact generic review authority wrapping Wisdom's real native receipts."""
# pylint: disable=missing-function-docstring,import-outside-toplevel,protected-access
# pylint: disable=duplicate-code,redefined-outer-name,too-few-public-methods,too-many-locals

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from installed_test_support import installed_store
from test_install_review import Client, Host
from test_skill_catalog import request

from hermes_wisdom_plugin.install_receipts import InstallReceipts
from hermes_wisdom_plugin.install_review import InstallReviewer


@pytest.fixture
def reviews(tmp_path):
    from hermes_wisdom_plugin.catalog_provider import CatalogProvider
    from hermes_wisdom_plugin.install_execution import InstallExecutor

    owner = {"profile_name": "default", "profile_home": str(tmp_path), "account_id": "account-1",
             "organization_id": "org-1", "base_url": "https://gateway.example",
             "installation_id": "install-1"}
    store = installed_store(tmp_path / "state")
    client, host = Client(), Host(tmp_path)
    receipt = InstallReceipts(store, lambda: dict(owner))
    reviewer = InstallReviewer(client, store, receipt, host, lambda: dict(owner))
    executor = InstallExecutor(client, store, receipt, reviewer, host, lambda: dict(owner))
    service = SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              _installation_services=lambda: (reviewer, executor))

    @contextmanager
    def services():
        yield service

    clock = [1000.0]
    adapter = CatalogProvider(services, "collective-wisdom", host, clock=lambda: clock[0])
    return adapter, service, reviewer, host, client, clock


def test_exact_findings_are_stable_and_bound_to_saved_native_plan(reviews):
    adapter, service, reviewer, host, _client, _clock = reviews
    host.scan_allowed = False
    host.findings = [{"severity": "high", "category": "network", "file": "SKILL.md",
                      "line": 4, "description": "Uses a credential to call the requested API"}]
    review = adapter.review(request(action="install", id="skill-1", version="1"))["data"]
    assert review["confirmable"] and review["scan"]["policy"] == "acknowledge"
    assert len(review["acknowledgements_required"]) == 1
    finding = review["scan"]["findings"][0]
    assert finding["description"] == host.findings[0]["description"]
    assert finding["id"] == review["acknowledgements_required"][0]
    record = adapter.record(service, review["review_token"])
    assert record["plan_digest"]
    assert (reviewer.receipts.load(record["native_receipt_id"])
        ["policy"]["warning_acceptance"]["accepted"])
    assert not service.installed.pending_operations()
    for acknowledgements in ([], [finding["id"], finding["id"]], ["wrong"]):
        result = adapter.authorize(service, record, acknowledgements)
        assert result["error"]["code"] == "acknowledgement_required"
    assert adapter.authorize(service, record, [finding["id"]]) is None


def test_generic_review_has_fifteen_minute_expiry_and_owner_binding(reviews):
    adapter, service, _reviewer, _host, _client, clock = reviews
    review = adapter.review(request(action="install", id="skill-1", version="1"))["data"]
    assert review["expires_at_ms"] == 1900000
    clock[0] = 1900
    result = adapter.confirm(_confirmation(review))
    assert result["error"]["code"] == "review_expired"
    original = service.native_owner()
    service.native_owner = lambda: {**original, "account_id": "another-user"}
    result = adapter.confirm(_confirmation(review))
    assert result["error"]["code"] == "sign_in_required"


def test_changed_native_receipt_cannot_reuse_generic_acknowledgement(reviews):
    adapter, service, _reviewer, _host, _client, _clock = reviews
    review = adapter.review(request(action="install", id="skill-1", version="1"))["data"]
    record = adapter.record(service, review["review_token"])
    state = service.installed._read()
    key = "install_receipt:" + record["native_receipt_id"]
    state["reviews"][key]["plan"]["files"][0]["hash"] = "changed"
    service.installed.state.set("installed-core", state)
    result = adapter.authorize(service, record, [])
    assert result["error"]["code"] == "review_changed"


def test_findings_and_file_plan_match_frozen_wire_shape(reviews):
    import json
    from pathlib import Path

    adapter, _service, _reviewer, _host, _client, _clock = reviews
    review = adapter.review(request(action="install", id="skill-1", version="1"))["data"]
    payload = Path(__file__).parent / "fixtures/catalog-review-install.json"
    frozen = json.loads(payload.read_text(encoding="utf-8"))
    assert set(review) == set(frozen)
    assert all(set(row) == set(frozen["files"][0]) for row in review["files"])
    assert set(review["scan"]) == set(frozen["scan"])
    assert review["target_relative_path"].startswith("_wisdom/")


def _confirmation(review, *, acknowledgements=None, **_kwargs):
    return request(action=review['action'], id='skill-1', review_token=review['review_token'],
                   acknowledgements=[] if acknowledgements is None else acknowledgements)


def test_confirm_install_and_expired_replay_use_one_operation(reviews):
    adapter, service, _reviewer, _host, client, clock = reviews
    client.record_install = lambda **_values: SimpleNamespace(effective_update_mode="MANUAL")
    review = adapter.review(request(action="install", id="skill-1", version="1"))["data"]
    result = adapter.confirm(_confirmation(review))
    assert result["ok"], result
    operation = result["data"]
    assert operation["state"] == "completed" and operation["outcome"] == "installed"
    clock[0] += 10000
    assert adapter.confirm(_confirmation(review, admission=False))["data"] == operation
    assert len(service.installed._read()["operations"]) == 1


def test_confirm_rejects_acknowledgement_drift_before_mutation(reviews):
    adapter, service, _reviewer, host, _client, _clock = reviews
    host.scan_allowed = False
    review = adapter.review(request(action="install", id="skill-1", version="1"))["data"]
    result = adapter.confirm(_confirmation(review))
    assert result["error"]["code"] == "acknowledgement_required"
    assert not service.installed.pending_operations()


@pytest.mark.parametrize("values", [
    {"action": None}, {"acknowledgements": None}, {"acknowledgements": [True]},
])
def test_confirm_shape_rejected_before_opening_services(reviews, values):
    adapter, _service, _reviewer, _host, _client, _clock = reviews
    review = adapter.review(request(action="install", id="skill-1", version="1"))["data"]
    message = _confirmation(review)
    message.update(values)

    def forbidden():
        pytest.fail("invalid request opened scoped service")

    adapter.services = forbidden
    assert adapter.confirm(message)["error"]["code"] == "invalid_request"


@pytest.mark.parametrize("version", ["1" * 65, True, "0", "01", "", 1])
def test_review_version_rejected_before_opening_services(reviews, version):
    adapter, _service, _reviewer, _host, _client, _clock = reviews

    def forbidden():
        pytest.fail("invalid version opened scoped service")

    adapter.services = forbidden
    assert adapter.review(request(action="install", id="skill-1", version=version))[
        "error"]["code"] == "invalid_request"


def test_changed_managed_bytes_map_to_safe_review_changed(reviews):
    from hermes_wisdom_plugin.package import PackagePolicyError
    from hermes_wisdom_plugin.errors import WisdomConflict

    adapter, _service, reviewer, _host, _client, _clock = reviews
    for error in (PackagePolicyError("sensitive private path"), WisdomConflict("private state")):
        def changed(*_a, failure=error, **_kw):
            raise failure
        reviewer.plan = changed
        response = adapter.review(request(action="install", id="skill-1", version="1"))
        assert response["error"]["code"] == "review_changed"
        assert "private" not in response["error"]["message"]




def test_projection_normalizes_host_allow_verdict_to_catalog_safe():
    from pathlib import Path
    from hermes_wisdom_plugin.catalog_reviews import project_review

    review = project_review({
        "owner": {"organization_id": "org"}, "skill_id": "skill", "slug": "skill",
        "version": 1, "content_hash": "hash", "local_scan": {"verdict": "allow"},
    }, "install", "source", SimpleNamespace(skills_root=Path("/skills")),
        review_id="review", token="token", now=1)
    assert review["scan"]["verdict"] == "safe"


def test_sensitive_expansion_is_an_exact_required_finding():
    from hermes_wisdom_plugin.catalog_reviews import findings

    rows = findings({"sensitive_expansion": ["network: api.example"]})
    assert len(rows) == 1 and rows[0]["acknowledgement_required"]
    assert rows[0]["description"] == "network: api.example"


# --- Edited team skills stay managed (bundled and hub skill model) ---------------------------


def _managed_update_bed(tmp_path):
    """A real update reviewer and executor over an installed v1 tree with v2 published."""
    from hermes_wisdom_plugin.catalog_provider import CatalogProvider
    from hermes_wisdom_plugin.contract import org_directory_name
    from hermes_wisdom_plugin.update_execution import UpdateExecutor
    from hermes_wisdom_plugin.update_receipts import UpdateReceipts
    from hermes_wisdom_plugin.update_review import UpdateReviewer
    from review_test_support import _content
    from test_update_execution import OWNER, RealClient, _hash

    owner = {**OWNER, "profile_home": str(tmp_path / "profile")}
    store = installed_store(tmp_path / "state")
    host = Host(tmp_path / "profile")
    client = RealClient()
    target = (host.skills_root / "_wisdom"
              / org_directory_name(owner["organization_id"]) / "managed-skill")
    target.mkdir(parents=True)
    for name, _mode, body in client.files[1]:
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    store.record_install({
        "skill_id": "skill-1", "org_id": owner["organization_id"], "slug": "managed-skill",
        "version": 1, "content_hash": _content(client.files[1]).content_hash,
        "baseline": {name: _hash(body) for name, _mode, body in client.files[1]},
        "target_path": str(target), "update_mode": "MANUAL", "state": "active", "owner": owner,
    })
    receipts = UpdateReceipts(store, lambda: dict(owner))
    reviewer = UpdateReviewer(client, store, receipts, host, lambda: dict(owner))
    executor = UpdateExecutor(client, store, receipts, reviewer, host, lambda: dict(owner))
    service = SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              _update_services=lambda: (reviewer, executor),
                              _installation_services=lambda: (None, executor))

    @contextmanager
    def services():
        yield service

    adapter = CatalogProvider(services, "collective-wisdom", host)
    return adapter, service, host, target, client


def _managed_uninstall_bed(tmp_path):
    """The real install executor over an installed tree, for reviewed removal."""
    from hermes_wisdom_plugin.catalog_provider import CatalogProvider
    from test_uninstall_review import _installed

    executor, store, client, owner, target = _installed(tmp_path)
    service = SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              _installation_services=lambda: (None, executor),
                              _update_services=lambda: (None, executor))

    @contextmanager
    def services():
        yield service

    adapter = CatalogProvider(services, "collective-wisdom", executor.host)
    return adapter, service, executor.host, target, client


def _local_edits(review):
    return [row for row in review["scan"]["findings"] if row["category"] == "local_edits"]


EDITED = b"# Managed v1, refined by me\n"


def test_edited_update_review_requires_one_local_edits_acknowledgement(tmp_path):
    adapter, service, host, target, _client = _managed_update_bed(tmp_path)
    (target / "SKILL.md").write_bytes(EDITED)
    response = adapter.review(request(action="update", id="skill-1", version=None))
    assert response["ok"], response
    review = response["data"]
    assert review["confirmable"] and review["scan"]["policy"] == "acknowledge"
    findings = _local_edits(review)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["severity"] == "info" and finding["acknowledgement_required"] is True
    assert finding["file"] is None and finding["line"] is None
    assert review["acknowledgements_required"] == [finding["id"]]
    text = finding["description"]
    assert "edited locally" in text and "Hermes skill archive" in text
    assert "Hermes can restore it" in text and "version 2 replaces" in text
    assert "separate local skill" not in text and "deletes" not in text
    record = adapter.record(service, review["review_token"])
    plan = adapter.receipts(service, "update").load(record["native_receipt_id"])
    preserved = plan["preservation"]
    assert preserved["action"] == "preserve_unmanaged_copy"
    from pathlib import Path
    folder = Path(preserved["destination"]).relative_to(host.skills_root).as_posix()
    parts = folder.split("/")
    assert parts[:2] == [".archive", "collective-wisdom"] and parts[3] == "managed-skill"
    assert len(parts) == 4 and len(parts[2]) == 32
    assert folder in text
    # The acknowledgement gate is the catalog's, not an inference from the preview choice.
    refused = adapter.confirm(_confirmation(review))
    assert refused["error"]["code"] == "acknowledgement_required"
    assert (target / "SKILL.md").read_bytes() == EDITED
    assert not service.installed.pending_operations()
    assert not (host.skills_root / folder).exists()


def test_edited_update_confirm_keeps_edits_as_a_local_skill_and_installs_the_team_version(
    tmp_path,
):
    adapter, service, host, target, client = _managed_update_bed(tmp_path)
    (target / "SKILL.md").write_bytes(EDITED)
    review = adapter.review(request(action="update", id="skill-1", version=None))["data"]
    finding = _local_edits(review)[0]
    result = adapter.confirm(_confirmation(review, acknowledgements=[finding["id"]]))
    assert result["ok"], result
    assert result["data"]["state"] == "completed" and result["data"]["outcome"] == "updated"
    folder = next(part for part in finding["description"].split()
                  if part.startswith(".archive/collective-wisdom/")).rstrip(".,")
    preserved = host.skills_root / folder
    assert (preserved / "SKILL.md").read_bytes() == EDITED
    assert not (preserved / ".hermes-catalog.json").exists()
    # The archived copy is outside every Hermes skill scan, so the team skill alone
    # carries the name; the plugin's own share discovery skips the archive as well.
    assert ".archive" in preserved.parts
    assert not any(path.name == "SKILL.md" for path in host.skills_root.glob("*/SKILL.md"))
    assert (target / "SKILL.md").read_bytes() == next(
        body for path, _mode, body in client.files[2] if path == "SKILL.md")
    assert service.installed.installation("skill-1")["version"] == 2
    assert len(service.installed._read()["operations"]) == 1


def test_unedited_update_review_has_no_local_edits_finding_and_no_preservation_choice(tmp_path):
    adapter, service, _host, _target, _client = _managed_update_bed(tmp_path)
    review = adapter.review(request(action="update", id="skill-1", version=None))["data"]
    assert review["confirmable"] and review["acknowledgements_required"] == []
    assert _local_edits(review) == [] and review["scan"]["policy"] == "allow"
    record = adapter.record(service, review["review_token"])
    plan = adapter.receipts(service, "update").load(record["native_receipt_id"])
    assert plan["modified"] is False
    assert plan["preservation"] == {"action": "none", "destination": None}
    assert plan["policy"]["accepted_modified_preservation"] is False


def test_edited_uninstall_review_requires_one_local_edits_acknowledgement(tmp_path):
    adapter, service, _host, target, client = _managed_uninstall_bed(tmp_path)
    (target / "SKILL.md").write_bytes(EDITED)
    review = adapter.review(request(action="uninstall", id="skill-1", version=None))["data"]
    assert review["confirmable"] and review["scan"]["policy"] == "acknowledge"
    findings = _local_edits(review)
    assert len(findings) == 1
    finding = findings[0]
    assert finding["severity"] == "info" and finding["acknowledgement_required"] is True
    assert review["acknowledgements_required"] == [finding["id"]]
    assert "edited locally" in finding["description"]
    assert "moves the skill, including your edits, to the Hermes skill archive" in (
        finding["description"])
    assert "deletes" not in finding["description"]
    refused = adapter.confirm(_confirmation(review))
    assert refused["error"]["code"] == "acknowledgement_required"
    assert (target / "SKILL.md").read_bytes() == EDITED
    assert not service.installed.pending_operations() and not client.deactivate_calls
    result = adapter.confirm(_confirmation(review, acknowledgements=[finding["id"]]))
    assert result["ok"], result
    assert result["data"]["outcome"] == "uninstalled" and not target.exists()
    assert len(client.deactivate_calls) == 1


def test_unedited_uninstall_review_is_unchanged(tmp_path):
    adapter, _service, _host, target, _client = _managed_uninstall_bed(tmp_path)
    review = adapter.review(request(action="uninstall", id="skill-1", version=None))["data"]
    assert review["confirmable"] and review["acknowledgements_required"] == []
    assert _local_edits(review) == [] and review["scan"]["policy"] == "allow"
    result = adapter.confirm(_confirmation(review))
    assert result["ok"], result
    assert result["data"]["outcome"] == "uninstalled" and not target.exists()


def test_retained_review_without_local_edits_acknowledgement_cannot_consent_for_the_user(
    tmp_path,
):
    """A generic review saved before this rule must not confirm an edited removal silently."""
    from hermes_wisdom_plugin.catalog_reviews import _PREFIX

    adapter, service, _host, target, _client = _managed_uninstall_bed(tmp_path)
    (target / "SKILL.md").write_bytes(EDITED)
    review = adapter.review(request(action="uninstall", id="skill-1", version=None))["data"]
    state = service.installed._read()
    saved = state["reviews"][_PREFIX + review["review_token"]]
    saved["review"]["acknowledgements_required"] = []
    saved["review"]["scan"]["findings"] = []
    service.installed.state.set("installed-core", state)
    record = adapter.record(service, review["review_token"])
    assert adapter.authorize(service, record, [])["error"]["code"] == "acknowledgement_required"
    refused = adapter.confirm(_confirmation(review))
    assert refused["error"]["code"] == "acknowledgement_required"
    assert (target / "SKILL.md").read_bytes() == EDITED
    assert not service.installed.pending_operations()


def test_retained_update_review_without_local_edits_acknowledgement_cannot_consent_for_the_user(
    tmp_path,
):
    """The recompute rule holds for update too: a tampered saved review never consents."""
    from hermes_wisdom_plugin.catalog_reviews import _PREFIX

    adapter, service, host, target, _client = _managed_update_bed(tmp_path)
    (target / "SKILL.md").write_bytes(EDITED)
    review = adapter.review(request(action="update", id="skill-1", version=None))["data"]
    state = service.installed._read()
    saved = state["reviews"][_PREFIX + review["review_token"]]
    saved["review"]["acknowledgements_required"] = []
    saved["review"]["scan"]["findings"] = []
    service.installed.state.set("installed-core", state)
    record = adapter.record(service, review["review_token"])
    assert adapter.authorize(service, record, [])["error"]["code"] == "acknowledgement_required"
    refused = adapter.confirm(_confirmation(review))
    assert refused["error"]["code"] == "acknowledgement_required"
    assert (target / "SKILL.md").read_bytes() == EDITED
    assert not service.installed.pending_operations()
    assert not (host.skills_root / ".archive").exists()


def test_pending_native_edited_update_resumed_through_the_catalog_needs_the_acknowledgement(
    tmp_path,
):
    """A native journal begun with preservation is re-reviewed, never silently resumed."""
    from pathlib import Path
    from hermes_wisdom_plugin.errors import WisdomAuthError

    adapter, service, host, target, client = _managed_update_bed(tmp_path)
    (target / "SKILL.md").write_bytes(EDITED)
    reviewer, executor = service._update_services()
    native = reviewer.plan("skill-1", preserve_modified=True)
    checks = iter([True, False])  # the journal begins, then the native caller loses authority
    with pytest.raises(WisdomAuthError):
        executor.apply(native["receipt"], may_apply=lambda: next(checks, False))
    pending = service.installed.pending_operations("skill-1")
    assert len(pending) == 1 and pending[0]["payload"]["receipt"] == native["receipt"]
    assert (target / "SKILL.md").read_bytes() == EDITED

    review = adapter.review(request(action="update", id="skill-1", version=None))["data"]
    finding = _local_edits(review)
    assert len(finding) == 1 and review["acknowledgements_required"] == [finding[0]["id"]]
    assert adapter.confirm(_confirmation(review))["error"]["code"] == "acknowledgement_required"
    assert (target / "SKILL.md").read_bytes() == EDITED
    result = adapter.confirm(_confirmation(review, acknowledgements=[finding[0]["id"]]))
    assert result["ok"], result
    assert result["data"]["outcome"] == "updated"
    preserved = Path(native["preservation"]["destination"])
    assert preserved.parent.parent == host.skills_root / ".archive" / "collective-wisdom"
    assert (preserved / "SKILL.md").read_bytes() == EDITED
    assert (target / "SKILL.md").read_bytes() == next(
        body for path, _mode, body in client.files[2] if path == "SKILL.md")
    assert len(service.installed._read()["operations"]) == 1


def test_pending_old_form_journal_names_the_separate_local_skill_not_the_archive(tmp_path):
    """A journal from an earlier version keeps its destination beside the skills, and the
    acknowledged sentence must say so instead of promising an archive and a restore."""
    from hermes_wisdom_plugin.errors import WisdomAuthError

    adapter, service, host, target, client = _managed_update_bed(tmp_path)
    (target / "SKILL.md").write_bytes(EDITED)
    reviewer, executor = service._update_services()
    current = reviewer.plan("skill-1", preserve_modified=True)
    receipts = adapter.receipts(service, "update")
    payload = {key: val for key, val in current.items()
               if key not in {"receipt", "operation", "owner", "created_at", "expires_at"}}
    folder = "managed-skill-local-before-v2-abcdef012345"
    old = receipts.create({**payload, "preservation": {
        "action": "preserve_unmanaged_copy", "destination": str(host.skills_root / folder)}})
    checks = iter([True, False])
    with pytest.raises(WisdomAuthError):
        executor.apply(old["receipt"], may_apply=lambda: next(checks, False))
    pending = service.installed.pending_operations("skill-1")
    assert pending[0]["payload"]["receipt"] == old["receipt"]

    review = adapter.review(request(action="update", id="skill-1", version=None))["data"]
    finding = _local_edits(review)
    assert len(finding) == 1 and review["acknowledgements_required"] == [finding[0]["id"]]
    text = finding[0]["description"]
    assert f"kept as a separate local skill in {folder}" in text
    assert "version 2 replaces the installed copy" in text
    assert "archive" not in text and "restore" not in text
    assert adapter.confirm(_confirmation(review))["error"]["code"] == "acknowledgement_required"
    result = adapter.confirm(_confirmation(review, acknowledgements=[finding[0]["id"]]))
    assert result["ok"], result
    assert result["data"]["outcome"] == "updated"
    assert (host.skills_root / folder / "SKILL.md").read_bytes() == EDITED
    assert not (host.skills_root / ".archive" / "collective-wisdom").exists()
    assert (target / "SKILL.md").read_bytes() == next(
        body for path, _mode, body in client.files[2] if path == "SKILL.md")
