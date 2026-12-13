"""The catalog's lifecycle contract: live or not, who may change that, and the change itself."""
# pylint: disable=missing-function-docstring,too-few-public-methods,protected-access
# pylint: disable=redefined-outer-name,import-outside-toplevel,duplicate-code
import sys
from types import SimpleNamespace

import pytest
from review_test_support import _content
from test_install_review import Client
from test_skill_catalog import catalog, request  # pylint: disable=unused-import

from hermes_wisdom_plugin.catalog_lifecycle import PUBLISH_REASON
from hermes_wisdom_plugin.catalog_team import Viewer
from hermes_wisdom_plugin.errors import (
    WisdomAuthError, WisdomConflict, WisdomNotFound, WisdomUnavailable,
)

ME, TEAMMATE = "account-1", "account-2"  # ``ME`` is the catalog fixture's signed-in account
ADMIN = Viewer(ME, admin=True, publishes=True)
AUTHOR = Viewer(ME, publishes=True)
READER = Viewer(ME)
CHANGED_AT, CHANGED_AT_MS = "2026-11-20T16:45:10.250Z", 1795193110250
PUBLISHED_AT, PUBLISHED_AT_MS = "2026-11-02T09:30:00.000Z", 1793611800000
SPEC = {"hermes": {"minimum_version": "0.21.5"}, "runtime": {"sandbox": True}}
_NEXT = {"unpublish": "archived", "takedown": "taken_down", "restore": "active"}


def _row(state="active", *, creator=TEAMMATE, retired_by=None, **fields):
    """One Gateway listing row; a skill that is not live says who retired it and why."""
    retired = state != "active"
    return {
        "id": "skill-9", "slug": "release-notes", "state": state, "created_by_user_id": creator,
        "author_description": "Drafts release notes.", "latest_version": 3,
        "latest_published_at": PUBLISHED_AT, "system_spec": SPEC, "install_count": 4,
        "takedown_generation": 2, "retired_by": retired_by if retired else None,
        "status_reason": "Superseded by the new template." if retired else None,
        "status_changed_at": CHANGED_AT if retired else None, **fields,
    }


class Gateway(Client):
    """The fake Gateway client plus the transport the lifecycle calls are sent through."""

    def __init__(self, listings=None, refuse=None):
        super().__init__()
        self.listings, self.refuse, self.requests = listings or {}, refuse or {}, []

    def _request(self, path, *, model=None, params=None, method="GET", json_body=None, **_options):
        assert model is not None or method == "POST"
        self.requests.append((method, path, params, json_body))
        state = (params or {}).get("state", "active")
        refusal = self.refuse.get(method if method == "POST" else state)
        if refusal is not None:
            raise refusal
        if method == "POST":
            self.skill_value.update(
                state=_NEXT[path.rsplit("/", 1)[1]], status_reason=json_body["reason"],
                takedown_generation=json_body["takedown_generation"] + 1)
            return {"state": self.skill_value["state"]}
        if path.endswith("/raw"):
            return "the read-only copy"
        rows = [row for row in self.listings.get(state, [])
                if params.get("mine") != "true" or row["created_by_user_id"] == ME]
        return SimpleNamespace(next_cursor=None, skills=[
            SimpleNamespace(model_dump=lambda *, mode, row=row: dict(row)) for row in rows])

    def _decode_version_content(self, response):
        assert response == "the read-only copy"
        return _content(self.files), list(self.files)


def _sign_in(service, client, *scopes):
    """Bind the fake Gateway and an account that holds exactly ``scopes``."""
    def credentials(*, scope="wisdom:read"):
        if scope not in scopes:
            raise WisdomAuthError("scope not granted")

    service.client, service.account = client, SimpleNamespace(credentials=credentials)
    service.may_publish = lambda: "wisdom:publish" in scopes
    return client


@pytest.mark.parametrize("row, who, manage", [
    (_row(), ADMIN, ["unpublish", "takedown"]),
    (_row("archived", retired_by="author"), ADMIN, ["publish"]),
    (_row("archived", retired_by="admin"), ADMIN, ["publish"]),
    (_row("taken_down", retired_by="admin"), ADMIN, ["unpublish", "restore"]),
    (_row(creator=ME), AUTHOR, ["unpublish"]),
    (_row("archived", creator=ME, retired_by="author"), AUTHOR, ["publish"]),
    # Only an admin brings back what an admin retired.
    (_row("archived", creator=ME, retired_by="admin"), AUTHOR, []),
    (_row(creator=ME), READER, []),  # an author's own changes need the publish scope
    (_row(), AUTHOR, []),
    (_row("archived", retired_by="author"), AUTHOR, []),
])
def test_entry_offers_what_the_portal_manage_menu_offers(catalog, row, who, manage):
    entry = catalog[0].entry(row, who)
    assert entry["manage"] == manage
    assert entry["mine"] is (row["created_by_user_id"] == ME)
    assert entry["status"] == {"archived": "unpublished"}.get(row["state"], row["state"])
    assert entry["status_by"] == row["retired_by"]


def test_entry_explains_a_skill_that_is_not_live_and_offers_no_install(catalog):
    provider = catalog[0]
    live = provider.entry(_row(installation_status={"state": "not_installed"}), ADMIN)
    assert (live["status_reason"], live["status_changed_at_ms"]) == (None, None)
    assert live["provider"]["actions"] == ["install"]
    assert (live["usage"], live["usage_unit"]) == (4, "installs")
    assert live["published_at_ms"] == PUBLISHED_AT_MS
    assert live["requirements"] == ["Hermes 0.21.5+", "Sandbox only"]

    down = provider.entry(_row("taken_down", retired_by="admin", members_30d=None,
                               installation_status={"state": "not_installed"}), ADMIN)
    assert down["status_reason"] == "Superseded by the new template."
    assert down["status_changed_at_ms"] == CHANGED_AT_MS
    assert down["provider"]["actions"] == []
    assert (down["usage"], down["usage_unit"]) == (None, None)  # below the Gateway's minimum
    installed = {"state": "installed", "installed_version": 2, "latest_version": 3}
    kept = provider.entry(_row("archived", retired_by="author", members_30d=6,
                               installation_status=installed), ADMIN)
    assert kept["provider"]["actions"] == ["uninstall"]  # nothing serves the newer version
    assert (kept["usage"], kept["usage_unit"]) == (6, "members")


def test_entry_dates_and_requirements_describe_the_shown_version_only(catalog):
    recommended = _row(recommendation={"version": 2, "source": "admin_approval"})
    entry = catalog[0].entry(recommended, READER)
    assert entry["provider"]["version"] == "2"  # the row describes version 3
    assert (entry["published_at_ms"], entry["requirements"]) == (None, [])
    assert catalog[0].entry({"id": "skill-9", "slug": "release-notes"})["status"] == "active"


def test_search_lists_only_live_skills_unless_asked(catalog):
    provider, service, rows, _target, _closed = catalog
    client = _sign_in(service, Gateway({"archived": [_row("archived", retired_by="author")]}),
                      "wisdom:admin")
    for message in (request(query=""), request(query="", include_inactive=False)):
        items = provider.search({**message, "limit": 100})["data"]["items"]
        assert len(items) == len(rows) and {item["status"] for item in items} == {"active"}
    assert not client.requests
    wrong = provider.search(request(query="", include_inactive="true"))
    assert wrong["error"]["code"] == "invalid_request" and not client.requests


def test_include_inactive_adds_the_skills_this_viewer_may_see(catalog):
    provider, service, rows, _target, _closed = catalog
    listings = {
        "archived": [_row("archived", creator=ME, retired_by="author"),
                     _row("archived", retired_by="admin", id="skill-8", slug="old-runbook")],
        "taken_down": [_row("taken_down", retired_by="admin", id="skill-7", slug="leaky")],
    }
    client = _sign_in(service, Gateway(listings), "wisdom:publish")
    everything = request(query="", limit=100, include_inactive=True)
    mine = provider.search(everything)["data"]["items"][len(rows):]
    assert [(item["id"], item["status"], item["manage"]) for item in mine] == [
        ("skill-9", "unpublished", ["publish"])]
    assert [params for _method, _path, params, _body in client.requests] == [
        {"state": "archived", "mine": "true", "limit": "100"}]

    _sign_in(service, client, "wisdom:publish", "wisdom:admin")
    seen = provider.search(everything)["data"]["items"][len(rows):]
    assert {item["id"]: item["status"] for item in seen} == {
        "skill-9": "unpublished", "skill-8": "unpublished", "skill-7": "taken_down"}
    assert all("install" not in item["provider"]["actions"] for item in seen)
    found = provider.search(request(query="runbook", include_inactive=True))["data"]["items"]
    assert [item["id"] for item in found] == ["skill-8"]


def test_inactive_listing_is_bound_to_its_cursor_and_a_refusal_adds_nothing(catalog):
    provider, service, rows, _target, _closed = catalog
    refused = WisdomAuthError("refused", status=403, code="inactive_discovery_admin_only")
    _sign_in(service, Gateway(refuse={"archived": refused}), "wisdom:publish")
    page = provider.search(request(query="", limit=100, include_inactive=True))["data"]
    assert len(page["items"]) == len(rows)
    cursor = provider.search(request(query="", include_inactive=True))["data"]["next_cursor"]
    assert provider.search(request(query="", cursor=cursor))["error"]["code"] == "invalid_request"
    service.client.refuse = {"archived": WisdomUnavailable()}
    lost = provider.search(request(query="", include_inactive=True))
    assert lost["error"]["code"] == "provider_unavailable"  # never a silently shorter list


@pytest.mark.parametrize("action, reason", [
    ("unpublish", None), ("takedown", ""), ("restore", "   "), ("takedown", "x" * 1025),
    ("unpublish", 7), ("publish", "Ready again."), ("delete", "No longer needed."),
    (["takedown"], "No longer needed."), (None, None),
])
def test_manage_rejects_a_wrong_action_or_reason_before_any_work(catalog, action, reason):
    provider = catalog[0]
    provider.services = lambda: pytest.fail("an invalid request opened the account")
    result = provider.manage(request(id="skill-1", action=action, reason=reason))
    assert result["error"]["code"] == "invalid_request"


def test_manage_refuses_a_reason_the_gateway_cannot_store(catalog):
    provider = catalog[0]
    provider.services = lambda: pytest.fail("an invalid request opened the account")
    result = provider.manage(request(id="skill-1", action="takedown", reason="é" * 600))
    assert result["error"] == {
        "code": "invalid_request", "message": "That reason is too long. Shorten it and try again."}


def _skill(state="active", creator=TEAMMATE, retired_by=None):
    return {"state": state, "created_by_user_id": creator, "retired_by": retired_by}


@pytest.mark.parametrize("scopes, skill, action, code", [
    ((), _skill(), "unpublish", "permission_denied"),
    (("wisdom:publish",), _skill(), "unpublish", "permission_denied"),
    (("wisdom:publish",), _skill(creator=ME), "takedown", "permission_denied"),
    (("wisdom:publish",), _skill("archived", ME, "admin"), "publish", "permission_denied"),
    ((), _skill(creator=ME), "unpublish", "permission_denied"),
    (("wisdom:publish",), _skill("archived", ME, "author"), "unpublish", "review_changed"),
    (("wisdom:admin",), _skill(), "restore", "review_changed"),
    (("wisdom:admin",), _skill("taken_down", retired_by="admin"), "publish", "review_changed"),
    (("wisdom:admin",), _skill("archived", retired_by="admin"), "takedown", "review_changed"),
])
def test_manage_writes_nothing_the_viewer_is_not_offered(catalog, scopes, skill, action, code):
    provider, service, _rows, _target, _closed = catalog
    client = _sign_in(service, Gateway(), *scopes)
    client.skill_value.update(skill)
    reason = None if action == "publish" else "No longer needed."
    result = provider.manage(request(id="skill-1", action=action, reason=reason))
    assert result["error"]["code"] == code and not client.requests


@pytest.mark.parametrize("scope, state, action, expected", [
    ("wisdom:publish", "active", "unpublish", ("unpublish", "unpublished", ["publish"])),
    ("wisdom:publish", "archived", "publish", ("restore", "active", ["unpublish"])),
    ("wisdom:admin", "active", "takedown", ("takedown", "taken_down", ["unpublish", "restore"])),
    ("wisdom:admin", "taken_down", "restore", ("restore", "active", ["unpublish", "takedown"])),
    ("wisdom:admin", "taken_down", "unpublish", ("unpublish", "unpublished", ["publish"])),
])
def test_manage_changes_the_skill_at_the_state_it_read(catalog, scope, state, action, expected):
    provider, service = catalog[:2]
    route = expected[0]
    client = _sign_in(service, Gateway(), scope)
    client.skill_value.update(_skill(state, ME, None if state == "active" else "author"))
    client.listings = {_NEXT[route]: [_row(
        _NEXT[route], creator=ME, retired_by=scope.rsplit(":", 1)[1].replace("publish", "author"),
        id="skill-1", slug="managed-skill")]}
    reason = None if action == "publish" else "No longer needed."
    result = provider.manage(request(id="skill-1", action=action, reason=reason))
    assert result["ok"], result
    assert client.requests[0] == ("POST", f"skills/skill-1/{route}", None, {
        "reason": reason or PUBLISH_REASON, "takedown_generation": 7})
    entry = result["data"]["entry"]
    assert (entry["id"], entry["status"], entry["manage"]) == ("skill-1", *expected[1:])
    assert (entry["usage"], entry["usage_unit"]) == (4, "installs")  # read as it is listed
    assert entry["provider"]["author"] == "You"


def test_manage_result_falls_back_to_the_detail_when_the_listing_lacks_the_skill(catalog):
    provider, service, _rows, _target, _closed = catalog
    client = _sign_in(service, Gateway(), "wisdom:admin")
    client.skill_value.update(created_by_user_id=TEAMMATE)
    service.skill_detail = lambda skill_id: {
        "skill": dict(client.skill(skill_id).skill),
        "latest_version_detail": {"version": {
            "version": 2, "published_at": PUBLISHED_AT, "system_spec": SPEC,
            "author_description": "Runs the managed check."}},
    }
    result = provider.manage(request(id="skill-1", action="takedown", reason="Leaks a path."))
    entry = result["data"]["entry"]
    assert (entry["status"], entry["status_reason"]) == ("taken_down", "Leaks a path.")
    assert (entry["description"], entry["usage"]) == ("Runs the managed check.", None)
    assert (entry["published_at_ms"], entry["provider"]["version"]) == (PUBLISHED_AT_MS, "2")


@pytest.mark.parametrize("refusal, code", [
    (WisdomConflict("backend conflict", status=409, code="status_changed"), "review_changed"),
    (WisdomAuthError("backend refusal", status=403, code="insufficient_org_role"),
     "permission_denied"),
    (WisdomAuthError("backend sign-in", status=401), "sign_in_required"),
    (WisdomNotFound("backend lookup", status=404), "not_found"),
    (WisdomUnavailable(status=503), "provider_unavailable"),
    (RuntimeError("backend text"), "provider_error"),
])
def test_manage_maps_a_gateway_refusal_without_its_text(catalog, refusal, code):
    provider, service, _rows, _target, _closed = catalog
    client = _sign_in(service, Gateway(refuse={"POST": refusal}), "wisdom:admin")
    result = provider.manage(request(id="skill-1", action="takedown", reason="Leaks a path."))
    assert result["error"]["code"] == code and len(client.requests) == 1
    assert "backend" not in result["error"]["message"]


def _detail(client, **skill):
    client.skill_value.update(created_by_user_id=TEAMMATE, **skill)
    client.version_value.update(
        author_description="Adds the checklist.", published_at=PUBLISHED_AT,
        published_by_user_id=TEAMMATE, security_check={"checks": [
            {"key": "private_keys", "label": "Private keys", "status": "pass", "details": []},
            {"key": "live_credentials", "label": "Live credentials", "status": "pass",
             "details": []},
            {"key": "personal_information", "label": "Personal information",
             "status": "advisory", "details": ["An email address in notes.md.", 3]},
            {"key": "organization_policy", "label": "Organization policy",
             "status": "unavailable", "details": ["Not shown."]},
        ]})
    versions = [
        {"version": 1, "published_at": "2026-10-05T08:00:00.000Z", "author_description": None,
         "published_by_user_id": ME},
        {"version": 2, "published_at": PUBLISHED_AT, "published_by_user_id": TEAMMATE,
         "author_description": "Adds the checklist."},
    ]
    return {"skill": dict(client.skill_value), "versions": versions}


def test_inspect_adds_hash_checks_history_and_activity(catalog):
    provider, service, _rows, _target, _closed = catalog
    client = _sign_in(service, Gateway(), "wisdom:admin")
    detail = _detail(client, state="taken_down", retired_by="admin", status_reason="Leaks a path.",
                     status_changed_at=CHANGED_AT, status_actor_user_id=ME)
    service.skill_detail = lambda _id: detail
    service.notice_publishers = lambda refs, **_timeout: {
        (ref["skill_id"], ref["version"]): {"publisher_display_name": "A teammate"} for ref in refs}
    data = provider.inspect(request(id="skill-1", version="2"))["data"]

    assert data["content_hash"] == client.version_value["content_hash"]
    assert ("GET", "skills/skill-1/versions/2/raw", None, None) in client.requests
    assert not [call for call in client.calls if call[0] == "content"]  # nothing installable
    assert data["security_checks"] == [
        {"id": "private_keys", "label": "No detected credentials or private keys",
         "status": "passed", "detail": None},
        {"id": "personal_information", "label": "Personal information", "status": "failed",
         "detail": "An email address in notes.md."},
        {"id": "organization_policy", "label": "Organization policy", "status": "unknown",
         "detail": None},
    ]
    assert data["versions"] == [
        {"version": "2", "published_at_ms": PUBLISHED_AT_MS, "summary": "Adds the checklist.",
         "author": "A teammate"},
        {"version": "1", "published_at_ms": 1791187200000, "summary": None, "author": "You"},
    ]
    assert data["activity"] == [
        {"kind": "taken_down", "at_ms": CHANGED_AT_MS, "actor": "You", "actor_role": "admin",
         "reason": "Leaks a path."},
        {"kind": "published", "at_ms": PUBLISHED_AT_MS, "actor": "A teammate",
         "actor_role": "author", "reason": None},
    ]
    entry = data["entry"]
    assert (entry["status"], entry["manage"]) == ("taken_down", ["unpublish", "restore"])
    assert (entry["description"], entry["provider"]["author"]) == (
        "Adds the checklist.", "A teammate")
    assert entry["published_at_ms"] == PUBLISHED_AT_MS and entry["requirements"]


def test_inspect_of_a_live_skill_reports_only_what_the_gateway_says(catalog):
    provider, service, _rows, _target, _closed = catalog
    client = _sign_in(service, Gateway())
    detail = _detail(client)
    service.skill_detail = lambda _id: detail
    data = provider.inspect(request(id="skill-1", version="2"))["data"]
    assert not client.requests and ("content", "skill-1", 2) == client.calls[-1][:3]
    assert [event["kind"] for event in data["activity"]] == ["published"]
    assert data["activity"][0]["actor"] is None  # no Portal answer, no invented name
    assert [row["author"] for row in data["versions"]] == [None, "You"]
    assert (data["entry"]["status"], data["entry"]["manage"]) == ("active", [])

    detail["skill"].update(status_changed_at=CHANGED_AT, status_reason="Fixed the path.")
    restored = provider.inspect(request(id="skill-1", version="2"))["data"]["activity"][0]
    assert restored == {"kind": "restored", "at_ms": CHANGED_AT_MS, "actor": None,
                        "actor_role": None, "reason": "Fixed the path."}


def test_availability_names_the_team_and_the_viewers_role(catalog, monkeypatch):
    provider, service, _rows, _target, _closed = catalog
    owner = service.native_owner()
    cached = SimpleNamespace(logged_in=True, org_id=owner["organization_id"], org_name=" Acme ")
    monkeypatch.setitem(sys.modules, "hermes_cli.nous_account", SimpleNamespace(
        cached_nous_portal_account_info=lambda: cached))
    service.native_team_name = lambda: pytest.fail("the host already knows this team")
    _sign_in(service, Gateway(), "wisdom:admin")
    data = provider.availability(request())["data"]
    assert (data["organization"], data["role"], data["shares"]) == ("Acme", "admin", False)

    _sign_in(service, Gateway(), "wisdom:publish")
    cached.org_id = "another-organization"  # the host's snapshot is for a different team
    asked = []
    for account, portal_name, expected in [("account-3", "Acme Labs", "Acme Labs"),
                                           ("account-4", "Acme\nLabs", None)]:
        service.native_owner = lambda account=account: {**owner, "account_id": account}
        service.native_team_name = lambda name=portal_name: asked.append(name) or name
        for _read in range(2):  # the Portal is asked once, not on every read
            data = provider.availability(request())["data"]
            assert (data["organization"], data["role"], data["shares"]) == (
                expected, "member", True)
    assert asked == ["Acme Labs", "Acme\nLabs"]
