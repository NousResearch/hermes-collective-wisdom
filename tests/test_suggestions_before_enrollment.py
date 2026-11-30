"""Local suggestion authority before enrollment, through the real host adapter."""
# pylint: disable=missing-function-docstring,protected-access
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from installed_test_support import JsonState
from test_account import NOW, Reader, snapshot
from test_auto_suggest import DUE

from hermes_wisdom_plugin import auto_suggest_host, runtime, top_skills
from hermes_wisdom_plugin.account import HermesAccountAdapter
from hermes_wisdom_plugin.auto_suggest import DESKTOP_CHECK_IN_TTL, SuggestionStore
from hermes_wisdom_plugin.runtime import InvocationService


def _host(tmp_path, monkeypatch):
    profile = ("work", tmp_path)
    reader = Reader(snapshot(profile_home=str(tmp_path), scopes=("wisdom:read",)))
    state = JsonState(tmp_path)
    monkeypatch.setattr(runtime, "current_profile", lambda: profile)
    monkeypatch.setattr(HermesAccountAdapter, "current", classmethod(
        lambda cls: cls(reader(), reader, clock=lambda: NOW)))
    skill = tmp_path / "skills" / "incident"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: incident\ndescription: Review incidents.\n---\n# Incident\n")
    facts = top_skills.TopSkill("incident", "Review incidents.", 4, 2, None, False)
    monkeypatch.setattr(top_skills, "owner_skill", lambda *_a, **_k: (facts, skill))
    monkeypatch.setattr(top_skills, "collect_top_skills", lambda *_a, **_k: SimpleNamespace(
        items=[facts]))
    services = []

    def service():
        value = InvocationService(tmp_path, profile, state=state)
        services.append(value)
        return value

    posted = []
    ctx = SimpleNamespace(state=state, has_capability=lambda _name: True,
                          post_card=lambda card, **kw: posted.append((card, kw)) or {"ok": True})
    host = SimpleNamespace(root=tmp_path, _service=service,
                           _close_service=lambda value: value.close(),
                           native=SimpleNamespace(auto_suggest_available=lambda _p: False,
                                                  present_auto_suggest=lambda *_a: None))
    monkeypatch.setattr(auto_suggest_host, "host_session", lambda: {
        "source": "desktop", "session_key": "chat-1"})
    controller = auto_suggest_host.build(ctx, host, profile, lambda _key, default: default)
    controller.start = lambda work: work()
    controller.store.desktop_check_in()
    return controller, reader, services, posted, state


def _run(controller):
    controller.on_skill_lifecycle(action="created", skill_name="incident",
                                  provenance="agent_created", session_id="session-1")
    controller.on_llm_call(platform="desktop", session_id="session-1",
                           side_question_token="token", review_signals=DUE)


def test_read_entitled_owner_gets_a_local_card_without_enrollment(tmp_path, monkeypatch):
    controller, _reader, services, posted, state = _host(tmp_path, monkeypatch)
    controller.side_question = lambda *_a, **_k: '{"share": true, "reason": "Useful to the team"}'
    _run(controller)
    assert len(posted) == 1
    [row] = list(SuggestionStore(state, tmp_path).snapshot()["pending"].values())
    assert row["owner"]["account_id"] == "user-1"
    assert "installation_id" not in row["owner"]
    assert all(value.client is None and value._local_identity() is None for value in services)
    assert state.get("wisdom-core") is None


@pytest.mark.parametrize("change", ["account", "org", "revoked", "signed_out", "profile"])
@pytest.mark.parametrize("when", ["inspection", "verdict"])
def test_owner_change_never_posts_a_candidate(tmp_path, monkeypatch, change, when):
    controller, reader, _services, posted, _state = _host(tmp_path, monkeypatch)

    def switch():
        if change == "profile":
            monkeypatch.setattr(runtime, "current_profile", lambda: ("other", tmp_path / "other"))
        else:
            changes = {"account": {"account_id": "other"}, "org": {"organization_id": "other"},
                       "revoked": {"scopes": ()}, "signed_out": {"expires_at": NOW - 1}}
            reader.value = replace(reader.value, **changes[change])

    if when == "inspection":
        original = top_skills.collect_top_skills

        def rank(*args, **kwargs):
            switch()
            return original(*args, **kwargs)

        monkeypatch.setattr(top_skills, "collect_top_skills", rank)
    controller.side_question = Mock(side_effect=lambda *_a, **_k: (
        switch() if when == "verdict" else None) or '{"share": true}')
    _run(controller)
    assert not posted
    if when == "inspection":
        controller.side_question.assert_not_called()


@pytest.mark.parametrize("scopes", [(), ("wisdom:install",), ("wisdom:publish",)])
def test_no_read_entitlement_never_asks_the_model(tmp_path, monkeypatch, scopes):
    controller, reader, _services, posted, _state = _host(tmp_path, monkeypatch)
    reader.value = replace(reader.value, scopes=scopes)
    controller.side_question = Mock(return_value='{"share": true}')
    _run(controller)
    controller.side_question.assert_not_called()
    assert not posted


@pytest.mark.parametrize("gate", ["disabled_half", "expired_half", "daily_zero", "auto_false",
                                    "background_off", "never", "no_conversation"])
def test_unenrolled_default_on_preserves_explicit_stops(tmp_path, monkeypatch, gate):
    controller, _reader, _services, posted, state = _host(tmp_path, monkeypatch)
    controller.side_question = Mock(return_value='{"share": true}')
    if gate == "disabled_half":
        controller.store.desktop_check_in(ttl=0)
    elif gate == "expired_half":
        clock = controller.store.clock
        now = clock()
        controller.store.clock = lambda: now + DESKTOP_CHECK_IN_TTL + 1
    elif gate in {"daily_zero", "auto_false"}:
        settings = ({"auto_suggest_daily_limit": 0} if gate == "daily_zero"
                    else {"auto_suggest": False})
        controller.setting = lambda key, default=None: settings.get(key, default)
    elif gate == "background_off":
        controller.on_skill_lifecycle(action="created", skill_name="incident",
                                      provenance="agent_created", session_id="session-1")
        controller.on_llm_call(platform="desktop", session_id="session-1",
            side_question_token="token", review_signals={**DUE, "background_review_enabled": False})
        controller.side_question.assert_not_called()
        return
    elif gate == "never":
        controller.store.set_suppressed("incident", True, source="desktop")
    else:
        monkeypatch.setattr(auto_suggest_host, "host_session", lambda: {"source": "desktop"})
    _run(controller)
    assert not posted
    assert state.get("wisdom-core") is None
    if gate != "no_conversation":
        controller.side_question.assert_not_called()
