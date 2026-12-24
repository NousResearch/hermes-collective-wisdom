"""Automatic suggestions from an ordinary turn to the message a person actually receives.

Each case starts where core starts: the ``on_skill_lifecycle``, ``post_tool_call`` and
``post_llm_call`` hooks of ordinary attended turns in a private chat, with core's own
``review_signals``. The session fork is scripted like a model calling the plugin's tool, and
delivery runs through the real native runtime to the offline Slack or Telegram SDK, both with
posted cards (``ctx.post_card``) and on hosts that only allow an injected turn. The assertions
read the SDK payloads: what the person sees. Choices are made by clicking the rendered card.

Each suppressed case also sends an eligible control in the same conditions, so silence comes
from the suppression and not from a broken path. The cadence and daily limits stay at core's
and the plugin's defaults; nothing here raises them.
"""
# pylint: disable=missing-function-docstring,protected-access

from __future__ import annotations

import asyncio
import re

import pytest
from native_test_support import owner
from restoration_support import SlackHarness, TelegramHarness
from test_auto_suggest import DUE
from test_auto_suggest_card import LABELS as SHARE_LABELS, _rendered_labels, _suggestion
from test_auto_suggest_cards import _Cards
from test_auto_suggest_fork import _Host
from test_install_suggest import RECOMMENDED, _InstallHost, _row
from test_install_suggest_cards import LABELS as INSTALL_LABELS, _InstallService
from test_restored_native_flow import Service

from hermes_wisdom_plugin import auto_suggest_card, install_suggest_card
from hermes_wisdom_plugin.auto_suggest import TOOL
from hermes_wisdom_plugin.auto_suggest_host import _install_current, _install_pool
from hermes_wisdom_plugin.card_delivery import CARD_CAPABILITY, CardPoster
from hermes_wisdom_plugin.install_suggest import INSTALL_TOOL

DAY = 24 * 60 * 60
NOT_DUE = {**DUE, "skill_review_due": False}
SURFACES = pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
DELIVERY = pytest.mark.parametrize("by_card", [True, False], ids=["card", "injected_turn"])
SHARE_ASK = "Share it with your team?"


class _Gateway:
    """What the host's install pool and reread use: the owner, the listing and one row."""

    def __init__(self, rows):
        self.rows = rows
        self.reads = 0

    @staticmethod
    def binding():
        return owner()  # The same account the private chat's native service answers for.

    def search_skills(self, **_kwargs):
        self.reads += 1
        return [dict(row) for row in self.rows]

    def skill_detail(self, skill_id):
        row = dict(next(row for row in self.rows if row["id"] == skill_id))
        return {"skill": row, "installation_status": row.pop("installation_status"),
                "versions": []}

    @staticmethod
    def close():
        return None


class _PoolRuntime:  # pylint: disable=too-few-public-methods
    """The runtime surface ``auto_suggest_host._install_pool`` uses; its filter is real."""

    def __init__(self, gateway, root):
        self.gateway = gateway
        self.root = root

    def _service(self):
        return self.gateway

    @staticmethod
    def _close_service(service):
        service.close()


class _Chat:  # pylint: disable=too-many-instance-attributes
    """One private chat: the native SDK, the fork host and the controller, on shared state."""

    def __init__(self, tmp_path, surface, by_card, *, installs=False):
        self.ui = surface(tmp_path, _InstallService() if installs else Service())
        route, _ = _suggestion(self.ui)
        self.host = (_InstallHost if installs else _Host)(tmp_path)
        self.host.surface = dict(route)
        self.host.facts["deploy"]["owner"] = owner()  # Every real candidate carries its owner.
        if by_card:
            self.host.granted.add(CARD_CAPABILITY)
        self.cards: dict[str, list[str]] = {}
        self.answered = 0
        changes = {
            "present": self._recorded("auto_suggest", self.ui.runtime.present_auto_suggest),
            "native_available": lambda platform: platform == self.ui.caller.platform,
            "cards": CardPoster(_Cards() if by_card else None,
                                lambda name: name in self.host.granted),
        }
        self.gateway = None
        if installs:
            self.gateway = _Gateway([_row()])
            runtime = _PoolRuntime(self.gateway, tmp_path)
            changes["install_pool"] = _install_pool(runtime, self.host.install_store)
            changes["install_current"] = _install_current(runtime)
            changes["present_install"] = self._recorded(
                "install_suggest", self.ui.runtime.present_install_suggest)
        self.controller = self.host.build(**changes)

    def _recorded(self, operation, present):
        def recorded(route, session_id, suggestion):
            queued = present(route, session_id, suggestion)
            self.cards.setdefault(operation, []).append(queued.get("review_id"))
            return queued
        return recorded

    async def turn(self, *, learned=(), signals=None, tools=3):
        """What core calls during and after one attended turn, then the native send.

        ``signals`` is core's ``review_signals``; omitted, the skill review is due.
        """
        signals = DUE if signals is None else signals
        for name, action in learned:
            self.controller.on_skill_lifecycle(action=action, skill_name=name,
                                               provenance="agent_created", session_id="s1")
        for _ in range(tools):
            self.controller.on_tool_call(session_id="s1", tool_name="terminal")
        self.controller.on_llm_call(session_id="s1", side_question_token="tok",
                                    platform=self.ui.caller.platform, review_signals=signals)
        self._live_model_answers()
        await self.ui.flush()

    def _live_model_answers(self):
        """Without cards, the next live turn calls the tool the injected turn names."""
        handlers = {TOOL: self.controller.tool, INSTALL_TOOL: self.controller.install_tool}
        for content, _role, _target in self.host.injected[self.answered:]:
            match = re.search(r'Call the (\w+) tool with skill "([^"]+)"', content)
            assert match is not None, content
            handlers[match.group(1)]({"skill": match.group(2)}, session_id="s1")
        self.answered = len(self.host.injected)

    def received(self, since=0):
        """The rendered messages the person received, after the first ``since``."""
        return [str(payload) for payload in self.ui.posts[since:]]

    async def choose(self, operation, choice):
        [record_id] = self.cards[operation]
        assert self.ui.record(record_id)["operation"] == operation
        await self.ui.click(record_id, choice)

    def close(self):
        self.controller.close()
        self.ui.runtime.close()


def _shown(store):
    return [row["skill"] for row in store.snapshot()["decisions"] if row["event"] == "shown"]


# Share suggestions -----------------------------------------------------------------------------

@SURFACES
@DELIVERY
def test_an_eligible_share_suggestion_reaches_the_person_as_one_card(tmp_path, surface, by_card):
    async def scenario():
        chat = _Chat(tmp_path, surface, by_card)
        await chat.turn(learned=[("incident", "created")])
        assert len(chat.host.forks) == 1 and "incident" in chat.host.forks[0]["prompt"]
        [message] = chat.received()
        assert SHARE_ASK in message and "incident" in message
        assert "Teams review often." in message, "Hermes's reason is in the card"
        assert _rendered_labels(chat.ui, chat.ui.posts[0]) == SHARE_LABELS
        assert len(chat.host.injected) == int(not by_card)
        assert _shown(chat.host.store) == ["incident"]
        chat.close()
    asyncio.run(scenario())


@SURFACES
def test_turns_that_are_not_due_send_nothing_until_core_says_review_is_due(tmp_path, surface):
    """The fire point is core's own skill review decision, not a plugin turn count."""
    async def scenario():
        chat = _Chat(tmp_path, surface, True)
        for _ in range(20):  # Many ordinary turns with many tool calls, none due.
            await chat.turn(learned=[("incident", "created")], signals=NOT_DUE, tools=15)
        assert not chat.host.forks and not chat.ui.posts
        await chat.turn(tools=0)  # Control: the first due turn.
        assert len(chat.host.forks) == 1 and len(chat.received()) == 1
        chat.close()
    asyncio.run(scenario())


@SURFACES
@DELIVERY
@pytest.mark.parametrize("choice", [auto_suggest_card.NEVER, auto_suggest_card.DISMISS],
                         ids=["never", "not_now"])
def test_a_declined_share_suggestion_is_not_sent_again_while_others_still_are(
    tmp_path, surface, by_card, choice,
):
    async def scenario():
        chat = _Chat(tmp_path, surface, by_card)
        chat.host.fork_script = [{"skill": "incident", "reason": "Teams review often."},
                                 {"skill": "deploy", "reason": "Releases happen weekly."}]
        await chat.turn(learned=[("incident", "created")])
        assert len(chat.received()) == 1
        await chat.choose("auto_suggest", choice)
        after_choice = len(chat.ui.posts)

        chat.host.clock.now += DAY  # A new day: the daily limit is open again.
        if choice == auto_suggest_card.NEVER:  # Never holds even for a changed skill.
            chat.host.facts["incident"]["content_hash"] = "sha-i2"
        await chat.turn(learned=[("incident", "patched"), ("deploy", "created")])
        assert "incident" not in chat.host.forks[-1]["prompt"], "a declined skill is not offered"
        assert isinstance(chat.host.fork_results[-2], PermissionError), (
            "a fork that names the declined skill anyway is refused")
        [received] = chat.received(after_choice)
        assert "Ship a release." in received and "Releases happen weekly." in received
        assert SHARE_ASK in received and "deploy" not in received, "show the benefit, not the slug"
        assert "incident" not in received
        assert _shown(chat.host.store) == ["incident", "deploy"]
        chat.close()
    asyncio.run(scenario())


@SURFACES
@DELIVERY
def test_a_second_eligible_share_waits_for_the_next_day(tmp_path, surface, by_card):
    """The default limit is one share card per day; this proves it and does not raise it."""
    async def scenario():
        chat = _Chat(tmp_path, surface, by_card)
        chat.host.fork_script = [{"skill": "incident", "reason": "Teams review often."},
                                 {"skill": "deploy", "reason": "Releases happen weekly."}]
        await chat.turn(learned=[("incident", "created")])
        assert len(chat.received()) == 1 and "incident" in chat.received()[0]
        await chat.turn(learned=[("deploy", "created")])
        assert len(chat.host.forks) == 1, "a closed day starts no fork"
        assert len(chat.ui.posts) == 1, "and sends nothing"
        chat.host.clock.now += DAY
        await chat.turn()
        [received] = chat.received(1)
        assert "Ship a release." in received and SHARE_ASK in received
        assert _shown(chat.host.store) == ["incident", "deploy"]
        chat.close()
    asyncio.run(scenario())


# Install suggestions ---------------------------------------------------------------------------

@SURFACES
@DELIVERY
def test_an_eligible_install_suggestion_reaches_the_person_as_one_card(
    tmp_path, surface, by_card,
):
    async def scenario():
        chat = _Chat(tmp_path, surface, by_card, installs=True)
        chat.host.fork_script = []  # Nothing local to share: only the recommended team skill.
        await chat.turn()
        assert chat.gateway.reads == 1
        assert "incident-handoff (v2)" in chat.host.forks[0]["prompt"]
        [message] = chat.received()
        assert "Your team recommends incident-handoff" in message and "Install it?" in message
        assert "You were writing a handoff." in message
        assert _rendered_labels(chat.ui, chat.ui.posts[0]) == INSTALL_LABELS
        assert len(chat.host.injected) == int(not by_card)
        assert _shown(chat.host.install_store) == ["incident-handoff"]
        chat.close()
    asyncio.run(scenario())


@SURFACES
@DELIVERY
@pytest.mark.parametrize("choice", [install_suggest_card.NEVER, install_suggest_card.DISMISS],
                         ids=["never", "not_now"])
def test_a_declined_install_suggestion_is_not_sent_again_while_others_still_are(
    tmp_path, surface, by_card, choice,
):
    async def scenario():
        chat = _Chat(tmp_path, surface, by_card, installs=True)
        chat.host.fork_script = []
        await chat.turn()
        assert len(chat.received()) == 1
        await chat.choose("install_suggest", choice)
        after_choice = len(chat.ui.posts)

        chat.host.clock.now += DAY
        if choice == install_suggest_card.NEVER:  # Never holds for a newer recommendation.
            chat.gateway.rows[0] = _row(version=3, recommendation={**RECOMMENDED, "version": 3})
        chat.gateway.rows.append(_row("skill-2", "release-notes",
                                      description="Draft release notes."))
        chat.host.install_script = [
            {"skill": "incident-handoff", "reason": "Handoffs again."},
            {"skill": "release-notes", "reason": "You shipped a release."}]
        await chat.turn()
        prompt = chat.host.forks[-1]["prompt"]
        assert "incident-handoff" not in prompt and "release-notes (v2)" in prompt
        assert isinstance(chat.host.install_results[-2], PermissionError), (
            "a fork that names the declined skill anyway is refused")
        [received] = chat.received(after_choice)
        assert "Your team recommends release-notes" in received, "the control is delivered"
        assert "incident-handoff" not in received
        chat.close()
    asyncio.run(scenario())


@SURFACES
@DELIVERY
def test_a_second_eligible_install_waits_for_the_next_day(tmp_path, surface, by_card):
    """The install limit is its own, also one card per day by default; it is not raised."""
    async def scenario():
        chat = _Chat(tmp_path, surface, by_card, installs=True)
        chat.host.fork_script = []
        chat.host.install_script = [
            {"skill": "incident-handoff", "reason": "You were writing a handoff."},
            {"skill": "release-notes", "reason": "You shipped a release."}]
        await chat.turn()
        [first] = chat.received()
        assert "Your team recommends incident-handoff" in first
        chat.gateway.rows.append(_row("skill-2", "release-notes",  # Recommended later today.
                                      description="Draft release notes."))
        await chat.turn()
        assert len(chat.host.forks) == 1, "a closed install day starts no fork"
        assert len(chat.ui.posts) == 1 and chat.gateway.reads == 1, "and reads no pool"
        chat.host.clock.now += DAY
        await chat.turn()
        [received] = chat.received(1)
        assert "Your team recommends release-notes" in received
        chat.close()
    asyncio.run(scenario())
