"""The three-choice suggestion card on rendered Slack and Telegram output."""
# pylint: disable=missing-function-docstring,protected-access
import asyncio
from dataclasses import replace

from typing import Any

import pytest

from installed_test_support import JsonState
from native_test_support import owner
from restoration_support import SlackHarness, TelegramHarness
from test_native_share_card import WarningService
from test_restored_native_flow import Service
from hermes_wisdom_plugin.auto_suggest import SuggestionStore
from hermes_wisdom_plugin.auto_suggest_card import DISMISS, NEVER, SHARE
from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomValidationError


class _NotEnrolled(WarningService):
    def __init__(self):
        super().__init__()
        self.enrolled = False
        self.registrations = 0

    def binding(self):
        return {key: value for key, value in owner().items() if key != "installation_id"}

    def native_owner(self):
        if not self.enrolled:
            raise WisdomValidationError("Setup needed", code="setup_required")
        return owner()

    def setup(self, *, accept_disclosure, may_apply):
        assert accept_disclosure and may_apply()
        self.enrolled = True
        self.registrations += 1
        assert may_apply()
        return {"configured": True}


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
@pytest.mark.parametrize("entry", ["suggestion", "slash"])
def test_native_share_enrolls_in_place_then_keeps_exact_warning_review(tmp_path, surface, entry):
    async def scenario():
        service = _NotEnrolled()
        ui = surface(tmp_path, service)
        identity = (await _card(ui) if entry == "suggestion" else
                    ui.runtime.begin_suggest(ui.caller, "incident")["review_id"])
        if entry == "slash":
            await ui.flush()
        else:
            await ui.click(identity, SHARE)
        assert ui.record(identity)["operation"] == "enrollment"
        assert "data" in ui.view(identity).to_text().lower()
        assert ui.view(identity).title == "Connect to your Nous team"
        assert "Connecting does not upload skill files." in ui.view(identity).to_text()
        assert _rendered_labels(ui, ui.edits[-1] if entry == "suggestion" else ui.posts[-1]) == [
            "Accept and continue", "Cancel"]
        assert service.registrations == 0 and not service.applied
        await ui.click(identity, "enrollment.accept.v1")
        assert service.registrations == 1 and not service.applied
        assert ui.record(identity)["operation"] == "suggest"
        assert ui.view(identity).title == "⚠️ Review warnings"
        await ui.click(identity, "cancel")
        assert ui.record(identity)["state"] == "cancelled" and not service.applied
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_native_enrollment_cancel_does_not_create_identity(tmp_path, surface):
    async def scenario():
        service = _NotEnrolled()
        ui = surface(tmp_path, service)
        identity = await _card(ui)
        await ui.click(identity, SHARE)
        assert ui.record(identity)["operation"] == "enrollment"
        await ui.click(identity, "cancel")
        assert "Connection cancelled. Nothing was shared." in ui.view(identity).to_text()
        assert not service.enrolled and not service.applied
        ui.runtime.close()
    asyncio.run(scenario())

@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_native_render_refuses_the_candidates_captured_foreign_account(tmp_path, surface):
    async def scenario():
        ui = surface(tmp_path, _NotEnrolled())
        route, suggestion = _suggestion(ui)
        suggestion["owner"] = {**ui.runtime.service_factory().binding(), "account_id": "old"}
        try:
            ui.runtime.present_auto_suggest(route, "session-1", suggestion)
        except (PermissionError, WisdomValidationError):
            pass
        await ui.flush()
        assert not ui.posts, "a verdict for the old account cannot render for the new account"
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_native_enrollment_keeps_suggestion_provenance(tmp_path, surface):
    async def scenario():
        ui = surface(tmp_path, _NotEnrolled())
        identity = await _card(ui)
        await ui.click(identity, SHARE)
        provenance = ui.record(identity)["auto_suggest"]
        await ui.click(identity, "enrollment.accept.v1")
        assert ui.record(identity)["auto_suggest"] == provenance
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_twin_retirement_write_failure_still_restores_disclosure(tmp_path, monkeypatch, surface):
    """A failed cleanup write must not strand the visible enrollment card preparing."""
    async def scenario():
        service = _NotEnrolled()
        ui = surface(tmp_path, service)
        identity = await _card(ui)
        await ui.click(identity, SHARE)
        disclosure = ui.record(identity)
        suggest = service.suggest
        store = ui.runtime.reviews.state
        replace_record = store.compare_replace
        failed = []

        def prepare(name):
            with ui.runtime._lock:
                ui.runtime._leases[(ui.caller.platform, id(ui.adapter))] = object()
            return suggest(name)

        def faulty(expected, updated):
            if expected["id"] != identity and updated.get("state") == "cancelled" and not failed:
                failed.append(expected["id"])
                raise OSError("test cleanup write failed")
            return replace_record(expected, updated)

        monkeypatch.setattr(service, "suggest", prepare)
        monkeypatch.setattr(store, "compare_replace", faulty)
        edits = len(ui.edits)
        await ui.click(identity, "enrollment.accept.v1")
        assert len(failed) == 1
        assert ui.record(identity) == disclosure
        assert len(ui.edits) == edits and not service.applied
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_enrollment_continuation_rechecks_authority_after_preparation(tmp_path, surface):
    """Authority lost while the draft was being prepared refuses the resumed review."""
    async def scenario():
        service = _NotEnrolled()
        ui = surface(tmp_path, service)
        identity = await _card(ui)
        await ui.click(identity, SHARE)
        original = service.suggest
        authority = [True]

        def prepare(name):
            result = original(name)
            authority[0] = False
            return result

        service.suggest = prepare
        before = ui.record(identity)
        caller = replace(ui.caller, message_id=before["message_id"])
        try:
            with pytest.raises(WisdomAuthError):
                ui.runtime.reviews.act(identity, "enrollment.accept.v1", service, caller,
                                       authority=lambda: authority[0])
            assert service.registrations == 1 and not service.applied
            assert ui.record(identity) == before, "the disclosure card is restored as it was"
            assert not ui.runtime.reviews.state.pending(service.native_owner()), (
                "the prepared twin is retired, not left pending")
        finally:
            ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_other_pre_enrollment_card_survives_same_owner_enrollment(tmp_path, surface):
    """Enrolling from one offer keeps the same owner's other offers answerable."""
    async def scenario():
        service = _NotEnrolled()
        ui = surface(tmp_path, service)
        first = await _card(ui)
        route, suggestion = _suggestion(ui)
        suggestion.update(id="s-2", skill="second-skill", content_hash="sha-2",
                          owner=service.binding())
        second = ui.runtime.present_auto_suggest(route, "session-2", suggestion)["review_id"]
        await ui.flush()
        await ui.click(first, SHARE)
        await ui.click(first, "enrollment.accept.v1")
        assert service.enrolled and ui.record(first)["operation"] == "suggest"
        await ui.click(second, DISMISS)
        assert ui.record(second)["state"] == "completed", repr(ui.record(second))
        assert _store(tmp_path).seen("second-skill", "sha-2") is True
        ui.runtime.close()
    asyncio.run(scenario())


LABELS = ["Not now", "Share", "Don't ask again for this skill"]


def _suggestion(ui) -> tuple[dict[str, Any], dict[str, Any]]:
    caller = ui.caller
    route = {"kind": "messaging", "native": True, "platform": caller.platform,
             "chat_type": caller.chat_type, "chat_id": caller.chat_id,
             "user_id": caller.actor_id, "thread_id": caller.thread_id,
             "scope_id": caller.scope_id, "session_key": caller.session_key}
    return route, {"id": "s-1", "skill": "incident", "description": "Review incident notes.",
                   "reason": "Teams handle incidents often.", "content_hash": "sha-1"}


async def _card(ui):
    route, suggestion = _suggestion(ui)
    queued = ui.runtime.present_auto_suggest(route, "session-1", suggestion)
    assert queued["state"] == "queued"
    await ui.flush()
    return queued["review_id"]


def _rendered_labels(ui, payload):
    if isinstance(ui, TelegramHarness):
        return [button.text for row in payload["reply_markup"].inline_keyboard for button in row]
    return [button["text"]["text"] for block in payload["blocks"] if block["type"] == "actions"
            for button in block["elements"]]


def _store(tmp_path):
    return SuggestionStore(JsonState(tmp_path), tmp_path)


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_card_renders_exactly_three_choices(tmp_path, surface):
    async def scenario():
        ui = surface(tmp_path, Service())
        identity = await _card(ui)
        assert _rendered_labels(ui, ui.posts[-1]) == LABELS
        assert [action.action for action in ui.view(identity).actions] == [DISMISS, SHARE, NEVER]
        assert "incident" in str(ui.posts[-1])
        assert "Nothing is shared until you approve the share review." not in str(ui.posts[-1])
        assert "Share it with your team?" in str(ui.posts[-1])
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_confirm_share_opens_the_share_review_once(tmp_path, surface):
    async def scenario():
        service = WarningService()
        ui = surface(tmp_path, service)
        identity = await _card(ui)
        posts = len(ui.posts)
        await ui.click(identity, SHARE)
        record = ui.record(identity)
        assert record["operation"] == "suggest"
        assert record["auto_suggest"]["skill_name"] == "incident"
        assert ui.view(identity).title == "⚠️ Review warnings"
        assert not service.applied, "Confirm only opens the review; nothing is shared yet"
        await ui.click(identity, SHARE)  # The old control is no longer on the card.
        assert ui.record(identity)["operation"] == "suggest" and not service.applied
        # The normal review continues on the same card: acknowledge, then exact consent.
        await ui.click(identity, "suggest.ack")
        await ui.click(identity, "confirm")
        assert (service.applied, ui.record(identity)["state"]) == (
            ["publication-receipt"], "completed")
        assert len(ui.posts) == posts, "the review replaces the card in place"
        events = [row["event"] for row in _store(tmp_path).snapshot()["decisions"]]
        assert events.count("choice") == 1
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
@pytest.mark.parametrize(("action", "suppressed", "seen"), [
    (DISMISS, False, True), (NEVER, True, False),
])
def test_dont_share_and_never_persist_exactly_once(  # pylint: disable=too-many-arguments
    tmp_path, surface, action, suppressed, seen,
):
    async def scenario():
        ui = surface(tmp_path, Service())
        identity = await _card(ui)
        await ui.click(identity, action)
        store = _store(tmp_path)
        assert store.suppressed("incident") is suppressed
        assert store.seen("incident", "sha-1") is seen
        assert ui.record(identity)["state"] == "completed"
        assert not ui.view(identity).actions, "the card collapses to a one-line result"
        await ui.click(identity, DISMISS if action == NEVER else NEVER)
        choices = [row for row in store.snapshot()["decisions"] if row["event"] == "choice"]
        assert len(choices) == 1
        assert store.suppressed("incident") is suppressed
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_another_user_cannot_answer_the_card(tmp_path, surface):
    async def scenario():
        ui = surface(tmp_path, Service())
        identity = await _card(ui)
        stranger = ({"actor_id": 99} if surface is TelegramHarness
                    else {"user": {"id": "U2"}})
        await ui.click(identity, NEVER, **stranger)
        assert ui.record(identity)["state"] == "pending"
        assert not _store(tmp_path).suppressed("incident")
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_forged_action_is_refused(tmp_path, surface):
    async def scenario():
        service = Service()
        ui = surface(tmp_path, service)
        identity = await _card(ui)
        await ui.click(identity, "confirm")
        await ui.click(identity, "autosuggest.forged")
        assert ui.record(identity)["state"] == "pending"
        assert not service.applied and not _store(tmp_path).snapshot()["decisions"]
        ui.runtime.close()
    asyncio.run(scenario())


def test_group_chat_route_gets_no_card(tmp_path):
    async def scenario():
        ui = SlackHarness(tmp_path, Service())
        route, suggestion = _suggestion(ui)
        assert ui.runtime.present_auto_suggest(
            {**route, "chat_type": "channel"}, "session-1", suggestion)["state"] == "unavailable"
        await ui.flush()
        assert not ui.posts
        ui.runtime.close()
    asyncio.run(scenario())
