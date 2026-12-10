"""Sharing a local skill through the catalog reuses the exact share pipeline once."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access
# pylint: disable=duplicate-code
from __future__ import annotations

import json
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import pytest
from installed_test_support import installed_store
from test_gateway_advisory_share import FINDINGS, AdvisoryClient
from test_share_command import ShareCli
from test_skill_catalog import request

from hermes_wisdom_plugin import catalog_share
from hermes_wisdom_plugin.catalog_provider import CatalogProvider


class CatalogShareService(ShareCli):
    """The invocation-service surface the provider uses, over real share services."""

    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        self.installed = installed_store(tmp_path / "installed")

    def native_owner(self):
        return dict(self.owner)

    def may_publish(self):
        return True

    def publication_for_receipt(self, receipt):
        return self.publication.state.publication_for_receipt(receipt)

    def publication_status(self, operation_id):
        return self.publication.status(operation_id)

    def draft_publication(self, draft_id):
        operation = self.publication.state.publication_for_draft(draft_id)
        return None if operation is None else self.publication.status(operation["id"])


@pytest.fixture
def sharing(tmp_path):
    service = CatalogShareService(tmp_path)

    @contextmanager
    def services():
        yield service

    clock = [1000.0]
    provider = CatalogProvider(services, "collective-wisdom", service.reviewer.host,
                               clock=lambda: clock[0])
    return provider, service, clock


def _review(provider):
    result = provider.review(request(action="share", id="reviewed-skill", version=None))
    assert result["ok"], result
    return result["data"]


def _confirm(provider, review, acknowledgements=()):
    return provider.confirm(request(action="share", id="reviewed-skill",
                                    review_token=review["review_token"],
                                    acknowledgements=list(acknowledgements)))


def _warn(service, monkeypatch):
    original = service.reviewer.host.scan

    def warning(path):
        return {**original(path), "allowed": False, "findings": [{
            "severity": "medium", "category": "instructions", "file": "SKILL.md",
            "line": 4, "description": "Review this instruction",
        }]}

    monkeypatch.setattr(service.reviewer.host, "scan", warning)


def test_review_binds_the_exact_package_and_confirm_publishes_once(sharing):
    provider, service, _clock = sharing
    review = _review(provider)
    frozen = json.loads((Path(__file__).parent / "fixtures/catalog-review-install.json")
                        .read_text(encoding="utf-8"))
    assert set(review) == set(frozen) and set(review["scan"]) == set(frozen["scan"])
    assert review["action"] == "share" and review["confirmable"]
    assert review["identifier"] == provider.source + ":reviewed-skill"
    assert review["installation_revision"] is None and review["version"] == "1"
    assert review["target_relative_path"] == "reviewed-skill"
    # Hermes titles the share and shows its version: the first line only says how the team gets it.
    assert review["summary"].splitlines()[0] in catalog_share._HANDLING.values()
    assert {row["path"] for row in review["files"]} >= {"SKILL.md", "skill.manifest.json"}
    assert review["scan"]["policy"] == "allow" and review["acknowledgements_required"] == []
    assert review["expires_at_ms"] == 1900000
    assert review["content_digest"].startswith("sha256:")
    assert not service.client.state.calls, "review uploads nothing"

    first = _confirm(provider, review)
    assert first["ok"], first
    operation = first["data"]
    assert (operation["action"], operation["state"], operation["outcome"]) == (
        "share", "completed", "shared")
    assert operation["identifier"] == review["identifier"]
    assert operation["installation_revision"] is None
    assert "Shared with your team as v1." in operation["message"]
    # A retried or lost confirm replays the operation the receipt started.
    assert _confirm(provider, review)["data"] == operation
    # Reviewing the unchanged skill again reports the outcome and offers nothing to confirm.
    again = _review(provider)
    assert not again["confirmable"] and again["review_token"] is None
    assert again["summary"] == "Nothing new to share. Shared with your team as v1."
    assert service.client.state.calls["submit"] == service.client.state.calls["publish"] == 1


def test_scanner_warnings_require_exact_acknowledgement_before_upload(sharing, monkeypatch):
    provider, service, _clock = sharing
    _warn(service, monkeypatch)
    review = _review(provider)
    assert review["scan"]["policy"] == "acknowledge" and review["confirmable"]
    [finding] = review["scan"]["findings"]
    assert review["acknowledgements_required"] == [finding["id"]]
    for acknowledgements in ([], ["finding-other"]):
        refused = _confirm(provider, review, acknowledgements)
        assert refused["error"]["code"] == "acknowledgement_required"
    assert not service.client.state.calls
    assert _confirm(provider, review, [finding["id"]])["data"]["outcome"] == "shared"


def test_changed_source_or_expired_review_publishes_nothing(sharing):
    provider, service, clock = sharing
    review = _review(provider)
    (service.source / "SKILL.md").write_text("---\nname: reviewed-skill\n---\nChanged\n")
    assert _confirm(provider, review)["error"]["code"] == "review_changed"
    clock[0] = 1900
    assert _confirm(provider, review)["error"]["code"] == "review_expired"
    assert not service.client.state.calls


def test_lost_publish_acknowledgement_is_unknown_and_never_resent(sharing):
    provider, service, _clock = sharing
    service.client.state.fail_after_effect.add("publish")
    review = _review(provider)
    for _attempt in range(2):
        operation = _confirm(provider, review)["data"]
        assert operation["state"] == "unknown" and operation["outcome"] is None
        assert "nothing will be resent" in operation["message"]
    again = _review(provider)
    assert not again["confirmable"] and again["review_token"] is None
    assert "nothing will be resent" in again["summary"]
    assert service.client.state.calls["publish"] == 1


def test_already_shared_or_blocked_skill_has_no_confirmable_review(sharing, monkeypatch):
    provider, service, _clock = sharing
    prepared = service.suggest("reviewed-skill")
    service.detail = {"skill": {"state": "active", "created_by_user_id": "member-1"},
                      "latest_version_detail": {"version": {
                          "version": 3, "content_hash": prepared["hashes"]["content"],
                          "author_description_hash": prepared["hashes"]["author_description"],
                          "package_manifest_hash": prepared["hashes"]["package_manifest"]}}}
    shared = _review(provider)
    assert not shared["confirmable"] and shared["version"] == "3"
    assert "v3 already matches" in shared["summary"]
    service.detail = None
    (service.source / "token.txt").write_text("ghp_" + "a" * 36 + "\n")
    monkeypatch.setattr(service.reviewer.host, "scan", lambda _path: {
        "available": True, "allowed": True, "verdict": "safe", "summary": "clean",
        "findings": []})
    blocked = _review(provider)
    assert not blocked["confirmable"] and blocked["scan"]["policy"] == "block"
    assert any(row["id"] == "local-live_credentials" for row in blocked["scan"]["findings"])
    assert not service.installed._read()["reviews"], "no authority is retained"


def test_gateway_advisory_is_pending_then_finished_by_acknowledging_review(sharing):
    provider, service, _clock = sharing
    service.client = service.publication.client = AdvisoryClient(service.owner)
    service.client.state.scan_verdict = "advisory"
    first = _confirm(provider, _review(provider))["data"]
    assert first["state"] == "pending" and first["outcome"] is None
    assert "Review the share again" in first["message"]

    resumed = _review(provider)
    assert resumed["confirmable"] and resumed["scan"]["policy"] == "acknowledge"
    assert resumed["summary"].startswith("Finish sharing reviewed-skill as version 1.")
    gateway = [row for row in resumed["scan"]["findings"] if row["id"].startswith("gateway-")]
    assert [row["description"] for row in gateway] == [row["detail"] for row in FINDINGS]
    assert sorted(resumed["acknowledgements_required"]) == sorted(row["id"] for row in gateway)
    finished = _confirm(provider, resumed, resumed["acknowledgements_required"])["data"]
    assert finished["outcome"] == "shared" and finished["operation_id"] == first["operation_id"]
    assert service.client.state.calls == Counter(
        upload=1, submit=1, approve=1, head=1, publish=1)


def test_share_requests_take_no_version_or_admission(sharing):
    provider, _service, _clock = sharing
    with_version = provider.review(request(action="share", id="reviewed-skill", version="2"))
    assert with_version["error"]["code"] == "invalid_request"
    review = _review(provider)
    admitted = provider.confirm(request(action="share", id="reviewed-skill",
                                        review_token=review["review_token"],
                                        acknowledgements=[], admission=None))
    assert admitted["error"]["code"] == "invalid_request"
    other = provider.confirm(request(action="install", id="reviewed-skill",
                                     review_token=review["review_token"], acknowledgements=[],
                                     admission=None))
    assert other["error"]["code"] == "invalid_request"


def test_account_without_share_authority_gets_no_confirmable_review(sharing):
    provider, service, _clock = sharing
    service.may_publish = lambda: False
    review = _review(provider)
    assert not review["confirmable"] and review["scan"]["policy"] == "block"
    assert review["scan"]["findings"][0]["category"] == "permission"
    assert not service.publication.state._load()["drafts"], "nothing is prepared"
