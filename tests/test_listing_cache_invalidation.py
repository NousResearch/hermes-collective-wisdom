"""Every Gateway write made by this process invalidates the shared listing cache.

The cache holds unfiltered Gateway listing rows, so the only events that can make it
stale from inside this process are this process's own writes to the Gateway: install
and update (``record_install``), uninstall (``deactivate_install``), publication
(``submit_draft`` / ``publish``) and enrollment (``register_identity``). The contract
is pinned at the wire boundary of the real client, so every caller is covered.
"""

# pylint: disable=missing-function-docstring,too-few-public-methods

from __future__ import annotations

import pytest
import requests

from test_client import Response, Session
from hermes_wisdom_plugin import listing_cache
from hermes_wisdom_plugin.client import WisdomClient, WisdomGatewayCredentials
from hermes_wisdom_plugin.errors import WisdomUnavailable


def _credentials() -> WisdomGatewayCredentials:
    return WisdomGatewayCredentials("https://gateway.example", "token", "org-1")


def _client(response=None, *, error: Exception | None = None) -> WisdomClient:
    return WisdomClient(
        _credentials, "org-1", session=Session(response, request_error=error),
        install_credential_provider=_credentials,
        publish_credential_provider=_credentials,
    )


def _prime():
    calls = []
    listing_cache.SHARED.fetch(
        ("binding",), lambda: calls.append(True) or [{"id": "x"}], max_age=60,
    )
    assert calls == [True]
    return calls


def _still_cached(calls) -> bool:
    listing_cache.SHARED.fetch(("binding",), lambda: calls.append(True) or [], max_age=60)
    return calls == [True]


HASH = "sha256:" + "1" * 64


def _draft_body():
    return {
        "id": "draft-1", "supersedesDraftId": None, "orgId": "org-1", "ownerUserId": "user-1",
        "slug": "reviewed-skill", "draftCommit": HASH, "contentHash": HASH,
        "authorDescription": "Description.", "authorDescriptionHash": HASH, "state": "ready",
        "packageManifestHash": HASH, "packageManifestSchemaVersion": 1, "systemSpec": None,
        "scan": {"verdict": "pass"}, "scanVerdict": "pass", "security_check": {"status": "pass"},
        "professionalism_check": None, "explanation": "Does a thing.", "updatedAt": "revision-1",
    }


@pytest.mark.parametrize(
    ("label", "operation", "response"),
    [
        (
            "install/update",
            lambda c: c.record_install(skill_id="skill-1", installation_id="install-1",
                                       version=2, takedown_generation=0, update_mode="MANUAL"),
            {"installed_version": 2, "effective_update_mode": "MANUAL"},
        ),
        (
            "uninstall",
            lambda c: c.deactivate_install("install-1", "skill-1"),
            {"installation_id": "install-1", "skill_id": "skill-1", "state": "inactive"},
        ),
        (
            "enrollment",
            lambda c: c.register_identity("install-1"),
            {"installation_id": "install-1", "state": "active"},
        ),
        (
            "publish",
            lambda c: c.publish("draft-1", content_hash=HASH, base_commit=None),
            {"state": "published", "proposal_id": 1},
        ),
        (
            "submit draft",
            lambda c: c.submit_draft(slug="reviewed-skill", commit=HASH, content_hash=HASH,
                                     description="Description.", description_hash=HASH,
                                     manifest_hash=HASH),
            {"draft": _draft_body()},
        ),
    ],
)
def test_each_gateway_write_clears_the_shared_listing_cache(label, operation, response):
    calls = _prime()

    operation(_client(Response(200, response)))

    assert not _still_cached(calls), label


def test_reads_leave_the_shared_listing_cache_in_place():
    calls = _prime()
    client = _client(Response(200, {"skills": [], "next_cursor": None}))

    client.list_skills(q="incident")
    client.session.response = Response(200, {"skill": {}, "versions": []})
    client.skill("skill-1")
    client.session.response = Response(200, {"installations": []})
    client.installations("install-1")

    assert _still_cached(calls)
    assert [call[0] for call in client.session.calls] == ["GET", "GET", "GET"]


def test_a_write_that_times_out_still_clears_the_cache():
    """A lost acknowledgement may have landed on the Gateway; the listing must be re-read."""
    calls = _prime()
    client = _client(error=requests.Timeout("late"))

    with pytest.raises(WisdomUnavailable):
        client.record_install(skill_id="skill-1", installation_id="install-1",
                              version=2, takedown_generation=0, update_mode=None)

    assert not _still_cached(calls)
