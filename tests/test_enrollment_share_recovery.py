"""Explicit in-card enrollment recovery using the real enrollment state machine."""
# pylint: disable=missing-function-docstring,protected-access
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from typing import cast

import pytest
from installed_test_support import JsonState
from test_account import NOW, Reader, snapshot
from test_desktop_share_card import SESSION, _pending
from test_direct_services import Client, Identity

from hermes_wisdom_plugin import runtime
from hermes_wisdom_plugin.account import HermesAccountAdapter
from hermes_wisdom_plugin.desktop_api import DesktopWorkflowApi
from hermes_wisdom_plugin.direct_services import DirectState, EnrollmentService
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin.runtime import InvocationService


def _service(tmp_path, monkeypatch, profile_name="work"):
    profile = (profile_name, tmp_path)
    reader = Reader(snapshot(profile_name=profile_name, profile_home=str(tmp_path),
                             scopes=("wisdom:read", "wisdom:install", "wisdom:publish")))
    monkeypatch.setattr(runtime, "current_profile", lambda: profile)
    monkeypatch.setattr(HermesAccountAdapter, "current", classmethod(
        lambda cls: cls(reader(), reader, clock=lambda: NOW)))
    service = InvocationService(tmp_path, profile, state=JsonState(tmp_path))
    service.binding()
    client = Client()
    state = DirectState(service._state, tmp_path)
    service.client = client
    service._direct_state = state
    service._enrollment = EnrollmentService(state, service.account, client)
    return service, client, state


def _invalidate_owner(service, monkeypatch, change, tmp_path):
    if change == "profile":
        monkeypatch.setattr(runtime, "current_profile", lambda: ("other", tmp_path / "other"))
        return
    changes = {"account": {"account_id": "other"}, "org": {"organization_id": "other"},
               "revoked": {"scopes": ()}, "signed_out": {"expires_at": NOW - 1}}
    assert service.account is not None
    reader = cast(Reader, service.account._read_snapshot)
    reader.value = replace(reader.value, **changes[change])


def test_lost_registration_ack_requires_explicit_retry_of_same_identity(tmp_path, monkeypatch):
    service, client, state = _service(tmp_path, monkeypatch)
    workflow = DesktopWorkflowApi()
    _pending(service)
    view = workflow.open_view(service)["view_id"]
    assert workflow.answer_suggestion(service, view, "sugg-0001", SESSION,
                                      choice="share")["state"] == "enrollment_required"
    assert state.identity() is None and not client.calls
    registered = set()
    attempts = []

    def register(identity):
        registered.add(identity)
        attempts.append(identity)
        if len(attempts) == 1:
            raise TimeoutError("acknowledgement lost after registration")
        return Identity(installation_id=identity, state="active")

    monkeypatch.setattr(client, "register_identity", register)
    with pytest.raises(TimeoutError):
        workflow.enroll(service, view, accepted=True)
    reserved = state.identity()["installation_id"]
    assert state.identity()["state"] == "registering" and attempts == [reserved]
    assert workflow.enroll(service, view, accepted=True)["configured"] is True
    assert workflow.enroll(service, view, accepted=True)["configured"] is True
    assert attempts == [reserved, reserved] and registered == {reserved}
    assert state.identity()["installation_id"] == reserved
    assert not state.read()["drafts"] and not state.read()["publications"]


def test_concurrent_enrollment_acceptance_avoids_a_second_registration(tmp_path, monkeypatch):
    service, client, state = _service(tmp_path, monkeypatch)
    entered, release = Event(), Event()
    attempts = []

    def register(identity):
        attempts.append(identity)
        entered.set()
        assert release.wait(5)
        return Identity(installation_id=identity, state="active")

    monkeypatch.setattr(client, "register_identity", register)
    workflow = DesktopWorkflowApi()
    view = workflow.open_view(service)["view_id"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(workflow.enroll, service, view, accepted=True)
        assert entered.wait(5)
        try:
            with pytest.raises(ValueError):
                workflow.enroll(service, view, accepted=True)
        finally:
            release.set()
        assert first.result()["configured"] is True
    assert attempts == [state.identity()["installation_id"]]


@pytest.mark.parametrize("change", [
    "account", "org", "revoked", "signed_out", "profile", "closed_view"])
def test_disclosure_acceptance_rechecks_real_account_before_registration(
        tmp_path, monkeypatch, change):
    service, client, state = _service(tmp_path, monkeypatch)
    workflow = DesktopWorkflowApi()
    _pending(service)
    view = workflow.open_view(service)["view_id"]
    assert workflow.answer_suggestion(service, view, "sugg-0001", SESSION,
                                     choice="share")["state"] == "enrollment_required"
    if change == "closed_view":
        workflow.close_view(service, view)
    else:
        _invalidate_owner(service, monkeypatch, change, tmp_path)
    with pytest.raises(WisdomAuthError):
        workflow.enroll(service, view, accepted=True)
    assert state.identity() is None and not client.calls
    assert not state.read()["drafts"] and not state.read()["publications"]


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
def test_native_lost_ack_retains_disclosure_until_explicit_retry(
        tmp_path, monkeypatch, surface_name):
    import asyncio  # pylint: disable=import-outside-toplevel
    from restoration_support import SlackHarness, TelegramHarness  # pylint: disable=import-outside-toplevel

    async def scenario():
        service, client, state = _service(tmp_path, monkeypatch, "default")
        # The harness reuses its service factory; only transport teardown is replaced.
        monkeypatch.setattr(service, "close", lambda: None)
        monkeypatch.setattr(service, "share_status", lambda _name: None)
        surface = SlackHarness if surface_name == "slack" else TelegramHarness
        ui = surface(tmp_path, service)
        attempts = []
        prepared = []

        def register(identity):
            attempts.append(identity)
            if len(attempts) == 1:
                raise TimeoutError("registration acknowledgement lost")
            return Identity(installation_id=identity, state="active")

        monkeypatch.setattr(client, "register_identity", register)
        monkeypatch.setattr(service, "suggest", lambda name: prepared.append(name) or {
            "draft_id": "local:d1", "editorial_status": "incomplete"})
        identity = ui.runtime.begin_suggest(ui.caller, "incident")["review_id"]
        await ui.flush()
        assert ui.record(identity)["operation"] == "enrollment" and not attempts
        await ui.click(identity, "enrollment.accept.v1")
        reserved_identity = state.identity()
        assert reserved_identity is not None
        reserved = reserved_identity["installation_id"]
        assert attempts == [reserved] and not prepared
        assert ui.record(identity)["operation"] == "enrollment"
        assert ui.record(identity)["state"] == "pending"
        await ui.click(identity, "enrollment.accept.v1")
        assert attempts == [reserved, reserved]
        assert prepared == ["incident"] and ui.record(identity)["operation"] == "suggest"
        await ui.click(identity, "cancel")
        assert not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
@pytest.mark.parametrize("change", ["account", "org", "revoked", "signed_out", "profile"])
def test_native_disclosure_rechecks_owner_before_registration(
        tmp_path, monkeypatch, surface_name, change):
    import asyncio  # pylint: disable=import-outside-toplevel
    from restoration_support import SlackHarness, TelegramHarness  # pylint: disable=import-outside-toplevel

    async def scenario():
        service, client, state = _service(tmp_path, monkeypatch, "default")
        monkeypatch.setattr(service, "close", lambda: None)
        surface = SlackHarness if surface_name == "slack" else TelegramHarness
        ui = surface(tmp_path, service)
        identity = ui.runtime.begin_suggest(ui.caller, "incident")["review_id"]
        await ui.flush()
        assert ui.record(identity)["operation"] == "enrollment"
        _invalidate_owner(service, monkeypatch, change, tmp_path)
        await ui.click(identity, "enrollment.accept.v1")
        assert state.identity() is None and not client.calls
        assert not state.read()["drafts"] and not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


def _native_disclosure(tmp_path, monkeypatch, surface_name, prepare):
    """A real enrollment service behind the registered handler, stopped at disclosure."""
    from restoration_support import SlackHarness, TelegramHarness  # pylint: disable=import-outside-toplevel

    service, client, state = _service(tmp_path, monkeypatch, "default")
    monkeypatch.setattr(service, "close", lambda: None)
    monkeypatch.setattr(service, "share_status", lambda _name: None)
    monkeypatch.setattr(service, "suggest", prepare)
    ui = (SlackHarness if surface_name == "slack" else TelegramHarness)(tmp_path, service)
    identity = ui.runtime.begin_suggest(ui.caller, "incident")["review_id"]
    return ui, identity, service, client, state


def _lose_route(ui):
    """Rewire the surface: the registered handler's lease is no longer current."""
    with ui.runtime._lock:
        ui.runtime._leases[(ui.caller.platform, id(ui.adapter))] = object()


def _assert_disclosure_intact(ui, identity, edits):
    assert len(ui.edits) == edits, "obsolete route rendered " + repr(ui.edits[edits:])
    record = ui.record(identity)
    assert (record["operation"], record["state"]) == ("enrollment", "pending"), repr(record)


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
@pytest.mark.parametrize("cancelled", [False, True])
def test_native_preparation_authority_reaches_real_draft_commit(
        tmp_path, monkeypatch, surface_name, cancelled):
    """A retired callback cannot persist the draft it was still packaging."""
    import asyncio  # pylint: disable=import-outside-toplevel
    from restoration_support import SlackHarness, TelegramHarness  # pylint: disable=import-outside-toplevel
    from test_contribution_review import Host, make_skill  # pylint: disable=import-outside-toplevel
    from hermes_wisdom_plugin import contribution_review  # pylint: disable=import-outside-toplevel
    from hermes_wisdom_plugin.contribution_review import ContributionReviewer  # pylint: disable=import-outside-toplevel

    async def scenario():
        service, client, state = _service(tmp_path, monkeypatch, "default")
        make_skill(tmp_path)
        monkeypatch.setattr(service, "close", lambda: None)
        monkeypatch.setattr(service, "share_status", lambda _name: None)
        reviewer = ContributionReviewer(state, Host(tmp_path / "skills"),
                                        service._installation_owner)
        monkeypatch.setattr(service, "_contribution_reviewer", lambda: reviewer)
        ui = (SlackHarness if surface_name == "slack" else TelegramHarness)(tmp_path, service)
        identity = ui.runtime.begin_suggest(ui.caller, "reviewed-skill")["review_id"]
        await ui.flush()
        disclosure = ui.record(identity)
        edits, posts = len(ui.edits), len(ui.posts)
        entered, release = Event(), Event()
        package = contribution_review.prepare_package

        def package_then_pause(*args, **kwargs):
            result = package(*args, **kwargs)
            entered.set()
            assert release.wait(5)
            return result

        monkeypatch.setattr(contribution_review, "prepare_package", package_then_pause)
        click = asyncio.create_task(ui.click(identity, "enrollment.accept.v1"))
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            if cancelled:
                click.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await click
            else:
                _lose_route(ui)
        finally:
            release.set()
        if not cancelled:
            await click
        for _ in range(250):
            if ui.record(identity)["state"] == "pending":
                break
            await asyncio.sleep(0.02)
        assert not state.read()["drafts"], "retired callback committed a private draft"
        assert not state.read()["publications"]
        assert state.identity()["state"] == "active"
        assert len([call for call in client.calls if call[0] == "register"]) == 1
        assert ui.record(identity) == disclosure
        assert (len(ui.edits), len(ui.posts)) == (edits, posts)
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
def test_native_continuation_refuses_route_lost_during_preparation(
        tmp_path, monkeypatch, surface_name):
    """The route was rewired while the draft was prepared: nothing edits the old message."""
    import asyncio  # pylint: disable=import-outside-toplevel

    async def scenario():
        prepared = []

        def prepare(name):
            prepared.append(name)
            _lose_route(ui)
            return {"draft_id": "local:d1", "editorial_status": "incomplete"}

        ui, identity, service, client, state = _native_disclosure(
            tmp_path, monkeypatch, surface_name, prepare)
        await ui.flush()
        edits = len(ui.edits)
        await ui.click(identity, "enrollment.accept.v1")
        assert prepared == ["incident"]
        assert [call for call in client.calls if call[0] == "register"] == [
            ("register", state.identity()["installation_id"])]
        assert state.identity()["state"] == "active"
        _assert_disclosure_intact(ui, identity, edits)
        assert not ui.runtime.reviews.state.pending(service.native_owner()), (
            "the prepared twin is retired, not left pending")
        assert not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
def test_native_continuation_cancelled_during_preparation_never_renders(
        tmp_path, monkeypatch, surface_name):
    """A callback cancelled mid-preparation restores the disclosure and edits nothing."""
    import asyncio  # pylint: disable=import-outside-toplevel

    async def scenario():
        entered, release = Event(), Event()
        prepared = []

        def prepare(name):
            prepared.append(name)
            entered.set()
            assert release.wait(5)
            return {"draft_id": "local:d1", "editorial_status": "incomplete"}

        ui, identity, _svc, client, state = _native_disclosure(
            tmp_path, monkeypatch, surface_name, prepare)
        await ui.flush()
        edits = len(ui.edits)
        click = asyncio.create_task(ui.click(identity, "enrollment.accept.v1"))
        assert await asyncio.to_thread(entered.wait, 5)
        click.cancel()
        with pytest.raises(asyncio.CancelledError):
            await click
        release.set()
        for _ in range(250):
            if ui.record(identity)["state"] == "pending":
                break
            await asyncio.sleep(0.02)
        assert prepared == ["incident"]
        assert len([call for call in client.calls if call[0] == "register"]) == 1
        assert state.identity()["state"] == "active"
        _assert_disclosure_intact(ui, identity, edits)
        assert not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


def _owner_changed_after_preparation(tmp_path, monkeypatch, surface_name, change):
    """The owner changes once the prepared twin exists, before the continuation rechecks."""
    ui, identity, service, client, state = _native_disclosure(
        tmp_path, monkeypatch, surface_name, lambda _name: {
            "draft_id": "local:d1", "editorial_status": "incomplete"})
    request = ui.runtime.reviews.request_suggest

    def request_then_change(*args, **kwargs):
        review = request(*args, **kwargs)
        _invalidate_owner(service, monkeypatch, change, tmp_path)
        return review

    ui.runtime.reviews.request_suggest = request_then_change
    return ui, identity, service, client, state


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
@pytest.mark.parametrize("change", ["account", "org", "revoked", "signed_out", "profile"])
def test_native_continuation_re_owned_after_preparation_retires_twin(
        tmp_path, monkeypatch, surface_name, change):
    """The owner changed while the draft was prepared, so the recheck raises instead of
    returning False: nothing is committed or rendered and the prepared twin is retired."""
    import asyncio  # pylint: disable=import-outside-toplevel

    async def scenario():
        ui, identity, _svc, client, state = _owner_changed_after_preparation(
            tmp_path, monkeypatch, surface_name, change)
        await ui.flush()
        disclosure = ui.record(identity)
        edits, posts = len(ui.edits), len(ui.posts)
        await ui.click(identity, "enrollment.accept.v1")
        assert len([call for call in client.calls if call[0] == "register"]) == 1
        assert state.identity()["state"] == "active"
        assert (len(ui.edits), len(ui.posts)) == (edits, posts), (
            ui.edits[edits:], ui.posts[posts:])
        assert ui.record(identity) == disclosure, repr(ui.record(identity))
        twins = [row for key, row in ui.runtime.reviews.state._load()["records"].items()
                 if key != identity]
        assert [(row["operation"], row["state"]) for row in twins] == [
            ("suggest", "cancelled")], twins
        assert not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
def test_native_continuation_retry_after_sign_in_again_lists_one_review(
        tmp_path, monkeypatch, surface_name):
    """The session expired while the draft was prepared; after signing in again and accepting
    once more, the route lists exactly the card's own review, not a message-less twin."""
    import asyncio  # pylint: disable=import-outside-toplevel

    async def scenario():
        ui, identity, service, client, state = _owner_changed_after_preparation(
            tmp_path, monkeypatch, surface_name, "signed_out")
        await ui.flush()
        reader = cast(Reader, service.account._read_snapshot)
        signed_in = reader.value
        await ui.click(identity, "enrollment.accept.v1")
        _assert_disclosure_intact(ui, identity, len(ui.edits))
        reader.value = signed_in
        del ui.runtime.reviews.request_suggest  # the plain controller method again
        await ui.click(identity, "enrollment.accept.v1")
        assert ui.record(identity)["operation"] == "suggest", repr(ui.record(identity))
        assert len([call for call in client.calls if call[0] == "register"]) == 1
        listed = ui.runtime.reviews.pending(service.native_owner(), invocation=ui.caller)
        assert [(row["id"], bool(row["message_id"])) for row in listed] == [(identity, True)], [
            (row["id"], row["operation"], row["state"], row["message_id"]) for row in listed]
        assert not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
@pytest.mark.parametrize("timing", ["before_registration", "during_registration"])
def test_native_acceptance_refuses_lost_route_with_unchanged_account(
        tmp_path, monkeypatch, surface_name, timing):
    """Only the callback route is lost; the account is unchanged, so nothing continues."""
    import asyncio  # pylint: disable=import-outside-toplevel

    async def scenario():
        prepared = []
        ui, identity, service, client, state = _native_disclosure(
            tmp_path, monkeypatch, surface_name, prepared.append)
        await ui.flush()
        if timing == "before_registration":
            read_binding = service.binding

            def binding():
                _lose_route(ui)
                return read_binding()

            monkeypatch.setattr(service, "binding", binding)
        else:
            def register(installation_id):
                client.calls.append(("register", installation_id))
                _lose_route(ui)
                return Identity(installation_id=installation_id, state="active")

            monkeypatch.setattr(client, "register_identity", register)
        edits = len(ui.edits)
        await ui.click(identity, "enrollment.accept.v1")
        registered = [call for call in client.calls if call[0] == "register"]
        if timing == "before_registration":
            assert state.identity() is None and not registered
        else:
            # The acknowledgement is retained as a lost one: an explicit retry resumes it.
            assert registered == [("register", state.identity()["installation_id"])]
            assert state.identity()["state"] == "registering"
        assert not prepared
        _assert_disclosure_intact(ui, identity, edits)
        assert not state.read()["drafts"] and not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
def test_native_acceptance_refuses_obsolete_disclosure_version(
        tmp_path, monkeypatch, surface_name):
    """A persisted card for an older disclosure cannot be accepted as the current one."""
    import asyncio  # pylint: disable=import-outside-toplevel

    async def scenario():
        prepared = []
        ui, identity, _svc, client, state = _native_disclosure(
            tmp_path, monkeypatch, surface_name, prepared.append)
        await ui.flush()
        record = ui.record(identity)
        assert record["plan"]["disclosure_version"] == "wisdom-desktop-v1"
        obsolete = {**record, "plan": {**record["plan"], "disclosure_version": "wisdom-desktop-v0"}}
        assert ui.runtime.reviews.state.compare_replace(record, obsolete)
        edits = len(ui.edits)
        await ui.click(identity, "enrollment.accept.v1")
        assert state.identity() is None and not client.calls and not prepared
        _assert_disclosure_intact(ui, identity, edits)
        assert not state.read()["drafts"] and not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
def test_enrolled_read_only_owner_receives_only_informational_offer(
        tmp_path, monkeypatch, surface_name):
    """A current read binding can answer an offer without granting mutation authority."""
    import asyncio  # pylint: disable=import-outside-toplevel
    from restoration_support import SlackHarness, TelegramHarness  # pylint: disable=import-outside-toplevel
    from test_auto_suggest_card import DISMISS, _card  # pylint: disable=import-outside-toplevel

    async def scenario():
        service, _client, state = _service(tmp_path, monkeypatch, "default")
        service.setup(accept_disclosure=True)
        reader = cast(Reader, service.account._read_snapshot)
        reader.value = replace(reader.value, scopes=("wisdom:read",))
        monkeypatch.setattr(service, "close", lambda: None)
        ui = (SlackHarness if surface_name == "slack" else TelegramHarness)(tmp_path, service)
        identity = await _card(ui)
        assert ui.record(identity)["owner"] == service.binding()
        assert "installation_id" not in ui.record(identity)["owner"]
        with pytest.raises(WisdomAuthError):
            ui.runtime.reviews._insert(service, ui.caller, "suggest", {})
        await ui.click(identity, DISMISS)
        assert ui.record(identity)["state"] == "completed"
        assert not state.read()["drafts"] and not state.read()["publications"]
        ui.runtime.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("surface_name", ["slack", "telegram"])
def test_same_owner_enrollment_keeps_other_offers_answerable(tmp_path, monkeypatch, surface_name):
    """Two distinct pre-enrollment offers; enrolling through one leaves the other usable."""
    import asyncio  # pylint: disable=import-outside-toplevel
    from restoration_support import SlackHarness, TelegramHarness  # pylint: disable=import-outside-toplevel
    from test_auto_suggest_card import DISMISS, SHARE, _suggestion  # pylint: disable=import-outside-toplevel

    async def scenario():
        service, client, state = _service(tmp_path, monkeypatch, "default")
        monkeypatch.setattr(service, "close", lambda: None)
        monkeypatch.setattr(service, "share_status", lambda _name: None)
        monkeypatch.setattr(service, "suggest", lambda _name: {
            "draft_id": "local:d1", "editorial_status": "incomplete"})
        ui = (SlackHarness if surface_name == "slack" else TelegramHarness)(tmp_path, service)
        cards = []
        for index in ("1", "2"):
            route, suggestion = _suggestion(ui)
            suggestion.update(id="s-" + index, skill="skill-" + index, content_hash="sha-" + index,
                              owner=service.binding())
            cards.append(ui.runtime.present_auto_suggest(
                route, "session-" + index, suggestion)["review_id"])
        await ui.flush()
        assert len(cards) == 2
        first, second = cards[0], cards[1]
        assert "installation_id" not in ui.record(second)["owner"]
        await ui.click(first, SHARE)
        await ui.click(first, "enrollment.accept.v1")
        assert state.identity()["state"] == "active" and len(client.calls) == 2
        assert ui.record(first)["operation"] == "suggest"
        await ui.click(second, DISMISS)
        assert ui.record(second)["state"] == "completed", repr(ui.record(second))
        assert ui.record(second)["result"] == {"choice": "dismiss"}
        ui.runtime.close()

    asyncio.run(scenario())
