"""Read-only local device summary in ``hermes wisdom status --json``."""
# pylint: disable=missing-function-docstring

from __future__ import annotations

import argparse
import json

import pytest
from installed_test_support import JsonState

from hermes_wisdom_plugin import runtime
from hermes_wisdom_plugin.auto_suggest import _MAX_DECISIONS, SuggestionStore
from hermes_wisdom_plugin.commands import build_parser, run_cli
from hermes_wisdom_plugin.device_summary import summarize
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin.install_suggest import INSTALL_STATE_KEY
from hermes_wisdom_plugin.installed_state import InstalledState
from hermes_wisdom_plugin.runtime import InvocationService

SECRET_NAMES = ("private-notes-skill", "team-skill-slug", "gw-skill-id-123", "op-secret-id")


def _share_log(state, root):
    store = SuggestionStore(state, root)
    for event, detail in (
        ("candidate", {}), ("asked", {}), ("verdict", {"share": True}),
        ("injected", {"surface": "cli"}), ("shown", {"surface": "cli"}),
        ("shown", {"surface": "slack", "via": "card", "uncertain": True}),
        ("not_shown", {"why": "daily_limit"}), ("not_shown", {"why": "daily_limit"}),
        ("not_shown", {"why": "stale"}),
        ("choice", {"choice": "share", "source": "desktop"}),
        ("future_event", {}),
    ):
        store.record(event, SECRET_NAMES[0], **detail)
    store.dismiss(SECRET_NAMES[0], "hash-1", source="cli")
    store.set_suppressed(SECRET_NAMES[0], True, source="cli")
    store.set_suppressed(SECRET_NAMES[0], False, source="cli")
    return store


def _install_log(state, root):
    store = SuggestionStore(state, root, key=INSTALL_STATE_KEY)
    slug, skill_id = SECRET_NAMES[1], SECRET_NAMES[2]
    for event, detail in (
        ("shown", {"surface": "desktop", "via": "card"}),
        ("shown", {"surface": "telegram"}),
        ("choice", {"choice": "install", "source": "desktop"}),
        ("installed", {"source": "desktop"}),
        ("not_installed", {"why": "not_recommended"}),
        ("not_shown", {"why": "not_recommended"}),
    ):
        store.record(event, slug, skill_id=skill_id, version=3, **detail)
    store.dismiss(skill_id, "3", source="desktop", label=slug)
    return store


def _journal(state, root):
    store = InstalledState(state, root)
    owner = {"installation_id": "inst", "account_id": "acct", "organization_id": "org"}
    cases = (
        ("install", {"installed": True}), ("install", {"installed": False, "rejected": True}),
        ("update", {"updated": True}), ("update", {"updated": False, "rejected": True}),
        ("uninstall", {"uninstalled": True}), ("install", {"installed": False}),
    )
    for index, (kind, result) in enumerate(cases):
        operation = store.begin(kind, f"{SECRET_NAMES[2]}-{index}", {"owner": owner})
        store.finish(operation, {**result, "skill_id": SECRET_NAMES[2]}, stage="complete")
    store.begin("install", SECRET_NAMES[3], {"owner": owner})
    return store


def _records(section):
    groups = ("delivery", "choices", "outcomes", "checks")
    total = section["other_events"]
    for group in groups:
        for key, value in (section.get(group) or {}).items():
            if key != "shown_uncertain":  # A subset of shown, never added again.
                total += sum(value.values()) if isinstance(value, dict) else value
    return total


def test_summary_separates_delivery_choices_and_outcomes(tmp_path):
    state = JsonState(tmp_path)
    share, install, journal = (_share_log(state, tmp_path), _install_log(state, tmp_path),
                               _journal(state, tmp_path))
    summary = summarize(share.snapshot(), install.snapshot(), state.get("installed-core"))
    assert journal.pending_operations()

    shares = summary["share_suggestions"]
    assert shares["delivery"] == {
        "shown": 2, "shown_uncertain": 1, "chat_turns_started": 1,
        "not_shown": {"daily_limit": 2, "stale": 1},
    }
    assert shares["choices"] == {"share": 1, "dismiss": 1, "never": 1, "allow": 1}
    assert shares["outcomes"] is None
    assert shares["checks"] == {"candidate": 1, "asked": 1, "not_asked": 0, "verdict": 1}
    assert shares["other_events"] == 1
    assert shares["window"]["records"] == 14 == _records(shares)
    assert shares["window"]["complete"] is True

    installs = summary["install_suggestions"]
    assert installs["delivery"] == {"shown": 2, "shown_uncertain": 0, "chat_turns_started": 0,
                                    "not_shown": {"not_recommended": 1}}
    assert installs["choices"] == {"install": 1, "dismiss": 1}
    assert installs["outcomes"] == {"installed": 1, "not_installed": {"not_recommended": 1}}
    assert installs["window"]["records"] == 7 == _records(installs)

    operations = summary["operations"]
    assert operations["install"] == {"pending": 1, "succeeded": 1, "refused": 1, "other": 1}
    assert operations["update"] == {"pending": 0, "succeeded": 1, "refused": 1, "other": 0}
    assert operations["uninstall"] == {"pending": 0, "succeeded": 1, "refused": 0, "other": 0}
    assert operations["window"]["records"] == 7
    assert operations["window"]["limit"] is None
    assert summary["scope"] == "this_profile" and summary["sent"] is False


def test_summary_names_no_skill_session_or_operation(tmp_path):
    state = JsonState(tmp_path)
    _share_log(state, tmp_path)
    _install_log(state, tmp_path)
    _journal(state, tmp_path)
    text = json.dumps(summarize(state.get("wisdom-auto-suggest"),
                                state.get(INSTALL_STATE_KEY), state.get("installed-core")))
    assert not [name for name in SECRET_NAMES if name in text]
    assert "acct" not in text and "inst\"" not in text


def test_summary_marks_a_full_log_as_possibly_truncated_and_empty_state_as_none(tmp_path):
    store = SuggestionStore(JsonState(tmp_path), tmp_path)
    for _ in range(_MAX_DECISIONS + 5):
        store.record("shown", "skill")
    window = summarize(store.snapshot(), None, None)["share_suggestions"]["window"]
    assert window == {"records": _MAX_DECISIONS, "limit": _MAX_DECISIONS, "complete": False,
                      "first_at": window["first_at"], "last_at": window["last_at"]}
    empty = summarize(None, None, None)
    assert empty["install_suggestions"]["window"]["records"] == 0
    assert empty["install_suggestions"]["window"]["complete"] is True
    assert empty["operations"]["install"] == {"pending": 0, "succeeded": 0, "refused": 0,
                                              "other": 0}


def test_unreadable_section_is_reported_unknown_not_guessed():
    summary = summarize({"version": 1, "decisions": "garbage"}, {"version": 2},
                        {"version": 1, "operations": ["bad"]})
    assert summary["share_suggestions"] == {"state": "unknown", "reason": "unreadable"}
    assert summary["install_suggestions"]["window"]["records"] == 0
    assert summary["operations"] == {"state": "unknown", "reason": "unreadable"}


def _service(tmp_path, monkeypatch):
    profile = ("default", tmp_path)
    monkeypatch.setattr(runtime, "current_profile", lambda: profile)
    state = JsonState(tmp_path)
    return InvocationService(tmp_path, profile, state=state), state


def test_service_summary_reads_local_state_only_and_writes_nothing(tmp_path, monkeypatch):
    service, state = _service(tmp_path, monkeypatch)
    _share_log(state, tmp_path)
    _install_log(state, tmp_path)
    _journal(state, tmp_path)
    before = state.path.read_bytes()
    summary = service.device_summary()
    assert summary["share_suggestions"]["choices"]["share"] == 1
    assert summary["operations"]["install"]["pending"] == 1
    assert state.path.read_bytes() == before
    assert service.client is None and service.account is None


def test_service_summary_is_fenced_to_its_profile(tmp_path, monkeypatch):
    service, _state = _service(tmp_path, monkeypatch)
    monkeypatch.setattr(runtime, "current_profile", lambda: ("other", tmp_path / "other"))
    with pytest.raises(WisdomAuthError):
        service.device_summary()


def test_service_summary_refuses_a_profile_switch_during_the_read(tmp_path, monkeypatch):
    service, state = _service(tmp_path, monkeypatch)
    read = state.get

    def switching(key, default=None):
        monkeypatch.setattr(runtime, "current_profile", lambda: ("other", tmp_path / "other"))
        return read(key, default)

    monkeypatch.setattr(state, "get", switching)
    with pytest.raises(WisdomAuthError):
        service.device_summary()


class _StatusService:  # pylint: disable=too-few-public-methods
    def __init__(self, summary=True):
        self.calls = []
        if summary:
            self.device_summary = lambda: self.calls.append("device_summary") or {"scope": "x"}

    def access(self):
        return {"state": "signed_out", "can_install": False, "can_publish": False}


def _status_args(*extra):
    parser = argparse.ArgumentParser(prog="hermes wisdom")
    build_parser(parser)
    return parser.parse_args(["status", *extra])


def test_status_json_adds_the_summary_and_text_status_is_unchanged(capsys):
    service = _StatusService()
    assert run_cli(_status_args("--json"), service) == 0
    assert json.loads(capsys.readouterr().out)["device_summary"] == {"scope": "x"}
    assert run_cli(_status_args(), service) == 0
    text = capsys.readouterr().out
    assert service.calls == ["device_summary"]
    assert "device_summary" not in text and "scope" not in text


def test_status_json_without_summary_support_keeps_its_shape(capsys):
    assert run_cli(_status_args("--json"), _StatusService(summary=False)) == 0
    assert "device_summary" not in json.loads(capsys.readouterr().out)
