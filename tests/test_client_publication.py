"""Pinned Gateway publication wire tests."""
# pylint: disable=cyclic-import,duplicate-code,missing-function-docstring

from test_client import Response, Session

import pytest

from hermes_wisdom_plugin.client import WisdomClient, WisdomGatewayCredentials
from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomError, WisdomValidationError
from hermes_wisdom_plugin.wire import ObjectSet


def credentials(scope_calls, scope):
    def provider():
        scope_calls.append(scope)
        return WisdomGatewayCredentials("https://gateway.example", "token", "org-1")
    return provider


def policy_body(mode="open"):
    return {
        "org_id": "org-1",
        "usage_evidence_window_days": 30,
        "min_aggregate_invocations": 5,
        "consecutive_day_usage_counts": True,
        "repeated_edits_count": True,
        "max_recommendations_per_user_per_week": 1,
        "publication_mode": mode,
        "install_popularity_threshold": 2,
        "notification_defaults": {
            "skill_ready_to_share": True,
            "teammate_published": True,
            "update_available": True,
        },
        "manager_review_email_cadence": "immediate",
        "not_now_suppression_days": 7,
        "version": 3,
        "updated_by_user_id": "manager",
    }


def draft_body(state="ready"):
    return {
        "id": "draft-1",
        "supersedesDraftId": None,
        "orgId": "org-1",
        "ownerUserId": "user-1",
        "slug": "reviewed-skill",
        "draftCommit": "sha256:" + "1" * 64,
        "contentHash": "sha256:" + "2" * 64,
        "authorDescription": "Description.",
        "authorDescriptionHash": "sha256:" + "3" * 64,
        "state": state,
        "packageManifestHash": "sha256:" + "4" * 64,
        "packageManifestSchemaVersion": 1,
        "systemSpec": None,
        "scan": {"verdict": "pass"},
        "scanVerdict": "pass",
        "security_check": {"status": "pass"},
        "professionalism_check": None,
        "explanation": "Does a thing.",
        "updatedAt": "revision-1",
    }


def test_publication_calls_use_pinned_paths_shapes_and_publish_scope():
    calls = []
    session = Session(Response(200, policy_body()))
    value = WisdomClient(
        credentials(calls, "read"),
        "org-1",
        session=session,
        publish_credential_provider=credentials(calls, "publish"),
    )

    assert value.agent_led_policy().publication_mode == "open"
    session.response = Response(201, {"draft": draft_body()})
    draft = value.submit_draft(
        slug="reviewed-skill",
        commit="sha256:" + "1" * 64,
        content_hash="sha256:" + "2" * 64,
        description="Description.",
        description_hash="sha256:" + "3" * 64,
        manifest_hash="sha256:" + "4" * 64,
    )
    assert draft.id == "draft-1"
    session.response = Response(200, {"drafts": [draft_body()]})
    assert value.list_drafts()[0].id == "draft-1"
    session.response = Response(200, {"draft": draft_body(), "effective_policy": {}})
    assert value.draft("draft-1").draft.orgId == "org-1"
    session.response = Response(200, {"draft": draft_body("owner_approved")})
    value.approve(
        "draft-1",
        content_hash="sha256:" + "2" * 64,
        description_hash="sha256:" + "3" * 64,
        manifest_hash="sha256:" + "4" * 64,
    )
    session.response = Response(200, {"state": "published", "proposal_id": 1})
    value.publish(
        "draft-1", content_hash="sha256:" + "2" * 64,
        base_commit="sha256:" + "9" * 64,
    )
    session.response = Response(200, {"state": "declined"})
    value.decline("draft-1")

    assert calls == ["read", "publish", "publish", "publish", "publish", "publish", "publish"]
    assert [call[1] for call in session.calls] == [
        "https://gateway.example/v1/sync/wisdom/agent-led/policy",
        "https://gateway.example/v1/sync/wisdom/drafts",
        "https://gateway.example/v1/sync/wisdom/drafts",
        "https://gateway.example/v1/sync/wisdom/drafts/draft-1",
        "https://gateway.example/v1/sync/wisdom/drafts/draft-1/approve",
        "https://gateway.example/v1/sync/wisdom/drafts/draft-1/publish",
        "https://gateway.example/v1/sync/wisdom/drafts/draft-1/decline",
    ]
    assert "publication_mode" not in session.calls[-2][2]["json"]
    assert session.calls[-2][2]["json"]["base_commit"] == "sha256:" + "9" * 64
    assert [call[2]["timeout"] for call in session.calls] == [
        30, (30, 120), 30, 30, 30, (30, 120), 30,
    ]


@pytest.mark.parametrize("timeout, package_timeout", [(10, 120), (180, 180)])
def test_revision_uses_gateway_idempotent_successor_contract(timeout, package_timeout):
    calls = []
    successor = draft_body()
    successor["id"] = "draft-2"
    successor["supersedesDraftId"] = "draft-1"
    session = Session(Response(201, {"draft": successor}))
    value = WisdomClient(
        credentials(calls, "read"), "org-1", session=session, timeout=timeout,
        publish_credential_provider=credentials(calls, "publish"),
    )

    revised = value.revise_draft(
        "draft-1",
        commit="sha256:" + "1" * 64,
        content_hash="sha256:" + "2" * 64,
        description="Description.",
        description_hash="sha256:" + "3" * 64,
        manifest_hash="sha256:" + "4" * 64,
        professionalism_review={"status": "pass"},
        expected_content_hash="sha256:" + "2" * 64,
        expected_description_hash="sha256:" + "3" * 64,
        expected_manifest_hash="sha256:" + "4" * 64,
    )

    assert revised.supersedesDraftId == "draft-1"
    assert calls == ["publish"]
    assert session.calls == [(
        "POST", "https://gateway.example/v1/sync/wisdom/drafts/draft-1/revise",
        {
            "headers": session.calls[0][2]["headers"],
            "params": None,
            "timeout": (timeout, package_timeout),
            "stream": True,
            "allow_redirects": False,
            "json": {
                "draft_commit": "sha256:" + "1" * 64,
                "content_hash": "sha256:" + "2" * 64,
                "author_description": "Description.",
                "professionalism_review": {"status": "pass"},
                "expected_content_hash": "sha256:" + "2" * 64,
                "expected_author_description_hash": "sha256:" + "3" * 64,
                "expected_package_manifest_hash": "sha256:" + "4" * 64,
            },
        },
    )]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"refs": []}, None),
        ({"refs": [{
            "name": "refs/org/org-1/HEAD", "hash": "sha256:" + "a" * 64,
        }]}, "sha256:" + "a" * 64),
    ],
)
def test_authoritative_org_head_uses_publish_scope_and_exact_ref(body, expected):
    calls = []
    session = Session(Response(200, body))
    value = WisdomClient(
        credentials(calls, "read"), "org-1", session=session,
        publish_credential_provider=credentials(calls, "publish"),
    )

    assert value.organization_head() == expected
    assert calls == ["publish"]
    assert session.calls[0][1] == "https://gateway.example/v1/sync/org/refs"


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"refs": None},
        {"refs": [{"name": "refs/org/org-1/HEAD", "hash": "bad"}]},
        {"refs": [{
            "name": "refs/org/other/HEAD", "hash": "sha256:" + "a" * 64,
        }]},
        {"refs": [
            {"name": "refs/org/org-1/HEAD", "hash": "sha256:" + "a" * 64},
            {"name": "refs/org/org-1/HEAD", "hash": "sha256:" + "b" * 64},
        ]},
    ],
)
def test_authoritative_org_head_fails_closed_on_malformed_or_foreign_refs(body):
    session = Session(Response(200, body))
    value = WisdomClient(
        credentials([], "read"), "org-1", session=session,
        publish_credential_provider=credentials([], "publish"),
    )

    with pytest.raises(WisdomError):
        value.organization_head()


def test_authoritative_org_head_failed_read_is_not_treated_as_empty():
    value = WisdomClient(
        credentials([], "read"), "org-1",
        session=Session(Response(503, {"error": "unavailable"})),
        publish_credential_provider=credentials([], "publish"),
    )

    with pytest.raises(WisdomError, match="temporarily unavailable"):
        value.organization_head()


def test_authoritative_org_head_legacy_admin_only_403_fails_closed():
    value = WisdomClient(
        credentials([], "read"), "org-1",
        session=Session(Response(403, {"error": "forbidden"})),
        publish_credential_provider=credentials([], "publish"),
    )

    with pytest.raises(WisdomAuthError, match="unavailable") as denied:
        value.organization_head()
    assert denied.value.status == 403


def test_publish_requires_explicit_valid_base_commit_argument():
    value = WisdomClient(
        credentials([], "read"), "org-1", session=Session(Response(200, {})),
        publish_credential_provider=credentials([], "publish"),
    )

    with pytest.raises(TypeError):
        value.publish(  # pylint: disable=missing-kwoa
            "draft-1", content_hash="sha256:" + "2" * 64
        )
    with pytest.raises(WisdomValidationError):
        value.publish(
            "draft-1", content_hash="sha256:" + "2" * 64, base_commit="not-a-sha",
        )


@pytest.mark.parametrize("timeout, upload_timeout", [(10, 120), (180, 180)])
def test_private_object_upload_uses_owner_scoped_raw_multipart_and_is_idempotent_shape(
    timeout, upload_timeout,
):
    calls = []
    session = Session(Response(201, {"objects": []}))
    value = WisdomClient(
        credentials(calls, "read"),
        "org-1",
        session=session,
        timeout=timeout,
        publish_credential_provider=credentials(calls, "publish"),
    )
    objects = ObjectSet()
    digest = objects.add("blob", b"exact bytes")

    value.upload_private_objects(objects.objects)

    method, url, options = session.calls[0]
    assert (method, url) == ("POST", "https://gateway.example/v1/sync/objects")
    assert options["files"] == [
        (digest, ("blob", b"exact bytes", "application/octet-stream"))
    ]
    assert options["params"] is None
    assert options["timeout"] == (timeout, upload_timeout)
    assert calls == ["publish"]

    session.response = Response(200, {"drafts": []})
    assert value.list_drafts() == []
    assert session.calls[-1][2]["timeout"] == timeout


def test_team_usage_upserts_daily_rows_with_read_scope():
    calls = []
    session = Session(Response(200, {"accepted": 1}))
    value = WisdomClient(credentials(calls, "read"), "org-1", session=session,
                         publish_credential_provider=credentials(calls, "publish"))
    row = {"skill_key": "skill-1", "day": "2026-12-03", "count": 4,
           "content_hash": "sha256:" + "2" * 64}

    assert value.record_invocations([row]).accepted == 1

    method, url, options = session.calls[0]
    assert (method, url) == (
        "POST", "https://gateway.example/v1/sync/wisdom/agent-led/invocations")
    assert options["json"] == {"invocations": [row]}
    assert calls == ["read"]
    with pytest.raises(WisdomValidationError):
        value.record_invocations([])
    with pytest.raises(WisdomValidationError):
        value.record_invocations([row] * 501)
    assert len(session.calls) == 1


def test_draft_submission_sends_the_skill_category_only_when_known():
    calls = []
    session = Session(Response(201, {"draft": draft_body()}))
    value = WisdomClient(
        credentials(calls, "read"), "org-1", session=session,
        publish_credential_provider=credentials(calls, "publish"),
    )
    fields = {
        "slug": "reviewed-skill", "commit": "sha256:" + "1" * 64,
        "content_hash": "sha256:" + "2" * 64, "description": "Description.",
        "description_hash": "sha256:" + "3" * 64, "manifest_hash": "sha256:" + "4" * 64,
    }
    value.submit_draft(**fields, category="research")
    value.submit_draft(**fields)
    first, second = (call[2]["json"] for call in session.calls)
    assert first["category"] == "research"
    assert "category" not in second


class Responses(Session):  # pylint: disable=too-few-public-methods
    """Session fixture that answers each request with the next configured response."""

    def __init__(self, *responses):
        super().__init__()
        self.responses = list(responses)

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, {**kwargs, "json": dict(kwargs.get("json") or {})}))
        return self.responses.pop(0)


def test_draft_submission_retries_uncategorized_on_a_gateway_without_categories():
    fields = {
        "slug": "reviewed-skill", "commit": "sha256:" + "1" * 64,
        "content_hash": "sha256:" + "2" * 64, "description": "Description.",
        "description_hash": "sha256:" + "3" * 64, "manifest_hash": "sha256:" + "4" * 64,
    }
    old_gateway = Response(400, {"error": "unknown draft submission field"})

    session = Responses(old_gateway, Response(201, {"draft": draft_body()}))
    value = WisdomClient(credentials([], "read"), "org-1", session=session,
                         publish_credential_provider=credentials([], "publish"))
    assert value.submit_draft(**fields, category="research").id == "draft-1"
    first, second = (call[2]["json"] for call in session.calls)
    assert first["category"] == "research"
    assert "category" not in second
    assert {k: v for k, v in first.items() if k != "category"} == second

    # Any other rejection, or one for a payload that never carried a category, is not retried.
    for response, category in (
        (Response(400, {"error": "invalid JSON body"}), "research"),
        (old_gateway, None),
    ):
        session = Responses(response)
        value = WisdomClient(credentials([], "read"), "org-1", session=session,
                             publish_credential_provider=credentials([], "publish"))
        with pytest.raises(WisdomError):
            value.submit_draft(**fields, category=category)
        assert len(session.calls) == 1
