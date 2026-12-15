"""The install suggestion card on every surface (slice 2).

Mirrors ``test_auto_suggest_cards.py`` (delivery through ``ctx.post_card``),
``test_desktop_share_card.py`` (the Desktop card routes) and ``test_native_share_card.py`` /
``test_auto_suggest_card.py`` (the rendered Slack/Telegram card). Install opens the normal
install review in the card after the
recommended row is reread; Not now and Never are remembered in the install store; a card whose
recommendation changed closes instead of installing.
"""
# pylint: disable=missing-function-docstring,protected-access,too-many-arguments
# pylint: disable=redefined-outer-name

from __future__ import annotations

import asyncio
import json
import time
from concurrent.futures import Future

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from installed_test_support import JsonState
from restoration_support import SlackHarness, TelegramHarness
from test_auto_suggest import DUE, SLACK_DM
from test_auto_suggest_card import _rendered_labels, _suggestion as _share_suggestion
from test_auto_suggest_cards import _build as _share_build
from test_auto_suggest_fork import _turn
from test_desktop_share_card import _card as _share_card, _choose as _share_choose
from test_install_suggest import _InstallHost, _pool, _row
from test_restored_native_flow import Service, _clean_install_plan

from hermes_wisdom_plugin.auto_suggest import (
    CARD_TTL_SECONDS, PENDING_TTL_SECONDS, SuggestionStore, run_suggestions,
)
from hermes_wisdom_plugin.desktop_api import build_router
from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomNotFound
from hermes_wisdom_plugin.install_suggest import (
    INSTALL_DESKTOP_DIRECTIVE, INSTALL_STATE_KEY, install_approval_prompt,
    install_chat_card_line, install_desktop_directive, install_local_card, install_recommended,
)
from hermes_wisdom_plugin.install_suggest_card import (
    DISMISS, INSTALL, NEVER, OPERATION, desktop_install_answer, desktop_install_card,
)

SESSION = "s1"
KEY = "desktop-key-1"
LABELS = ["Not now", "Install", "Don't suggest this skill again"]


def _build(tmp_path, *, granted=True, api=True, surface=None, **changes):
    """The share card's host and poster (``test_auto_suggest_cards``) over the install host."""
    host = _InstallHost(tmp_path)
    host.fork_script = []
    return _share_build(tmp_path, host=host, granted=granted, api=api, surface=surface,
                        **changes)


def _rows(host):
    return list(host.install_store.snapshot()["pending"].values())


def _decisions(host):
    return [(row["event"], row.get("surface"), row.get("via"))
            for row in host.install_store.snapshot()["decisions"]
            if row["event"] in {"shown", "injected", "not_shown"}]


# Delivery through ctx.post_card ----------------------------------------------------------------

def test_desktop_posts_one_install_directive_card_and_injects_no_turn(tmp_path):
    host, cards, controller = _build(tmp_path)
    _turn(controller, signals=DUE, platform="desktop")
    assert not host.injected, "no model turn on the card path"
    assert len(cards.posted) == 1
    card, target = cards.posted[0]
    [row] = _rows(host)
    assert target == {"session_key": KEY, "origin": None}
    assert card == {"id": row["id"], "text": install_local_card(row, "default"),
                    "directive": {"name": INSTALL_DESKTOP_DIRECTIVE, "attrs": {"id": row["id"]}}}
    assert INSTALL_DESKTOP_DIRECTIVE == "wisdom-install"
    assert (row["kind"], row["skill"], row["skill_id"], row["version"]) == (
        "install", "incident-handoff", "skill-1", 2)
    assert row["state"] == "presented" and row["expires_at"] == host.clock() + CARD_TTL_SECONDS
    assert _decisions(host) == [("shown", "desktop", "card")]
    assert host.install_store.snapshot()["day"]["shown"] == 1
    assert host.install_store.seen("skill-1", "2"), "a shown card is remembered"
    assert host.current_checks == [("skill-1", 2)], "reread before showing"
    with pytest.raises(PermissionError):  # The live model cannot show it a second time.
        controller.install_tool({"skill": "incident-handoff"}, session_id=SESSION)


def test_the_text_card_names_the_install_and_the_install_prefixed_commands(tmp_path):
    host, cards, _controller = _build(tmp_path, surface={"source": "tui", "session_key": "t-1"})
    _turn(_controller, signals=DUE, platform="tui")
    card, _target = cards.posted[0]
    [row] = _rows(host)
    assert "directive" not in card
    text = card["text"]
    assert text.startswith("Collective Wisdom: Your team recommends incident-handoff. Install it?")
    assert "Summarize an incident for the handoff." in text
    assert "Hermes's reason: You were writing a handoff." in text
    assert "hermes wisdom install skill-1@v2" in text
    assert "/wisdom suggestions dismiss install:incident-handoff" in text
    assert "/wisdom suggestions never install:incident-handoff" in text
    assert row["expires_at"] == host.clock() + PENDING_TTL_SECONDS


def test_private_slack_chat_sends_the_native_install_card_and_records_one_line(tmp_path):
    host, cards, controller = _build(tmp_path, surface=SLACK_DM)
    completion: Future = Future()
    presented = []

    def present_install(route, session_id, suggestion):
        presented.append((route, session_id, suggestion))
        return {"state": "queued", "completion": completion}

    controller.present_install = present_install
    _turn(controller, signals=DUE, platform="slack")
    assert not cards.posted and not host.presented, "the share presenter is not used"
    completion.set_result("delivered")
    assert not host.injected
    assert len(presented) == 1 and len(cards.posted) == 1
    route, session_id, suggestion = presented[0]
    assert route["chat_id"] == "D1" and session_id == SESSION
    assert suggestion["skill"] == "incident-handoff" and suggestion["kind"] == "install"
    card, target = cards.posted[0]
    assert card == {"id": suggestion["id"], "text": install_chat_card_line(suggestion)}
    assert card["text"] == "Your team recommends incident-handoff. Install it?"
    assert target["session_key"] == SLACK_DM["session_key"]
    assert _rows(host)[0]["state"] == "presented"
    assert _decisions(host) == [("shown", "slack", "card")]
    assert host.install_store.seen("skill-1", "2")


def test_a_native_install_card_that_could_not_be_sent_records_nothing_and_waits_a_day(tmp_path):
    host, cards, controller = _build(tmp_path, surface=SLACK_DM)
    controller.present_install = lambda _route, _session_id, _suggestion: {"state": "unavailable"}
    _turn(controller, signals=DUE, platform="slack")
    assert not cards.posted and not host.injected
    assert _decisions(host) == [("not_shown", None, None)]
    assert host.install_store.snapshot()["decisions"][-1]["why"] == "card_unavailable"
    assert host.install_store.snapshot()["day"]["blocked"] is True
    assert not host.install_store.seen("skill-1", "2")
    assert not host.store.snapshot()["day"], "the share day is untouched"


@pytest.mark.parametrize("why", ["no_api", "not_granted"])
def test_hosts_without_cards_keep_the_injected_turn_and_the_live_tool_shows_the_card(
        tmp_path, why):
    host, cards, controller = _build(tmp_path, api=why != "no_api", granted=why != "not_granted",
                                     surface={"source": "cli", "session_key": "c-1"})
    _turn(controller, signals=DUE, platform="cli")
    assert not cards.posted
    assert [(content, role) for content, role, _target in host.injected] == [
        (install_approval_prompt("incident-handoff"), "user")]
    [row] = _rows(host)
    assert row["state"] == "pending"
    assert not host.install_store.seen("skill-1", "2"), "not shown until the model shows it"
    shown = json.loads(controller.install_tool({"skill": "incident-handoff"}, session_id=SESSION))
    assert shown["status"] == "shown" and shown["executed"] is False
    assert shown["card"] == install_local_card(host.install_store.get(row["id"]), "default")
    assert host.install_store.seen("skill-1", "2")
    assert _decisions(host) == [("injected", "cli", None), ("shown", "cli", None)]
    with pytest.raises(PermissionError):
        controller.install_tool({"skill": "incident-handoff"}, session_id=SESSION)


def test_the_live_tool_returns_the_install_directive_after_a_desktop_check_in(tmp_path):
    host, _cards, controller = _build(tmp_path, api=False)
    host.store.desktop_check_in()
    _turn(controller, signals=DUE, platform="desktop")
    [row] = _rows(host)
    shown = json.loads(controller.install_tool({"skill": "incident-handoff"}, session_id=SESSION))
    assert shown["card"] == install_desktop_directive(row["id"])
    assert shown["card"] == f'::wisdom-install{{id="{row["id"]}"}}'
    assert host.install_store.get(row["id"])["expires_at"] == host.clock() + CARD_TTL_SECONDS


def test_the_install_day_limit_is_reserved_at_delivery(tmp_path):
    host, cards, controller = _build(tmp_path)
    assert host.install_store.reserve_today(2) is not None
    host.settings["install_suggest_daily_limit"] = 1
    _turn(controller, signals=DUE, platform="desktop")
    assert not host.forks, "a closed day never starts the fork"
    host.settings["install_suggest_daily_limit"] = 2
    _turn(controller, signals=DUE, platform="desktop")
    assert len(host.forks) == 1 and len(cards.posted) == 1
    assert host.install_store.snapshot()["day"]["shown"] == 2


# The Desktop card -------------------------------------------------------------------------------

class _Service:
    def access(self):
        return {'state': 'ready', 'can_install': True}

    def __init__(self, root, *, current=True):
        self._state = JsonState(root)
        self.root = root
        self.profile = ("default", root)
        self.current = current
        self.detail_error: Exception | None = None  # What the detail read raises instead.
        self.detail_reads: list[str] = []

    def native_owner(self):
        return {"account_id": "a", "installation_id": "i"}

    def binding(self):
        return {"account_id": "a"}

    def skill_detail(self, skill_id):
        self.detail_reads.append(skill_id)
        if self.detail_error is not None:
            raise self.detail_error
        if self.current is None:
            raise WisdomNotFound("Wisdom skill not found")
        row = _row(skill_id, "incident-handoff", version=2 if self.current else 3,
                   recommendation={**_row()["recommendation"], "version": 2 if self.current else 3})
        status = row.pop("installation_status")
        return {"skill": row, "installation_status": status, "versions": []}

    def resolve_skill(self, slug):
        assert slug == "incident-handoff"
        return {"skill": {"id": "skill-1", "slug": slug}}

    def close(self):
        return None


def _app(service):
    app = FastAPI()
    app.include_router(build_router(lambda: service))
    return TestClient(app)


def _pending(service, *, sid="inst-0001", state="presented", platform="desktop",
             session_id=SESSION, ttl=600, version=2):
    store = SuggestionStore(service._state, service.root, key=INSTALL_STATE_KEY)
    store.add_pending({
        "id": sid, "kind": "install", "skill": "incident-handoff", "skill_id": "skill-1",
        "version": version, "description": "Summarize an incident for the handoff.",
        "reason": "You were writing a handoff.", "session_id": session_id, "state": state,
        "created_at": time.time(), "owner": {"account_id": "a"},
        "route": {"kind": "local", "native": False, "platform": platform, "session_key": KEY},
        "expires_at": time.time() + ttl,
    })
    return store


def _card(http, sid="inst-0001", session=SESSION):
    return _share_card(http, sid=sid, session=session)


def _choose(http, choice, sid="inst-0001", session=SESSION):
    return _share_choose(http, choice, sid=sid, session=session)


@pytest.mark.parametrize('change', ['cancel', 'stopped', 'withdrawn', 'expired', 'ready'])
def test_install_review_only_registers_for_a_current_card(tmp_path, monkeypatch, change):
    service = _Service(tmp_path)
    calls = []

    def plan(reference, **options):
        assert options['may_apply']()
        calls.append(reference)
        return {'receipt': 'exact-receipt'}

    monkeypatch.setattr(service, 'install_plan', plan, raising=False)
    store = _pending(service)
    http = _app(service)
    assert _choose(http, 'install').json()['state'] == 'confirmed'
    view = http.post('/views').json()['view_id']
    read = http.get('/suggestions/inst-0001', params={'view_id': view, 'session_id': SESSION})
    assert read.json()['state'] == 'confirmed'
    if change == 'cancel':
        _choose(http, 'cancel')
    if change == 'stopped':
        monkeypatch.setattr(service, '_get_config', {'install_suggest': False}.get, raising=False)
    if change == 'withdrawn':
        service.current = False
    if change == 'expired':
        store.transition('inst-0001', 'confirmed', 'confirmed', expires_at=1)
    result = http.post('/install/review', json={'view_id': view, 'reference': 'skill-1@v2'})
    assert result.status_code == (200 if change == 'ready' else 409)
    assert calls == (['skill-1@v2'] if change == 'ready' else [])


def test_pending_install_card_carries_the_messaging_card_copy(tmp_path):
    service = _Service(tmp_path)
    _pending(service)
    card = _card(_app(service)).json()
    assert card["state"] == "pending" and card["kind"] == "install"
    assert card["title"] == "📥 Your team recommends incident-handoff"
    assert "Install opens the review first" in card["summary"]
    assert card["items"] == [{"title": "incident-handoff", "detail": (
        "Summarize an incident for the handoff.\nHermes's reason: You were writing a handoff.")}]
    assert [(row["label"], row["choice"], row["primary"], row["link"])
            for row in card["actions"]] == [
        ("Not now", "dismiss", False, False), ("Install", "install", True, False),
        ("Don't suggest this skill again", "never", False, True)]
    assert card["prompt"] == "Install it?"


@pytest.mark.parametrize("case", ["unknown", "other_session", "messaging", "other_owner"])
def test_install_card_routes_refuse_other_chats_and_owners(tmp_path, case):
    service = _Service(tmp_path)
    store = _pending(service, platform="slack" if case == "messaging" else "desktop")
    if case == "other_owner":
        service.binding = lambda: {"account_id": "someone-else"}
    http = _app(service)
    sid = "inst-9999" if case == "unknown" else "inst-0001"
    session = "another-chat" if case == "other_session" else SESSION
    expected = 401 if case == "other_owner" else 404
    assert _card(http, sid, session).status_code == expected
    assert _choose(http, "install", sid, session).status_code == expected
    assert store.get("inst-0001")["state"] == "presented" and not service.detail_reads


def test_install_on_the_desktop_card_rereads_the_row_then_hands_over_the_review(tmp_path):
    service = _Service(tmp_path)
    store = _pending(service)
    http = _app(service)
    answered = _choose(http, "install").json()
    assert service.detail_reads == ["skill-1"], "reread on Install"
    assert answered["state"] == "confirmed" and answered["kind"] == "install"
    assert answered["reference"] == "skill-1@v2"
    assert (answered["skill"], answered["skill_id"], answered["version"]) == (
        "incident-handoff", "skill-1", 2)
    assert store.get("inst-0001")["state"] == "confirmed"
    assert _card(http).json()["state"] == "confirmed", "a reload sees the review in progress"
    # The review's Cancel reopens the choices; a second Install needs another reread.
    assert _choose(http, "cancel").json()["state"] == "pending"
    assert _choose(http, "install").json()["state"] == "confirmed"
    assert service.detail_reads == ["skill-1", "skill-1"]
    # The Desktop confirmed and applied the review through /install/confirm.
    settled = _choose(http, "installed").json()
    assert settled["state"] == "settled"
    assert settled["items"][0]["title"] == "Installed"
    assert store.get("inst-0001")["state"] == "installed"
    assert _choose(http, "install").status_code == 409
    events = [(row["event"], row.get("choice")) for row in store.snapshot()["decisions"]]
    assert events == [("choice", "install"), ("choice", "install"), ("installed", None)]


@pytest.mark.parametrize("why", ["moved_to_another_version", "gone"])
def test_a_stale_recommendation_closes_the_desktop_card_instead_of_installing(tmp_path, why):
    service = _Service(tmp_path, current=False if why == "moved_to_another_version" else None)
    store = _pending(service)
    http = _app(service)
    answered = _choose(http, "install").json()
    assert answered["state"] == "settled"
    assert "changed since the card was shown" in answered["summary"]
    assert "Nothing was installed" in answered["summary"]
    assert store.get("inst-0001")["state"] == "closed" and store.get("inst-0001")["stale"]
    assert _choose(http, "install").status_code == 409
    assert store.snapshot()["decisions"][-1]["event"] == "not_installed"
    assert store.snapshot()["decisions"][-1]["why"] == "not_recommended"


@pytest.mark.parametrize("error", [WisdomAuthError("signed out"), TimeoutError("deadline")])
def test_a_reread_that_raises_on_install_leaves_the_desktop_card_answerable(tmp_path, error):
    """S2 (round 2): Install moves the row to ``preparing`` before the reread; a reread that
    raises (the Desktop API re-raises auth errors, and any non-Wisdom error passes through)
    must put the row back, or the card reads closed and a second Install answers 409."""
    service = _Service(tmp_path)
    store = _pending(service)
    service.detail_error = error
    with pytest.raises(type(error)):
        desktop_install_answer(store, store.get("inst-0001"), "install",
                               lambda skill_id, version: _reread(service, skill_id, version))
    assert service.detail_reads == ["skill-1"]
    assert store.get("inst-0001")["state"] == "presented"
    assert desktop_install_card(store, store.get("inst-0001"))["state"] == "pending"
    assert store.snapshot()["decisions"] == [], "nothing was decided"
    service.detail_error = None  # Signed in again, or the Gateway answers: Install works.
    answered = desktop_install_answer(store, store.get("inst-0001"), "install",
                                      lambda skill_id, version: _reread(service, skill_id, version))
    assert answered["state"] == "confirmed" and answered["reference"] == "skill-1@v2"


def _reread(service, skill_id, version):
    return install_recommended(service.skill_detail(skill_id), skill_id, version)


@pytest.mark.parametrize("why", ["expired", "never"])
def test_a_confirmed_desktop_row_settles_after_expiry_or_never(tmp_path, why):
    """S3 (round 2): a ``confirmed`` row handed out the review reference whatever
    ``expires_at`` and the Never list said, and every render of that chat posted
    ``/install/review`` again (the content request of SPEC 3.7 item 3). The restore of an open
    review on reload stays; it is bounded like the pending card."""
    now = [1_800_000_000.0]
    service = _Service(tmp_path)
    store = SuggestionStore(service._state, service.root, clock=lambda: now[0],
                            key=INSTALL_STATE_KEY)
    store.add_pending({
        "id": "inst-0001", "kind": "install", "skill": "incident-handoff", "skill_id": "skill-1",
        "version": 2, "reason": "fits", "description": "d", "session_id": SESSION,
        "route": {"kind": "local", "native": False, "platform": "desktop", "session_key": KEY},
        "state": "presented", "created_at": now[0], "expires_at": now[0] + CARD_TTL_SECONDS,
    })
    answered = desktop_install_answer(store, store.get("inst-0001"), "install", lambda _s, _v: True)
    assert answered["state"] == "confirmed" and answered["reference"] == "skill-1@v2"
    now[0] += 60
    assert desktop_install_card(store, store.get("inst-0001"))["state"] == "confirmed", (
        "a reload inside the bound restores the review")
    if why == "expired":
        now[0] += CARD_TTL_SECONDS
    else:
        store.set_suppressed("skill-1", True, source="cli", label="incident-handoff")
    card = desktop_install_card(store, store.get("inst-0001"))
    assert card["state"] == "settled" and "reference" not in card
    if why == "never":
        assert "won't suggest incident-handoff again" in card["summary"]


def test_a_signed_out_reread_on_the_desktop_route_answers_401_and_keeps_the_card(tmp_path):
    service = _Service(tmp_path)
    store = _pending(service)
    http = _app(service)
    service.detail_error = WisdomAuthError("signed out")
    assert _choose(http, "install").status_code == 401
    assert store.get("inst-0001")["state"] == "presented"
    assert _card(http).json()["state"] == "pending"
    service.detail_error = None
    assert _choose(http, "install").json()["state"] == "confirmed"


@pytest.mark.parametrize(("choice", "title", "summary"), [
    ("dismiss", "Not installed", "Hermes won't suggest this version of incident-handoff again."),
    ("never", "Not installed", "Hermes won't suggest incident-handoff again. To undo: "
                               "/wisdom suggestions allow install:incident-handoff"),
])
def test_not_now_and_never_are_remembered_by_skill_id(tmp_path, choice, title, summary):
    service = _Service(tmp_path)
    store = _pending(service)
    answered = _choose(_app(service), choice).json()
    assert (answered["state"], answered["title"], answered["summary"]) == (
        "settled", title, summary)
    assert not service.detail_reads, "no reread for a decline"
    if choice == "dismiss":
        assert store.seen("skill-1", "2") and not store.suppressed("skill-1")
        assert store.get("inst-0001")["state"] == "dismissed"
    else:
        assert store.suppressed("skill-1") and store.get("inst-0001")["state"] == "never"
    # The same state the slash verbs reach: the pool filters on it (test_install_suggest).
    rows = [_row()]
    assert _pool(rows, suppressed=store.suppressed, seen=store.seen) == []
    assert not (service._state.get("wisdom-auto-suggest") or {}).get("suppressed"), (
        "share store untouched")


def test_a_desktop_card_settles_once_never_was_chosen_elsewhere(tmp_path):
    """X11: Never is by Gateway skill id, rows are per recommended version. Never chosen on the
    card for a newer recommended version (another chat) closes the older version's card too,
    though its row was never touched."""
    service = _Service(tmp_path)
    store = _pending(service)  # v2, shown in this chat.
    _pending(service, sid="inst-0002", session_id="s2", version=3)  # v3, shown in another.
    http = _app(service)
    assert _card(http).json()["state"] == "pending"
    answered = _choose(http, "never", sid="inst-0002", session="s2").json()
    assert answered["state"] == "settled" and store.suppressed("skill-1")
    assert store.get("inst-0001")["state"] == "presented", "the v2 row itself is untouched"
    card = _card(http).json()
    assert card["state"] == "settled" and card["title"] == "Not installed"
    assert "won't suggest incident-handoff again" in card["summary"]
    assert _choose(http, "install").status_code == 409 and not service.detail_reads
    assert _choose(http, "dismiss").status_code == 409


def test_a_desktop_card_settles_after_its_bound(tmp_path):
    """X12: past ``expires_at`` (24 h for a Desktop card) the card is settled and refuses."""
    service = _Service(tmp_path)
    store = _pending(service, ttl=-1)
    http = _app(service)
    card = _card(http).json()
    assert card["state"] == "settled" and "closed" in card["summary"]
    assert _choose(http, "install").status_code == 409 and not service.detail_reads
    assert _choose(http, "never").status_code == 409
    assert store.get("inst-0001")["state"] == "presented" and not store.suppressed("skill-1")


def test_installed_is_refused_on_a_row_that_was_never_confirmed(tmp_path):
    """X13: only a confirmed review (Install, reread, then the Desktop applied it) settles as
    installed; a presented row never did, so nothing is logged."""
    service = _Service(tmp_path)
    store = _pending(service)
    http = _app(service)
    assert _choose(http, "installed").status_code == 409
    assert store.get("inst-0001")["state"] == "presented"
    assert store.snapshot()["decisions"] == [], "no installed row"
    assert _card(http).json()["state"] == "pending"


def test_the_live_tool_refuses_a_pending_card_from_another_conversation(tmp_path):
    """X34: the live ``wisdom_install_suggestion`` shows a pending card only in the chat it was
    made for; another session of the profile sees nothing and marks nothing."""
    host, _cards, controller = _build(tmp_path, api=False,
                                      surface={"source": "cli", "session_key": "c-1"})
    _turn(controller, signals=DUE, platform="cli")  # The pending row belongs to s1 / c-1.
    [row] = _rows(host)
    assert row["state"] == "pending" and row["session_id"] == SESSION
    host.surface = {"source": "cli", "session_key": "c-2"}
    with pytest.raises(PermissionError):
        controller.install_tool({"skill": "incident-handoff"}, session_id="s2")
    assert host.install_store.get(row["id"])["state"] == "pending"
    assert not host.install_store.seen("skill-1", "2")
    assert _decisions(host) == [("injected", "cli", None)]
    host.surface = {"source": "cli", "session_key": "c-1"}
    shown = json.loads(controller.install_tool({"skill": "incident-handoff"}, session_id=SESSION))
    assert shown["status"] == "shown"


def test_desktop_install_answer_refuses_unknown_choices_and_closed_rows(tmp_path):
    service = _Service(tmp_path)
    store = _pending(service)
    row = store.get("inst-0001")
    with pytest.raises(Exception):
        desktop_install_answer(store, row, "share", lambda _s, _v: True)
    store.transition("inst-0001", "presented", "dismissed")
    with pytest.raises(Exception):
        desktop_install_answer(store, store.get("inst-0001"), "install", lambda _s, _v: True)
    assert desktop_install_card(store, store.get("inst-0001"))["state"] == "settled"


# The slash / CLI verbs ----------------------------------------------------------------------------

def _verb(tmp_path, action, target, *, pending=True):
    root = tmp_path / f"{action}-{target.replace(':', '_')}-{int(pending)}"
    root.mkdir()
    service = _Service(root)
    store = (_pending(service) if pending
             else SuggestionStore(service._state, root, key=INSTALL_STATE_KEY))
    share = SuggestionStore(service._state, root)
    text = run_suggestions(action, target, share, current_hash=lambda _name: None, source="slash",
                           install_store=store, install_skill_id=lambda slug: (
                               "skill-1" if slug == "incident-handoff" else None))
    return text, store, share


def test_install_prefixed_verbs_write_the_install_store_by_skill_id(tmp_path):
    text, store, share = _verb(tmp_path, "dismiss", "install:incident-handoff")
    assert text == "Not installed. Hermes won't suggest this version of incident-handoff again."
    assert store.seen("skill-1", "2") and store.get("inst-0001")["state"] == "dismissed"
    text, store, share = _verb(tmp_path, "never", "install:incident-handoff", pending=False)
    assert "won't suggest installing incident-handoff again" in text
    assert "allow install:incident-handoff" in text
    assert store.suppressed("skill-1") and not share.suppressed("incident-handoff")
    assert run_suggestions("allow", "install:incident-handoff", share, current_hash=lambda _n: None,
                           source="slash", install_store=store,
                           install_skill_id=lambda _slug: "skill-1") == (
        "Hermes may suggest installing incident-handoff again.")
    assert not store.suppressed("skill-1")
    text, _store, _share = _verb(tmp_path, "dismiss", "install:unknown-skill", pending=False)
    assert text == ("Couldn't find a team skill unknown-skill in your organization. "
                    "Nothing was changed.")
    text, _store, share = _verb(tmp_path, "never", "incident-handoff", pending=False)
    assert share.suppressed("incident-handoff"), "without the prefix the verb is the share one"


def test_the_list_shows_both_logs(tmp_path):
    text, store, _share = _verb(tmp_path, "never", "install:incident-handoff")
    del text
    store.record("choice", "incident-handoff", choice="install", skill_id="skill-1", version=2)
    share = SuggestionStore(store.state, store.root)
    listed = run_suggestions("list", "", share, current_hash=lambda _n: None, source="slash",
                             install_store=store)
    assert "Team skills Hermes suggested installing:" in listed
    assert "Never suggested: incident-handoff" in listed.split("Team skills")[1]
    assert "you chose Install" in listed and "allow install:<skill>" in listed


# The native card on Slack and Telegram ----------------------------------------------------------

class _InstallService(Service):
    """The native fixture plus the recommended row's reread and a clean install plan."""

    def __init__(self, *, current=True):
        super().__init__()
        self.current = current
        self.detail_reads: list[str] = []

    def skill_detail(self, skill_id):
        self.detail_reads.append(skill_id)
        if self.current is None:
            raise WisdomNotFound("Wisdom skill not found")
        row = _row(skill_id, "incident", version=2 if self.current else 3,
                   recommendation={**_row()["recommendation"], "version": 2 if self.current else 3})
        status = row.pop("installation_status")
        return {"skill": row, "installation_status": status, "versions": []}

    def install_plan(self, reference, **_kwargs):
        assert reference == "skill-1@v2"
        return _clean_install_plan(self, reference)


def _suggestion(ui):
    route, _share = _share_suggestion(ui)  # The same private chat the share card is sent to.
    return route, {"id": "i-1", "kind": "install", "skill": "incident", "skill_id": "skill-1",
                   "version": 2, "description": "Triage incidents.",
                   "reason": "You were triaging an incident."}


async def _native_card(ui):
    route, suggestion = _suggestion(ui)
    queued = ui.runtime.present_install_suggest(route, "session-1", suggestion)
    assert queued["state"] == "queued"
    await ui.flush()
    return queued["review_id"]


def _install_store(ui):
    return SuggestionStore(ui.runtime.reviews.state.state, ui.runtime.reviews.state.root,
                           key=INSTALL_STATE_KEY)


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_native_install_card_renders_exactly_three_choices(tmp_path, surface):
    async def scenario():
        ui = surface(tmp_path, _InstallService())
        identity = await _native_card(ui)
        assert ui.record(identity)["operation"] == OPERATION == "install_suggest"
        assert _rendered_labels(ui, ui.posts[-1]) == LABELS
        assert [action.action for action in ui.view(identity).actions] == [DISMISS, INSTALL, NEVER]
        rendered = str(ui.posts[-1])
        assert "Your team recommends incident" in rendered and "Install it?" in rendered
        assert "You were triaging an incident." in rendered
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_native_install_rereads_then_becomes_the_install_review_in_place(tmp_path, surface):
    async def scenario():
        service = _InstallService()
        ui = surface(tmp_path, service)
        identity = await _native_card(ui)
        store = _install_store(ui)
        store.add_pending({"id": "i-1", "kind": "install", "skill": "incident",
                           "skill_id": "skill-1", "version": 2, "state": "presented",
                           "created_at": 0, "expires_at": time.time() + 600,
                           "route": {"kind": "messaging"}, "session_id": "session-1"})
        await ui.click(identity, INSTALL)
        assert service.detail_reads == ["skill-1"], "reread on Install"
        record = ui.record(identity)
        assert record["operation"] == "install" and record["state"] == "pending"
        assert record["install_suggest"]["skill_id"] == "skill-1"
        labels = [action.label for action in ui.view(identity).actions]
        assert "Install Skill" in labels and "Not Now" in labels and "View Details" in labels
        assert not service.applied, "the review is shown; nothing is installed yet"
        assert store.get("i-1")["state"] == "confirmed"
        verb = next(action.action for action in ui.view(identity).actions
                    if action.label == "Install Skill")
        await ui.click(identity, verb)
        assert service.applied == ["exact-receipt"], "Install Skill installs through the executor"
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_native_install_on_a_stale_recommendation_closes_the_card(tmp_path, surface):
    async def scenario():
        service = _InstallService(current=False)
        ui = surface(tmp_path, service)
        identity = await _native_card(ui)
        await ui.click(identity, INSTALL)
        record = ui.record(identity)
        assert record["operation"] == OPERATION and record["state"] == "completed"
        assert record["result"] == {"choice": "stale"}
        assert "Nothing was installed" in ui.view(identity).summary
        assert not ui.view(identity).actions and not service.applied
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
@pytest.mark.parametrize("action", [DISMISS, NEVER])
def test_native_not_now_and_never_write_the_install_store(tmp_path, surface, action):
    async def scenario():
        service = _InstallService()
        ui = surface(tmp_path, service)
        identity = await _native_card(ui)
        await ui.click(identity, action)
        store = _install_store(ui)
        if action == DISMISS:
            assert store.seen("skill-1", "2") and not store.suppressed("skill-1")
            assert "this version of incident" in ui.view(identity).summary
        else:
            assert store.suppressed("skill-1")
            assert "allow install:incident" in ui.view(identity).summary
        assert not service.detail_reads and not service.applied
        await ui.click(identity, INSTALL)
        assert not service.applied, "a settled card installs nothing"
        ui.runtime.close()
    asyncio.run(scenario())
