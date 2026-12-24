"""The pending share suggestion explains itself before it asks.

It opens with helping teammates, then says what the skill does, why Hermes suggests it and
why it came up now (what Hermes recorded: the session action and the load count, never a
claim that a load worked or an edit improved anything). The raw skill name is not part of
the story; the question and the same three choices come last. Only facts already on the
suggestion are shown, and the model-visible text card is unchanged.
"""
# pylint: disable=missing-function-docstring
import json
import time

import pytest
from installed_test_support import JsonState
from test_auto_suggest import DUE, YES, _Fake
from test_auto_suggest_fork import _Host, _learn, _turn

from hermes_wisdom_plugin.auto_suggest import (
    SuggestionStore, fork_prompt, local_card, verdict_prompt,
)
from hermes_wisdom_plugin.auto_suggest_card import (
    DISMISS, NEVER, QUESTION, SHARE, auto_suggest_view, card_plan, desktop_card,
)
from hermes_wisdom_plugin.install_suggest_card import install_card_plan, install_suggest_view
from hermes_wisdom_plugin.native_slack import blocks
from hermes_wisdom_plugin.native_telegram import plain_html

ROW = {"id": "s-1", "skill": "incident-notes", "description": "Review incident notes.",
       "reason": "Teammates handle incidents every week.", "content_hash": "sha-1"}


SUMMARY = "Your teammates could reuse this approach instead of starting from scratch."


def _view(**row):
    return auto_suggest_view({"state": "pending", "plan": card_plan({**ROW, **row})})


def test_story_card_leads_with_the_team_and_leaves_the_raw_name_out():
    view = _view(action="loaded", uses=7)
    assert view.title == "📤 Something that could help your team"
    assert view.summary == SUMMARY
    assert [(item.title, item.detail) for item in view.items] == [
        ("What it does", "Review incident notes."),
        ("Why Hermes suggests it", "Teammates handle incidents every week."),
        ("Why now", "Hermes loaded it in this session. It has been loaded 7 times so far."),
    ]
    story = view.title + view.summary + "".join(i.title + i.detail for i in view.items)
    assert "incident-notes" not in story and "skill" not in story.casefold()
    assert all(item.literal_detail for item in view.items)
    assert view.prompt == QUESTION == "Share it with your team?"
    assert view.to_text().rstrip().endswith(QUESTION)
    assert [(a.label, a.action) for a in view.actions] == [
        ("Not now", DISMISS), ("Share", SHARE), ("Don't ask again for this skill", NEVER)]
    text = view.to_text()
    assert "\u2014" not in text and ";" not in text and "Hermes's reason" not in text


@pytest.mark.parametrize("row, expected", [
    ({"action": "created"}, "It was created in this session."),
    ({"action": "patched", "uses": 1},
     "It was changed in this session. It has been loaded once so far."),
    ({"action": "edited", "uses": 0}, "It was changed in this session."),
    ({"action": "loaded", "uses": 2},
     "Hermes loaded it in this session. It has been loaded 2 times so far."),
    ({"uses": 3}, "It has been loaded 3 times so far."),
])
def test_why_now_states_only_the_usage_hermes_recorded(row, expected):
    detail = dict((item.title, item.detail) for item in _view(**row).items)["Why now"]
    assert detail == expected
    # A load is not a successful use and an edit is not an improvement.
    assert not any(word in detail for word in ("used", "improved", "You "))


@pytest.mark.parametrize("row", [
    {}, {"uses": 0}, {"uses": True}, {"uses": -2}, {"uses": "7"}, {"action": "deleted"},
    {"action": ["loaded"]},
])
def test_no_or_unreadable_usage_shows_no_why_now(row):
    titles = [item.title for item in _view(**row).items]
    assert titles == ["What it does", "Why Hermes suggests it"]


def test_missing_description_and_reason_are_left_out_not_invented():
    # Nothing else says what it is, so its name is shown in words, never as the raw slug.
    view = _view(description="", reason="")
    assert [(item.title, item.detail) for item in view.items] == [
        ("What it is", "Incident notes")]
    assert view.prompt == QUESTION and len(view.actions) == 3


def test_slack_and_telegram_render_the_story_in_order_with_the_question_last():
    view = _view(action="created")
    rendered = json.dumps(blocks(view, "r1"))
    order = ["Something that could help your team", "What it does",
             "Why Hermes suggests it", "Why now", QUESTION]
    assert [rendered.index(part) for part in order] == sorted(
        rendered.index(part) for part in order)
    telegram = plain_html(view)
    assert [telegram.index(part) for part in order] == sorted(
        telegram.index(part) for part in order)


def test_desktop_card_carries_the_same_story(tmp_path):
    store = SuggestionStore(JsonState(tmp_path), tmp_path)
    row = {**ROW, "action": "loaded", "uses": 7, "state": "presented",
           "expires_at": time.time() + 600}
    card = desktop_card(store, row)
    assert card["state"] == "pending"
    assert card["title"] == "📤 Something that could help your team"
    assert [item["title"] for item in card["items"]] == [
        "What it does", "Why Hermes suggests it", "Why now"]
    assert card["prompt"] == QUESTION
    assert [action["choice"] for action in card["actions"]] == ["dismiss", "share", "never"]


def test_install_card_keeps_its_own_copy():
    view = install_suggest_view({"state": "pending", "plan": install_card_plan({
        "id": "i-1", "skill": "incident-handoff", "skill_id": "sk", "version": "1",
        "description": "Summarize an incident for the handoff.",
        "reason": "You were writing a handoff."})})
    assert [(item.title, item.detail) for item in view.items] == [(
        "incident-handoff",
        "Summarize an incident for the handoff.\nHermes's reason: You were writing a handoff.")]


def test_fork_suggestion_records_the_owner_usage_on_its_row(tmp_path):
    host = _Host(tmp_path)
    controller = host.build()
    _learn(controller, action="loaded")
    host.facts["incident"]["top"] = True
    _turn(controller, signals=DUE)
    latest = host.store.latest("incident")
    assert latest is not None and (latest["action"], latest["uses"]) == ("loaded", 4)
    shown = json.loads(controller.tool({"skill": "incident"}, session_id="s1"))
    # The model-visible text card is unchanged: no usage evidence is added to it.
    assert shown["card"] == local_card(latest, "default")
    assert "used" not in shown["card"].split("Choose one:")[0]


def test_side_question_suggestion_records_the_owner_usage_on_its_row(tmp_path):
    host = _Fake(tmp_path)
    assert host.answer == YES
    controller = host.controller()
    controller.on_skill_lifecycle(action="created", skill_name="incident",
                                  provenance="agent_created", session_id="s1")
    controller.on_llm_call(session_id="s1", side_question_token="tok", platform="cli",
                           review_signals=DUE)
    latest = host.store.latest("incident")
    assert latest is not None and (latest["action"], latest["uses"]) == ("created", 4)


REASON_ASK = ("the concrete lesson or method it captures and what it saves them working out "
              "from scratch")
CANDIDATE = {"name": "incident", "description": "Review notes.", "uses": 4, "edits": 1,
             "action": "patched", "content_hash": "secret-hash"}


def test_fork_prompt_asks_for_a_concrete_lesson_a_teammate_would_reuse():
    prompt = fork_prompt([CANDIDATE])
    assert REASON_ASK in prompt and "not the skill name or general praise" in prompt
    assert "secret-hash" not in prompt
    # Same inputs as before: only the wording of the reason request changed.
    assert prompt.count("Review notes.") == 1 and "(4 uses, 1 edits)" in prompt


def test_verdict_prompt_asks_for_the_same_lesson_with_the_same_inputs():
    prompt = verdict_prompt(CANDIDATE)
    assert REASON_ASK in prompt and "not the skill name or general praise" in prompt
    assert prompt.splitlines()[-1] == (
        'Reply with exactly: {"share": true or false, "reason": "<one short line>"}')
    assert "secret-hash" not in prompt and "Usage: 4 uses, 1 edits" in prompt


def test_install_section_of_the_fork_prompt_keeps_its_own_reason_request():
    prompt = fork_prompt([], [{"name": "handoff", "description": "Write handoffs."}])
    assert REASON_ASK not in prompt
