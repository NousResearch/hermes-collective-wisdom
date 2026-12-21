"""Team Skills page reads and lifecycle changes."""
# Recording fakes deliberately match the production interface.
# pylint: disable=missing-function-docstring,missing-class-docstring,too-few-public-methods
# pylint: disable=unused-argument

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_portal_access import portal  # pylint: disable=unused-import
from test_runtime_composition import Model

from hermes_wisdom_plugin import runtime, team_skills
from hermes_wisdom_plugin.catalog_status import CatalogInstallationStatus
from hermes_wisdom_plugin.client import WisdomClient
from hermes_wisdom_plugin.desktop_api import build_router
from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomConflict, WisdomValidationError
from hermes_wisdom_plugin.team_skills import PUBLISH_REASON, Viewer, manage_actions


def _row(skill_id, state="active", **fields):
    return {"id": skill_id, "slug": skill_id, "state": state, "latest_version": 2,
            "created_by_user_id": "author-1", **fields}


class Client:
    change_skill_lifecycle = WisdomClient.change_skill_lifecycle
    list_skills = WisdomClient.list_skills
    version = WisdomClient.version

    def __init__(self, listings=None, refuse=None):
        self.listings = listings or {}
        self.refuse = refuse
        self.sent = []

    def _request(self, path, *, model=None, method="GET", params=None, json_body=None):
        self.sent.append((method, path, params, json_body))
        if self.refuse is not None:
            raise self.refuse
        rows = self.listings.get((params or {}).get("state"), [])
        return SimpleNamespace(next_cursor=None, skills=[
            SimpleNamespace(model_dump=lambda mode, row=row: row) for row in rows])

    def close(self):
        pass

    def skill(self, skill_id):
        return Model(value={"skill": _row(skill_id)}, versions=[
            {"version": 1, "state": "published", "published_by_user_id": "author-1",
             "published_at": "2026-12-01T00:00:00Z", "content_hash": "sha256:1"},
            {"version": 2, "state": "published", "published_by_user_id": "viewer-1",
             "published_at": "2026-12-02T00:00:00Z", "content_hash": "sha256:2"},
            {"version": 3, "state": "pending"},
        ])


class Service:
    change_skill_lifecycle = runtime.InvocationService.change_skill_lifecycle

    def __init__(self, scopes, client=None, live=()):
        self.account = SimpleNamespace(entitlement_claims=lambda: SimpleNamespace(scopes=scopes))
        self.client = client or Client()
        self.live = list(live)
        self.installed = None
        self.profile = ("default", "/tmp/hermes")
        self.publisher_calls = []
        self.owner_checks = 0

    def binding(self):
        return {"account_id": "viewer-1", "organization_id": "org-1"}

    def check_owner(self):
        self.owner_checks += 1

    def discovery_owner(self):
        self.check_owner()
        return self.binding()

    def skill_versions(self, skill_id):
        return self.client.skill(skill_id).versions

    def search_skills(self, query):
        return self.live

    def notice_publishers(self, refs):
        self.publisher_calls.append(refs)
        return {(ref["skill_id"], ref["version"]): {
            "published_by_user_id": "author-1", "publisher_display_name": "Example publisher",
            "team_display_name": "Example team"} for ref in refs}


@pytest.fixture(autouse=True)
def _fresh_names(monkeypatch):
    monkeypatch.setattr(team_skills, "NAMES", team_skills.PublisherNames())
    monkeypatch.setattr(team_skills, "CatalogInstallationStatus", lambda *_args: SimpleNamespace(
        for_skill=lambda *_ref: {"state": "not_installed"}))


ADMIN = Viewer("viewer-1", admin=True, publishes=True)
AUTHOR = Viewer("viewer-1", admin=False, publishes=True)


@pytest.mark.parametrize(("state", "retired_by", "mine", "who", "offered"), [
    ("active", None, False, ADMIN, ["unpublish", "takedown"]),
    ("archived", "author", False, ADMIN, ["publish"]),
    ("taken_down", "admin", False, ADMIN, ["unpublish", "restore"]),
    ("active", None, True, AUTHOR, ["unpublish"]),
    ("archived", "author", True, AUTHOR, ["publish"]),
    ("archived", "admin", True, AUTHOR, []),
    ("active", None, False, AUTHOR, []),
    ("active", None, True, Viewer("viewer-1", admin=False, publishes=False), []),
])
def test_manage_actions_follow_the_portal_menu(state, retired_by, mine, who, offered):
    assert manage_actions(state, retired_by, mine, who) == offered


def test_team_lists_live_and_hidden_skills_with_publishers_for_an_admin():
    client = Client({"archived": [_row("old", "archived", retired_by="author")],
                     "taken_down": [_row("bad", "taken_down", retired_by="admin")]})
    service = Service(["wisdom:read", "wisdom:admin"], client,
                      live=[_row(f"s{index}") for index in range(9)]
                      + [_row("mine", created_by_user_id="viewer-1")])

    result = team_skills.team(service)

    assert result["organization"] == "Example team" and result["admin"] is True
    rows = {row["id"]: row for row in result["skills"]}
    assert rows["s0"]["author"] == "Example publisher" and rows["s0"]["mine"] is False
    assert rows["mine"]["mine"] is True and rows["mine"]["manage"] == ["unpublish", "takedown"]
    assert rows["bad"]["manage"] == ["unpublish", "restore"]
    assert rows["old"]["installation_status"] == {"state": "not_installed"}
    assert [len(batch) for batch in service.publisher_calls] == [8, 4]

    team_skills.team(service)
    assert len(service.publisher_calls) == 2  # names are kept, not asked again


def test_a_member_sees_only_their_own_unpublished_skills_and_a_refusal_adds_nothing():
    service = Service(["wisdom:read", "wisdom:publish"], Client(refuse=WisdomAuthError(
        "denied", status=403)), live=[_row("live")])

    result = team_skills.team(service)

    assert [row["id"] for row in result["skills"]] == ["live"]
    assert service.client.sent[0][2]["mine"] == "true"


def test_unpublished_pages_keep_the_owner_filter_and_reject_a_repeated_cursor():
    class RepeatedCursor(Client):
        def _request(self, *args, **kwargs):
            page = super()._request(*args, **kwargs)
            page.next_cursor = "again"
            return page

    client = RepeatedCursor()
    service = Service(["wisdom:read", "wisdom:publish"], client)
    with pytest.raises(WisdomValidationError, match="repeated"):
        team_skills.team(service)

    filters = {"state": "archived", "mine": "true", "limit": "100"}
    assert [sent[2] for sent in client.sent] == [filters, {**filters, "cursor": "again"}]


def test_history_lists_published_versions_newest_first_and_names_the_viewer():
    versions = team_skills.history(Service(["wisdom:read"]), "skill-1")["versions"]

    assert [row["version"] for row in versions] == [2, 1]
    assert versions[0]["author"] == "You" and versions[1]["author"] == "Example publisher"


def test_discover_reuses_active_walk_and_resolves_selected_versions_only(portal, monkeypatch):
    # pylint: disable=redefined-outer-name
    portal.claims["wisdom_scopes"] += ["wisdom:admin", "wisdom:publish"]
    client = Client({None: [_row("one", security_check={"checks": []}), _row("two"),
                            _row("retired", "archived")]})
    requested = []
    checked = []
    original_status = CatalogInstallationStatus.for_skill

    def status(index, skill_id, slug, version):
        checked.append(skill_id)
        return original_status(index, skill_id, slug, version)

    def publishers(_service, refs):
        requested.append(refs)
        return {("one", 2): {"publisher_display_name": "Example publisher"}}

    monkeypatch.setattr(runtime, "WisdomClient", lambda *_args, **_kwargs: client)
    monkeypatch.setattr(runtime.InvocationService, "notice_publishers", publishers)
    monkeypatch.setattr(team_skills, "CatalogInstallationStatus", CatalogInstallationStatus)
    monkeypatch.setattr(CatalogInstallationStatus, "for_skill", status)
    app = FastAPI()
    app.include_router(build_router(portal.service))
    with TestClient(app) as http:
        listing = http.get("/discover").json()
        assert [row["id"] for row in listing["skills"]] == ["one", "two"]
        assert set(listing["skills"][0]) == {
            "id", "slug", "latest_version", "install_count", "members_30d", "recommendation"}
        target = http.get("/discover?ids_only=true").json()
        assert target["skills"] == [{"id": "one"}, {"id": "two"}]
        assert not requested and not checked
        body = {"view_id": listing["view_id"], "versions": {"one": 2, "two": 9, "retired": 2}}
        statuses = http.post("/discover/cards", json={
            **body, "view_id": target["view_id"], "statuses_only": True}).json()
        assert set(statuses) == {"one"} and set(statuses["one"]) == {"installation_status"}
        assert not requested
        for _ in range(2):
            cards = http.post("/discover/cards", json=body).json()
            assert set(cards) == {"one"} and cards["one"]["author"] == "Example publisher"
            assert cards["one"]["installation_status"] == statuses["one"]["installation_status"]
        assert checked == ["one"] * 3
        assert requested == [[{"skill_id": "one", "version": 2}]]
        portal.claims["sid"] = "new-login"
        assert http.post("/discover/cards", json=body).status_code == 401
        portal.claims["wisdom_scopes"] = []
        assert http.get("/discover").json()["skills"] == []
    assert client.sent == [("GET", "skills", {"limit": "100"}, None)]


def test_manage_sends_the_reason_at_the_generation_the_viewer_saw():
    service = Service(["wisdom:read", "wisdom:admin"])

    team_skills.manage(service, "skill-1", "takedown", " Leaks a token ", 4)
    team_skills.manage(service, "skill-1", "publish", None, 5)

    assert [sent[1:] for sent in service.client.sent] == [
        ("skills/skill-1/takedown", None, {"reason": "Leaks a token", "takedown_generation": 4}),
        ("skills/skill-1/restore", None, {"reason": PUBLISH_REASON, "takedown_generation": 5}),
    ]
    assert service.owner_checks == 4


def test_dashboard_requests_open_their_own_client(portal, monkeypatch):
    # pylint: disable=redefined-outer-name
    opened = []
    outcomes = iter([None, None, WisdomAuthError("denied", status=403),
                     WisdomConflict("stale", status=409)])

    def client(*_args, **_kwargs):
        opened.append(Client(refuse=next(outcomes)))
        return opened[-1]

    monkeypatch.setattr(runtime, "WisdomClient", client)
    monkeypatch.setattr(runtime.InvocationService, "notice_publishers", lambda *_args: {})
    app = FastAPI()
    app.include_router(build_router(portal.service))
    with TestClient(app) as http:
        view = http.post("/views").json()["view_id"]
        history = http.get("/team/skill-1")
        assert [row["version"] for row in history.json()["versions"]] == [2, 1]
        body = {"view_id": view, "action": "unpublish", "reason": "Old", "takedown_generation": 7}
        for status in (200, 403, 409):
            assert http.post("/team/skill-1/manage", json=body).status_code == status
        portal.claims["sid"] = "other-login"
        assert http.post("/team/skill-1/manage", json=body).status_code == 401
    assert len(opened) == 4
    assert all(item.sent == [("POST", "skills/skill-1/unpublish", None,
                              {"reason": "Old", "takedown_generation": 7})]
               for item in opened[1:])


@pytest.mark.parametrize(("refusal", "raised"), [
    (WisdomAuthError("denied", status=403), PermissionError),
    (WisdomConflict("changed", status=409), WisdomConflict),
])
def test_manage_refusals_change_nothing(refusal, raised):
    with pytest.raises(raised):
        team_skills.manage(Service([], Client(refuse=refusal)), "skill-1", "unpublish", "Old", 1)


@pytest.mark.parametrize(("action", "reason"), [
    ("delete", "x"), ("unpublish", "  "), ("takedown", "é" * 513),
])
def test_manage_refuses_a_bad_request_before_sending(action, reason):
    service = Service([])
    with pytest.raises(ValueError):
        team_skills.manage(service, "skill-1", action, reason, 1)
    assert not service.client.sent
