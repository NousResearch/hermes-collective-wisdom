"""Browse and show name each skill readably, credit its author and say when it changed."""
# pylint: disable=missing-function-docstring,missing-class-docstring
from __future__ import annotations

import asyncio
import io
import re
import sys
from dataclasses import replace
from types import SimpleNamespace
from datetime import datetime, timezone

import pytest

from native_test_support import owner
from restoration_support import SlackHarness, TelegramHarness
from test_commands import _Service, _parser

from hermes_wisdom_plugin import catalog_table, top_skills
from hermes_wisdom_plugin.catalog_table import (
    AUTHOR_KEY, readable_title, updated_cell, with_authors,
)
from hermes_wisdom_plugin.commands import _emit, parse_slash, run_cli
from hermes_wisdom_plugin.commands import run_slash as render_slash
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin.native_review import project_view
from hermes_wisdom_plugin.native_slack import blocks
from hermes_wisdom_plugin.native_telegram import plain_html, rich_html

_NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc).timestamp()
_OLD = "2026-10-22T17:21:16.842Z"


class _Publishers:  # pylint: disable=too-few-public-methods
    """The Portal publisher read: names exact versions, records every batch."""

    def __init__(self, names=None, *, creator="creator-1", fail=None):
        self.batches: list[list[dict]] = []
        self.names = names if names is not None else {}
        self.creator = creator
        self.fail = fail

    def catalog_publishers(self, references):
        self.batches.append(references)
        if self.fail is not None:
            raise self.fail
        return {
            (ref["skill_id"], ref["version"]): {
                "published_by_user_id": self.creator,
                "publisher_display_name": self.names.get(ref["skill_id"], "Pat Example"),
                "team_display_name": "Example team",
            }
            for ref in references
        }


def _row(index, **extra):
    return {"id": f"id-{index}", "slug": f"skill-{index}", "latest_version": 2,
            "created_by_user_id": "creator-1", "author_description": f"Skill {index}",
            "installation_status": {"state": "not_installed", "text": "Not installed"},
            **extra}


# Shared cell values -------------------------------------------------------------------

@pytest.mark.parametrize(("row", "title"), [
    ({"slug": "release-notes-helper"}, "Release Notes Helper"),
    ({"slug": "code_review  two-words"}, "Code Review Two Words"),
    ({"slug": "already-Cased-API"}, "Already Cased API"),
    ({"slug": "x", "editorial_name": "Helper for\nrelease notes"},
     "Helper for release notes"),
    ({"slug": "x", "editorial_name": "  "}, "X"),
    ({"id": "id-only"}, ""),
])
def test_readable_title_is_the_editorial_name_or_the_slug_in_words(row, title):
    assert readable_title(row) == title


@pytest.mark.parametrize(("seconds", "label"), [
    (-30, "Just now"), (59, "Just now"), (60, "1 min ago"), (3599, "59 min ago"),
    (3600, "1 hour ago"), (7200, "2 hours ago"), (86399, "23 hours ago"),
    (86400, "Yesterday"), (2 * 86400, "2 days ago"), (6 * 86400, "6 days ago"),
    (7 * 86400, "1 week ago"), (27 * 86400, "3 weeks ago"),
])
def test_updated_cell_reads_as_a_relative_age(seconds, label):
    published = datetime.fromtimestamp(_NOW - seconds, timezone.utc).isoformat()
    assert updated_cell(published, now=_NOW) == label


@pytest.mark.parametrize(("value", "label"), [
    (_OLD, "Oct 22, 2026"), ("2026-01-05T00:00:00+00:00", "Jan 5, 2026"),
    (None, "-"), ("", "-"), ("yesterday", "-"), ("2026-10-22T17:21:16", "-"), (17, "-"),
])
def test_updated_cell_is_a_utc_date_after_four_weeks_and_dash_when_unknown(value, label):
    assert updated_cell(value, now=_NOW) == label


def test_with_authors_credits_the_creator_in_one_bounded_batch():
    service = _Publishers({"id-1": "Pat\nExample"})
    rows = [_row(index) for index in range(10)]

    resolved = with_authors(service, rows)

    assert [len(batch) for batch in service.batches] == [8]
    assert service.batches[0][0] == {"skill_id": "id-0", "version": 2}
    assert resolved[1][AUTHOR_KEY] == "Pat Example"
    assert all(AUTHOR_KEY in row for row in resolved[:8])
    assert all(AUTHOR_KEY not in row for row in resolved[8:])
    assert all(AUTHOR_KEY not in row for row in rows)


def test_with_authors_reads_more_batches_only_when_asked():
    service = _Publishers()
    rows = [_row(index) for index in range(20)]

    resolved = with_authors(service, rows, batches=2)

    assert [len(batch) for batch in service.batches] == [8, 8]
    assert sum(AUTHOR_KEY in row for row in resolved) == 16


def test_with_authors_never_credits_a_different_publisher_or_a_gateway_value():
    service = _Publishers(creator="someone-else")
    rows = [_row(0, **{AUTHOR_KEY: "Forged name"}), _row(1)]

    resolved = with_authors(service, rows)

    assert all(AUTHOR_KEY not in row for row in resolved)


def test_with_authors_skips_rows_the_portal_cannot_resolve():
    service = _Publishers()
    rows = [_row(0, id="bad id"), _row(1, latest_version=True),
            _row(2, created_by_user_id=None), _row(3, latest_version=None)]

    resolved = with_authors(service, rows)

    assert not service.batches
    assert all(AUTHOR_KEY not in row for row in resolved)


def test_with_authors_failure_leaves_names_unset_but_an_account_change_fails_closed():
    rows = [_row(index) for index in range(12)]
    failing = _Publishers(fail=TimeoutError("portal"))
    assert all(AUTHOR_KEY not in row for row in with_authors(failing, rows, batches=2))
    assert len(failing.batches) == 1
    with pytest.raises(WisdomAuthError):
        with_authors(_Publishers(fail=WisdomAuthError("owner changed")), rows)
    assert with_authors(object(), rows) == rows


class _Response:  # pylint: disable=too-few-public-methods
    status_code = 200

    def __init__(self, body):
        self.headers = {"Content-Length": str(len(body))}
        self.raw = io.BytesIO(body)

    def close(self):
        return None


class _Session:  # pylint: disable=too-few-public-methods
    def __init__(self, body):
        self.body = body
        self.requests = []

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs["json"]))
        return _Response(self.body)


class _Account:  # pylint: disable=too-few-public-methods
    portal_base_url = "https://portal.example"

    def __init__(self, refuse=False):
        self.scopes = []
        self.refuse = refuse

    def credentials(self, **kwargs):
        self.scopes.append(kwargs)
        if self.refuse:
            raise WisdomAuthError("missing scope", code="missing_scope")
        return type("Credentials", (), {"access_token": "read-token"})()


class _DiscoveryService:  # pylint: disable=too-few-public-methods
    """The runtime's discovery read surface: owner, read account and HTTP client only."""

    def __init__(self, body=b"", *, refuse=False, switch=False):
        self.account = _Account(refuse)
        self.session = _Session(body)
        self.client = SimpleNamespace(session=self.session)
        self.switch = switch
        self.reads = 0

    def discovery_owner(self):
        self.reads += 1
        return {"account_id": "member", "organization_id": "other" if self.switch
                and self.reads > 1 else "org"}


def _publishers_body(*skill_ids, publisher="creator-1"):
    import json  # pylint: disable=import-outside-toplevel
    return json.dumps({"publishers": [
        {"skill_id": skill_id, "version": 2, "published_by_user_id": publisher,
         "publisher_display_name": "Pat Example", "team_display_name": "Example team"}
        for skill_id in skill_ids]}).encode()


def test_with_authors_reads_the_portal_with_read_access_and_no_device():
    service = _DiscoveryService(_publishers_body("id-0", "id-1"))

    resolved = with_authors(service, [_row(0), _row(1)])

    assert [row[AUTHOR_KEY] for row in resolved] == ["Pat Example"] * 2
    assert service.account.scopes == [{}]
    assert service.session.requests == [(
        "POST", "https://portal.example/api/v1/wisdom/publishers",
        {"references": [{"skill_id": "id-0", "version": 2},
                        {"skill_id": "id-1", "version": 2}]})]


def test_with_authors_without_portal_access_still_lists_and_an_owner_switch_fails_closed():
    refused = _DiscoveryService(refuse=True)
    assert all(AUTHOR_KEY not in row for row in with_authors(refused, [_row(0)]))
    assert not refused.session.requests
    with pytest.raises(WisdomAuthError):
        with_authors(_DiscoveryService(_publishers_body("id-0"), switch=True), [_row(0)])


# Shared-safe slash text ---------------------------------------------------------------

class _AttributedService(_Service):
    def __init__(self, names=None):
        super().__init__()
        self.publishers = _Publishers(names, creator="account-secret")
        for row in self.rows:
            row["latest_published_at"] = _OLD

    def catalog_publishers(self, references):
        return self.publishers.catalog_publishers(references)


def _cells(line):
    return line.removeprefix("| ").removesuffix(" |").split(" | ")


def _private_slash(raw, service):
    """The view a private or local session gets: only there are authors named."""
    return render_slash(parse_slash(raw), service, authors=True)


def test_slash_browse_shows_title_author_and_update_with_the_typed_name():
    service = _AttributedService({"skill-0": "Pat `In` | [x](https://e.example)"})

    lines = _private_slash("browse", service).splitlines()

    assert lines[2] == "| # | Skill | Author | Updated | Version | Installed | Description |"
    assert lines[3] == "|---:|:---|:---|:---|:---|:---|:---|"
    first = _cells(lines[4])
    assert first[1] == "`Incident 0 (incident-0)`"
    assert first[2] == "`Pat 'In' \\| [x](https://e.example)`"
    assert first[3] == "Oct 22, 2026"
    assert _cells(lines[5])[2] == "`Pat Example`"
    # One Portal read for the five shown skills; the sixth is on page two.
    assert [[ref["skill_id"] for ref in batch] for batch in service.publishers.batches] == [
        [f"skill-{index}" for index in range(5)]]
    assert "account-secret" not in "\n".join(lines)
    second = _private_slash("browse --page 2", service)
    assert "| 6 | `Incident 5 (incident-5)` | `Pat Example` |" in second
    assert service.publishers.batches[-1] == [{"skill_id": "skill-5", "version": 6}]


def test_slash_browse_without_names_or_dates_shows_dashes():
    lines = _private_slash("browse", _Service()).splitlines()

    assert _cells(lines[4])[1:4] == ["`Incident 0 (incident-0)`", "-", "-"]


def test_slash_show_leads_with_the_title_and_credits_the_author():
    service = _AttributedService()
    detail = service.resolve_skill("skill-1")
    detail["skill"]["created_by_user_id"] = "account-secret"
    detail["latest_version_detail"]["version"]["published_at"] = _OLD
    service.resolve_skill = lambda _reference: detail

    lines = _private_slash("show incident-handoff", service).splitlines()

    assert lines[0] == "Incident Handoff"
    assert "Skill: incident-handoff" in lines
    assert "Author: Pat Example" in lines
    assert "Updated: Oct 22, 2026" in lines
    assert service.publishers.batches == [[{"skill_id": "skill-1", "version": 7}]]
    assert "account-secret" not in "\n".join(lines)


def test_slash_show_without_a_resolved_author_says_so():
    lines = _private_slash("show incident-handoff", _Service()).splitlines()

    assert lines[0] == "Incident Handoff"
    assert "Author: Author name unavailable" in lines
    assert "Updated: Unknown" in lines


# Private native cards -----------------------------------------------------------------

def _native(rows, command="browse", page=0):
    return project_view({"operation": "catalog", "state": "pending", "catalog_page": page,
                         "plan": {"command": command, "target": "", "data": rows}})


def test_native_browse_table_names_author_and_update():
    rows = [_row(0, latest_published_at=_OLD, **{AUTHOR_KEY: "Pat <b>Example</b>"}),
            _row(1, slug="release-notes-helper")]

    view = _native(rows)

    assert view.table.columns == (
        "Skill", "Author", "Updated", "Version", "Installed", "Description")
    assert view.table.rows[0].cells == (
        "Skill 0", "Pat <b>Example</b>", "Oct 22, 2026", "v2", "No", "Skill 0")
    assert view.table.rows[1].cells[:3] == ("Release Notes Helper", "-", "-")
    assert view.table.rows[0].compact == (
        "v2 · Not installed · by Pat <b>Example</b> · updated Oct 22, 2026")
    assert view.table.rows[1].compact == "v2 · Not installed"
    assert view.items[0].title == "Skill 0"
    assert "Author: Pat <b>Example</b>" in view.items[0].detail
    assert "Updated: Oct 22, 2026" in view.items[0].detail
    assert [action.label for action in view.table.actions] == [
        "Install Skill 0", "Install Release Notes Helper"]
    rich = rich_html(view, "card-1")
    assert "<td>Pat &lt;b&gt;Example&lt;/b&gt;</td><td>Oct 22, 2026</td>" in rich
    assert "<b>Example</b>" not in plain_html(view)
    assert [block["type"] for block in blocks(view, "card-1")][2] == "table"


def test_native_browse_card_ignores_a_gateway_supplied_author_field():
    """Only the plugin's own resolution reaches the card, never a listing value."""

    from hermes_wisdom_plugin.native_review import catalog_authors  # pylint: disable=import-outside-toplevel

    rows = [_row(index, **{AUTHOR_KEY: "Forged"}) for index in range(7)]
    service = _Publishers(creator="someone-else")
    first = catalog_authors(service, rows, 0)
    assert all(AUTHOR_KEY not in row for row in first)
    service = _Publishers()
    second = catalog_authors(service, first, 1)
    assert [ref["skill_id"] for ref in service.batches[0]] == ["id-5", "id-6"]
    assert [AUTHOR_KEY in row for row in second] == [False] * 5 + [True] * 2
    detail = {"skill": {"id": "id-1", "slug": "s", "created_by_user_id": "creator-1",
                        AUTHOR_KEY: "Forged"},
              "latest_version_detail": {"version": {"version": 3}}}
    assert AUTHOR_KEY not in catalog_authors(object(), detail, 0)["skill"]
    shown = catalog_authors(_Publishers(), detail, 0)
    assert shown["skill"][AUTHOR_KEY] == "Pat Example"
    assert detail["skill"][AUTHOR_KEY] == "Forged"


@pytest.mark.parametrize("surface", [SlackHarness, TelegramHarness])
def test_native_browse_reads_each_page_authors_once_when_first_shown(tmp_path, surface):
    class Service:
        def __init__(self):
            self.publishers = _Publishers()

        def native_owner(self):
            return owner()

        def search_skills(self, _query=None):
            return [_row(index) for index in range(7)]

        def catalog_publishers(self, references):
            return self.publishers.catalog_publishers(references)

        def close(self):
            return None

    service = Service()

    async def scenario():
        harness = surface(tmp_path, service)
        identity = harness.runtime.begin_catalog(harness.caller, "browse")["review_id"]
        await harness.flush()
        assert [len(batch) for batch in service.publishers.batches] == [5]
        assert [row.cells[1] for row in harness.view(identity).table.rows] == ["Pat Example"] * 5
        await harness.click(identity, "catalog.page.1")
        assert [[ref["skill_id"] for ref in batch] for batch in service.publishers.batches][1] == [
            "id-5", "id-6"]
        assert [row.cells[1] for row in harness.view(identity).table.rows] == ["Pat Example"] * 2
        await harness.click(identity, "catalog.page.0")
        await harness.click(identity, "catalog.page.1")
        assert len(service.publishers.batches) == 2
        assert [row.cells[1] for row in harness.view(identity).table.rows] == ["Pat Example"] * 2

    asyncio.run(scenario())


def test_native_browse_page_turn_refuses_an_owner_change_during_the_author_read(tmp_path):
    class Service:
        def __init__(self):
            self.identity = owner()

        def native_owner(self):
            return self.identity

        def search_skills(self, _query=None):
            return [_row(index) for index in range(7)]

        def catalog_publishers(self, references):
            if references[0]["skill_id"] == "id-5":
                self.identity = {**self.identity, "organization_id": "another-org"}
            return {}

        def close(self):
            return None

    service = Service()

    async def scenario():
        ui = SlackHarness(tmp_path, service)
        identity = ui.runtime.begin_catalog(ui.caller, "browse")["review_id"]
        await ui.flush()
        with pytest.raises(WisdomAuthError):
            ui.runtime.reviews.act(identity, "catalog.page.1", service,
                                   replace(ui.caller, message_id=ui.record(identity)["message_id"]))
        assert ui.record(identity).get("catalog_page", 0) == 0

    asyncio.run(scenario())


def test_native_show_card_credits_the_author_and_update():
    data = {"skill": {"id": "id-1", "slug": "release-notes-helper",
                      "created_by_user_id": "creator-1", AUTHOR_KEY: "Pat Example"},
            "latest_version_detail": {"version": {"version": 3, "published_at": _OLD}},
            "installation_status": {"state": "installed", "text": "Installed v3"}}

    view = _native(data, command="show")

    assert view.items[0].title == "Release Notes Helper"
    assert "Author: Pat Example" in view.items[0].detail
    assert "Updated: Oct 22, 2026" in view.items[0].detail
    assert "Skill: release-notes-helper" in view.items[0].detail


# Terminal ------------------------------------------------------------------------------

class _TTY(io.StringIO):
    def isatty(self):
        return True


def test_terminal_browse_resolves_authors_for_people_not_for_json(monkeypatch):
    service = _AttributedService()
    output = _TTY()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stdin", _TTY())
    monkeypatch.setattr(top_skills, "session_surface", lambda: {"source": "cli"})
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("COLUMNS", "160")

    assert run_cli(_parser().parse_args(["browse"]), service) == 0
    plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output.getvalue())

    assert "Incident 0" in plain and "incident-0" in plain
    assert "by Pat Example · updated Oct 22, 2026" in plain
    assert "account-secret" not in plain
    assert len(service.publishers.batches) == 1

    machine = io.StringIO()
    monkeypatch.setattr(sys, "stdout", machine)
    assert run_cli(_parser().parse_args(["browse", "--json"]), service) == 0
    assert len(service.publishers.batches) == 1
    assert AUTHOR_KEY not in machine.getvalue()


def test_terminal_show_names_title_author_and_update(monkeypatch):
    output = _TTY()
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("COLUMNS", "100")
    payload = {
        "skill": {"id": "id-1", "slug": "release-notes-helper", AUTHOR_KEY: "Pat Example"},
        "versions": [{"version": 3, "state": "published"}],
        "latest_version_detail": {"version": {"version": 3, "published_at": _OLD}},
    }

    _emit(payload, as_json=False, command="show")
    plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output.getvalue())

    assert "Release Notes Helper" in plain
    assert "release-notes-helper" in plain
    assert "Pat Example" in plain and "Oct 22, 2026" in plain


def test_terminal_plain_browse_adds_a_byline_only_when_known():
    from hermes_wisdom_plugin.terminal_ui import render_read_command  # pylint: disable=import-outside-toplevel

    rows = [_row(0, latest_published_at=_OLD, **{AUTHOR_KEY: "Pat Example"}),
            _row(1, latest_published_at=_OLD), _row(2)]

    lines = render_read_command("browse", {"skills": rows}).splitlines()

    assert lines[2:] == [
        "  - skill-0 (v2): Skill 0", "    Not installed",
        "    By Pat Example · Updated Oct 22, 2026",
        "  - skill-1 (v2): Skill 1", "    Not installed", "    Updated Oct 22, 2026",
        "  - skill-2 (v2): Skill 2", "    Not installed",
    ]


def test_catalog_columns_stay_within_native_table_limits():
    assert len(catalog_table.COLUMNS) <= 20
