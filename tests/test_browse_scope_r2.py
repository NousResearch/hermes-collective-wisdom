"""Author names stay in private scope, never block a listing, and recorded facts read honestly."""
# pylint: disable=missing-function-docstring,missing-class-docstring,protected-access
from __future__ import annotations

import asyncio
import io
import sys
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from restoration_support import SlackHarness
from test_browse_attribution import _AttributedService, _Publishers, _row
from test_commands import _Service, _parser, run_slash

from hermes_wisdom_plugin import catalog_table, commands, top_skills
from hermes_wisdom_plugin import runtime as runtime_module
from hermes_wisdom_plugin.catalog_table import AUTHOR_KEY, with_authors
from hermes_wisdom_plugin.commands import parse_slash
from hermes_wisdom_plugin.commands import run_slash as render_slash
from hermes_wisdom_plugin.terminal_ui import render_action_review, render_read_command

_GROUP = {"platform": "slack", "source": "", "chat_type": "group", "chat_id": "C1",
          "thread_id": "", "user_id": "U1", "session_key": "k"}
_LOCAL = {"platform": "", "source": "cli", "chat_type": "", "chat_id": "", "thread_id": "",
          "user_id": "", "session_key": "k"}
_DM = {**_GROUP, "chat_type": "dm"}
_LEGACY_SPEC = {"hermes": {"minimum_version": "0.27.3"}, "platforms": ["macOS"],
                "architectures": ["arm64"]}
_PLACEHOLDER = {"status": "unavailable", "summary": "Professionalism check unavailable.",
                "checks": [{"key": "clarity", "status": "unavailable", "finding_count": 0,
                            "details": []}]}


def _private(raw, service):
    return render_slash(parse_slash(raw), service, authors=True)


# Shared or unknown chat scope never reads or shows a colleague's name ----------------

def test_shared_scope_slash_browse_reads_no_author_and_drops_the_column():
    service = _AttributedService()

    lines = run_slash("browse", service).splitlines()

    assert not service.publishers.batches
    assert lines[2] == "| # | Skill | Updated | Version | Installed | Description |"
    assert lines[3] == "|---:|:---|:---|:---|:---|:---|"
    assert "Pat Example" not in "\n".join(lines)


def test_shared_scope_slash_show_reads_no_author_and_drops_a_listing_value():
    service = _AttributedService()
    detail = service.resolve_skill("skill-1")
    detail["skill"][AUTHOR_KEY] = "Forged Colleague"
    service.resolve_skill = lambda _reference: detail

    output = run_slash("show incident-handoff", service)

    assert not service.publishers.batches
    assert "Author" not in output
    assert "Forged Colleague" not in output


def test_private_scope_slash_browse_and_show_keep_verified_authors():
    service = _AttributedService()

    browse = _private("browse", service)
    show = _private("show incident-handoff", service)

    assert "| # | Skill | Author | Updated |" in browse
    assert "`Pat Example`" in browse
    assert "Author: Pat Example" in show
    assert len(service.publishers.batches) == 2


@pytest.mark.parametrize(("surface", "pending", "expected"), [
    (_LOCAL, False, True), (_DM, False, True), (_GROUP, False, False),
    ({**_GROUP, "platform": "mystery", "chat_type": ""}, False, False),
    (_LOCAL, True, False),
])
def test_runtime_slash_names_authors_only_in_a_private_or_local_route(
        tmp_path, monkeypatch, surface, pending, expected):
    from installed_test_support import JsonState  # pylint: disable=import-outside-toplevel

    runtime = runtime_module.CommandRuntime(
        tmp_path, ("fixture", tmp_path), state=JsonState(tmp_path),
        llm=None, spawn_task=lambda *_args, **_kwargs: None)
    seen = []

    async def fake_slash(parsed, *, authors=False):
        seen.append((parsed[0], authors))
        return "ok"

    monkeypatch.setattr(top_skills, "session_surface", lambda: dict(surface))
    monkeypatch.setattr(runtime.native, "command_pending", lambda: pending)
    monkeypatch.setattr(runtime.native, "consume_request", lambda _raw: None)
    monkeypatch.setattr(runtime, "_access_reply", lambda *_args: None)
    monkeypatch.setattr(runtime, "_slash", fake_slash)
    monkeypatch.setattr(runtime_module, "release_scope",
                        lambda: SimpleNamespace(allows_slash=lambda _command: True))
    try:
        assert asyncio.run(runtime.slash("browse")) == "ok"
    finally:
        runtime.native.close()
    assert seen == [("browse", expected)]


def test_slash_worker_carries_the_author_scope_to_the_shared_view(tmp_path, monkeypatch):
    import json  # pylint: disable=import-outside-toplevel
    from installed_test_support import JsonState  # pylint: disable=import-outside-toplevel

    runtime = runtime_module.CommandRuntime(
        tmp_path, ("fixture", tmp_path), state=JsonState(tmp_path),
        llm=None, spawn_task=lambda *_args, **_kwargs: None)
    captured = []

    class Child:
        returncode = 0

        def communicate(self, payload=None, timeout=None):
            del timeout
            if payload is not None:
                captured.append(json.loads(payload))
            return json.dumps("rendered"), ""

        @staticmethod
        def poll():
            return 0

    monkeypatch.setattr(runtime_module.subprocess, "Popen", lambda *_a, **_kw: Child())
    try:
        runtime._run_worker(("browse", []), {"account_id": "o"}, threading.Event())
        runtime._run_worker(("browse", []), {"account_id": "o"}, threading.Event(),
                            authors=True)
    finally:
        runtime.native.close()
    assert [request["authors"] for request in captured] == [False, True]
    rendered = []

    class Service:
        def __init__(self, *_args, **_kwargs):
            self.catalog_enabled = False

        @staticmethod
        def binding():
            return {"account_id": "o"}

        @staticmethod
        def check_owner():
            return None

        @staticmethod
        def close():
            return None

    monkeypatch.setitem(sys.modules, "hermes_cli.plugins_state",
                        SimpleNamespace(PluginState=lambda _name: None))
    monkeypatch.setattr(runtime_module, "InvocationService", Service)
    monkeypatch.setattr(commands, "run_slash",
                        lambda parsed, _service, *, authors=False: rendered.append(authors) or "")
    for request in captured:
        runtime_module.worker_main(request)
    runtime_module.worker_main({**captured[1], "authors": "yes"})
    assert rendered == [False, True, False]


class _Stdin(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self.tty = tty

    def isatty(self):
        return self.tty


@pytest.mark.parametrize(("tty", "surface", "reads"), [
    (True, _LOCAL, 1), (False, _LOCAL, 0), (True, _GROUP, 0),
])
def test_cli_browse_and_show_name_authors_only_for_an_interactive_local_user(
        monkeypatch, tty, surface, reads):
    service = _AttributedService()
    output = io.StringIO()
    monkeypatch.setattr(sys, "stdin", _Stdin(tty))
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(top_skills, "session_surface", lambda: dict(surface))

    assert commands.run_cli(_parser().parse_args(["browse"]), service) == 0
    assert ("Pat Example" in output.getvalue()) is bool(reads)
    assert commands.run_cli(_parser().parse_args(["show", "skill-1"]), service) == 0

    assert len(service.publishers.batches) == 2 * reads


def test_native_catalog_outside_a_private_chat_reads_no_author(tmp_path):
    service = SimpleNamespace(
        publishers=_Publishers(), native_owner=lambda: None, close=lambda: None,
        search_skills=lambda _query=None: [_row(index) for index in range(3)])
    service.catalog_publishers = service.publishers.catalog_publishers
    harness = SlackHarness(tmp_path, service)
    try:
        harness.runtime.reviews.request_catalog(
            service, replace(harness.caller, chat_type="channel"), "browse")
    except Exception:  # pylint: disable=broad-exception-caught
        pass  # Whether or not the card opens, nobody was looked up.
    assert not service.publishers.batches


# The optional author lookup never holds the listing hostage --------------------------

def test_a_stalled_author_lookup_gives_up_at_its_budget_and_the_listing_still_shows(
        monkeypatch):
    release = threading.Event()
    calls = []

    def stalled(references):
        calls.append(references)
        release.wait(5)
        return {(ref["skill_id"], ref["version"]): {
            "published_by_user_id": "creator-1", "publisher_display_name": "Late Name"}
            for ref in references}

    monkeypatch.setattr(catalog_table, "AUTHOR_BUDGET_SECONDS", 0.05)
    service = SimpleNamespace(catalog_publishers=stalled)
    started = time.monotonic()
    try:
        rows = with_authors(service, [_row(0), _row(1)])
    finally:
        release.set()
    assert time.monotonic() - started < 2
    assert len(calls) == 1
    assert [AUTHOR_KEY in row for row in rows] == [False, False]
    assert [row["slug"] for row in rows] == ["skill-0", "skill-1"]


def test_a_stalled_author_lookup_still_renders_the_private_slash_browse(monkeypatch):
    release = threading.Event()
    service = _Service()
    service.catalog_publishers = lambda _refs: release.wait(5) and {}
    monkeypatch.setattr(catalog_table, "AUTHOR_BUDGET_SECONDS", 0.05)
    started = time.monotonic()
    try:
        lines = _private("browse", service).splitlines()
    finally:
        release.set()
    assert time.monotonic() - started < 2
    assert lines[4].startswith("| 1 | `Incident 0 (incident-0)` | - |")
    assert "Next: `/wisdom browse --page 2`" in lines


def test_an_owner_change_inside_the_budget_still_fails_closed(monkeypatch):
    from hermes_wisdom_plugin.errors import WisdomAuthError  # pylint: disable=import-outside-toplevel

    def switched(_references):
        raise WisdomAuthError("Collective Wisdom discovery owner changed")

    monkeypatch.setattr(catalog_table, "AUTHOR_BUDGET_SECONDS", 2.0)
    with pytest.raises(WisdomAuthError):
        with_authors(SimpleNamespace(catalog_publishers=switched), [_row(0)])


# Recorded sharing facts are not presented as hard requirements ------------------------

def _legacy_detail(spec):
    service = _Service()
    detail = service.resolve_skill("skill-1")
    detail["latest_version_detail"]["version"]["system_spec"] = spec
    for version in detail["versions"]:
        if isinstance(version, dict):
            version["system_spec"] = spec
    service.resolve_skill = lambda _reference: detail
    return service, detail


def test_slash_show_and_versions_label_recorded_platform_and_hermes_as_recorded():
    service, _detail = _legacy_detail(_LEGACY_SPEC)

    show = run_slash("show incident-handoff", service).splitlines()
    versions = run_slash("versions incident-handoff", service)

    recorded = ("Recorded when shared: Hermes 0.27.3+; OS: macOS; CPU: arm64"
                " (install review checks which apply)")
    assert "Requirements: No special requirements declared" in show
    assert recorded in show
    assert recorded in versions
    assert "Requirements: Hermes" not in versions
    assert not any(line.startswith("Requirements:") and "macOS" in line for line in show)


def test_slash_show_keeps_real_requirements_beside_the_recorded_facts():
    service, _detail = _legacy_detail({**_LEGACY_SPEC, "tools": [{"name": "browser"}]})

    show = run_slash("show incident-handoff", service).splitlines()

    assert "Requirements: 1 tool requirement(s)" in show
    assert any(line.startswith("Recorded when shared: Hermes 0.27.3+") for line in show)


def test_terminal_show_and_review_label_recorded_facts_as_recorded():
    detail = {"skill": {"id": "id-1", "slug": "s"}, "versions": [{"version": 1}],
              "latest_version_detail": {"version": {"version": 1,
                                                    "system_spec": _LEGACY_SPEC}}}
    show = render_read_command("show", detail).splitlines()
    review = render_action_review("setup", {
        "slug": "s", "system_specification": {**_LEGACY_SPEC, "tools": [{"name": "x"}]}})

    assert "Needed to use this skill: No special setup listed" in show
    assert ("Recorded when shared: Hermes 0.27.3+; OS: macOS; CPU: arm64"
            " (install review checks which apply)") in show
    assert "Needed to use this skill: 1 tool item(s)" in review
    assert "Recorded when shared: Hermes 0.27.3+; OS: macOS; CPU: arm64" in review
    assert "Needed to use this skill: Hermes" not in review


def test_rich_versions_table_labels_recorded_facts_as_recorded():
    from hermes_wisdom_plugin.terminal_presentation import _requirements  # pylint: disable=import-outside-toplevel

    assert _requirements(_LEGACY_SPEC) == (
        "No special setup listed\nRecorded when shared: Hermes 0.27.3+; OS: macOS; CPU: arm64")
    assert _requirements({"tools": [{"name": "x"}]}) == "1 tool item(s)"


# The empty professionalism placeholder leaves terminal reviews; real results stay ----

def _install_review(professionalism):
    return render_action_review("install", {
        "slug": "s", "version": 2, "files": [],
        "server_checks": {"security_check": {"status": "pass"},
                          "professionalism_check": professionalism}})


def test_terminal_install_review_omits_the_professionalism_placeholder():
    review = _install_review(_PLACEHOLDER)

    assert "security_check: pass" in review
    assert "professionalism" not in review.casefold()


@pytest.mark.parametrize("real", [
    {"status": "advisory", "checks": [{"key": "clarity", "status": "advisory",
                                       "finding_count": 1}]},
    {"status": "unavailable", "findings": [{"description": "Real warning"}]},
    {"status": "pass"},
])
def test_terminal_install_review_keeps_real_professionalism_results(real):
    assert "professionalism_check: " in _install_review(real)


def test_terminal_setup_review_omits_only_the_placeholder():
    def review(check):
        return render_action_review("setup", {
            "slug": "s", "server_checks": {"professionalism_check": check}})

    assert "professionalism" not in review(_PLACEHOLDER).casefold()
    assert "professionalism_check: advisory" in review({"status": "advisory"})


def test_catalog_show_and_versions_omit_the_placeholder_but_keep_results():
    def detail(check):
        return {"skill": {"id": "id-1", "slug": "s"}, "versions": [{"version": 1}],
                "latest_version_detail": {"version": {
                    "version": 1, "security_check": {"status": "pass"},
                    "professionalism_check": check}}}

    hidden = render_read_command("show", detail(_PLACEHOLDER))
    kept = render_read_command("show", detail({"status": "advisory"}))
    versions = render_read_command("versions", {"versions": [
        {"version": 1, "security_check": {"status": "pass"},
         "professionalism_check": _PLACEHOLDER}]})

    assert "Security: pass" in hidden and "Professionalism" not in hidden
    assert "Professionalism: advisory" in kept
    assert "Security: pass" in versions and "Professionalism" not in versions


def test_slash_show_omits_the_placeholder_and_keeps_an_advisory():
    service, detail = _legacy_detail({})
    detail["latest_version_detail"]["version"]["professionalism_check"] = _PLACEHOLDER
    assert "Professionalism check" not in run_slash("show incident-handoff", service)
    detail["latest_version_detail"]["version"]["professionalism_check"] = {
        "status": "advisory"}
    assert "Professionalism check: Advisory" in run_slash("show incident-handoff", service)


def test_rich_review_checks_omit_the_placeholder():
    from hermes_wisdom_plugin.terminal_presentation import _review_checks  # pylint: disable=import-outside-toplevel

    hidden = _review_checks({"security_check": {"status": "pass"},
                             "professionalism_check": _PLACEHOLDER}).plain
    kept = _review_checks({"security_check": {"status": "pass"},
                           "professionalism_check": {"status": "advisory"}}).plain
    assert hidden == "Security: Pass"
    assert kept == "Security: Pass · Professionalism: Advisory"
