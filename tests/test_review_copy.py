"""Share review and success copy: no placeholder assessment, one thank-you for a confirmed share."""
# pylint: disable=missing-function-docstring,protected-access

from __future__ import annotations

from copy import deepcopy

import pytest
from test_desktop_share_card import _app, _card, _choose, _pending, _Service
from test_native_share_card import CASES

from hermes_wisdom_plugin.native_inspection import SECURITY_LABELS, _human_check_rows
from hermes_wisdom_plugin.native_review import project_view
from hermes_wisdom_plugin.professionalism import (
    CHECK_KEYS, CHECK_LABELS, is_placeholder, unavailable_review,
)
from hermes_wisdom_plugin.publication_copy import SHARED_THANKS, shared_confirmed

THANKS = "Thank you for contributing to your team's collective wisdom."
PORTAL = "https://portal.example/orgs/acme/wisdom/skills/abc"
PUBLISHED = {"state": "done", "publication_state": "published"}
NOT_CONFIRMED = {
    "pending": {"state": "done", "publication_state": "pending_moderation"},
    "not_linked": {**PUBLISHED, "managed_enrollment": {"state": "not_linked"}},
    "uncertain": {**PUBLISHED, "phase": "publication_unknown"},
    "rejected": {"state": "rejected", "phase": "rejected"},
    "unknown": {"state": "uncertain"},
}


def test_thank_you_copy_is_the_single_requested_sentence():
    assert SHARED_THANKS == THANKS
    assert "\u2014" not in SHARED_THANKS and "!" not in SHARED_THANKS


def test_only_a_clean_confirmed_publication_is_thanked():
    assert shared_confirmed(PUBLISHED) is True
    assert shared_confirmed({**PUBLISHED, "managed_enrollment": {"state": "managed"}}) is True
    for result in NOT_CONFIRMED.values():
        assert shared_confirmed(result) is False
    assert shared_confirmed(None) is False


def test_desktop_card_thanks_a_confirmed_share_with_legacy_client_fallback(tmp_path):
    service = _Service(tmp_path)
    _pending(service)
    http = _app(service)
    _choose(http, "share")
    service.publication = dict(PUBLISHED)
    card = _card(http).json()
    assert card["state"] == "settled" and card["thanks"] is True
    assert card["actions"] == [] and len(card["items"]) == 1
    assert card["items"][0]["title"] == "Shared"
    assert card["items"][0]["detail"] == "Available to your team."


@pytest.mark.parametrize("case", sorted(NOT_CONFIRMED))
def test_desktop_card_keeps_other_outcomes_without_thanks(tmp_path, case):
    service = _Service(tmp_path)
    _pending(service)
    http = _app(service)
    _choose(http, "share")
    service.publication = dict(NOT_CONFIRMED[case])
    card = _card(http).json()
    assert "thanks" not in card
    assert "Thank you" not in str(card)
    if case == "pending":
        assert card["items"][0]["title"] == "Waiting for team review"
    if case == "not_linked":
        assert card["items"] == [{"title": "Shared", "detail": "Available to your team."}]


def test_native_shared_card_ends_on_the_thank_you_with_the_verified_portal_link():
    view = project_view(deepcopy(CASES["shared"]))
    assert view.title == "✅ Shared"
    assert view.summary == THANKS
    assert "Available to your team" not in view.to_text()
    assert [(action.label, action.url) for action in view.actions] == [("View in Portal", PORTAL)]


def test_native_shared_card_without_a_verified_link_offers_none():
    record = deepcopy(CASES["shared"])
    record["portal_url"] = "javascript:alert(1)"
    view = project_view(record)
    assert view.summary == THANKS and view.actions == []


@pytest.mark.parametrize("case", ["pending", "not_linked", "uncertain"])
def test_native_result_cards_keep_other_outcomes_without_thanks(case):
    record = deepcopy(CASES["shared"])
    record["result"] = {**NOT_CONFIRMED[case], "publication_result": {"version": 1}}
    if case == "not_linked":
        record["result"]["detail"] = "Recover with: hermes wisdom publication enroll incident"
    view = project_view(record)
    assert "Thank you" not in view.to_text()
    if case == "not_linked":
        assert view.summary == "Available to your team."
        assert "Recover with" in view.notice


def test_placeholder_is_only_an_unavailable_review_without_findings():
    placeholder = unavailable_review(content_hash="sha256:a", description_hash="sha256:b")
    assert is_placeholder(placeholder) is True
    assert is_placeholder({"status": "unavailable"}) is True
    assert is_placeholder({"status": "advisory", "checks": []}) is False
    assert is_placeholder({"status": "pass"}) is False
    assert is_placeholder({"status": "unavailable", "checks": [
        {"key": "profanity_or_abuse", "status": "advisory", "finding_count": 1,
         "details": ["Abusive wording."]}]}) is False
    assert is_placeholder(None) is False and is_placeholder({}) is False


def _rows(professional):
    plan = {"security_check": {"status": "pass", "checks": []}}
    if professional is not None:
        plan["professionalism_check"] = professional
    return "\n".join(_human_check_rows(plan))


def test_native_details_leave_out_the_unavailable_professionalism_placeholder():
    rows = _rows(unavailable_review(content_hash="sha256:a", description_hash="sha256:b"))
    assert "Professionalism" not in rows
    for label in CHECK_LABELS.values():
        assert label not in rows
    assert all(label in rows for label in SECURITY_LABELS.values())  # Security rows remain.


def test_native_details_keep_real_and_missing_professionalism_results():
    advisory = {"status": "advisory", "summary": "Possible abusive wording.", "checks": [
        {"key": key, "status": "advisory" if key == "profanity_or_abuse" else "pass",
         "finding_count": 1 if key == "profanity_or_abuse" else 0,
         "details": ["Abusive wording in intro."] if key == "profanity_or_abuse" else []}
        for key in CHECK_KEYS]}
    rows = _rows(advisory)
    assert "Profanity or abusive language: advisory" in rows
    assert "Abusive wording in intro." in rows
    passed = _rows({"status": "pass", "checks": [
        {"key": key, "status": "pass", "finding_count": 0, "details": []} for key in CHECK_KEYS]})
    assert "Profanity or abusive language: No issues detected" in passed
    assert "Profanity or abusive language: unavailable" in _rows(None)
