"""Display-only people facts on Desktop catalog rows (author, recency, installs)."""
# pylint: disable=missing-function-docstring,missing-class-docstring,protected-access
# pylint: disable=too-few-public-methods

from __future__ import annotations

import asyncio
from io import BytesIO
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from hermes_wisdom_plugin.catalog_people import (
    BATCH_SIZE, MAX_BATCHES_PER_READ, MAX_REFERENCES, PeopleNames, detail_row, mark_viewer,
    parse_references, resolve_names, scope_token,
)
from hermes_wisdom_plugin.desktop_api import build_router
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin.runtime import InvocationService


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def row(skill_id, creator, version=1, **extra):
    return {"id": skill_id, "slug": skill_id, "created_by_user_id": creator,
            "latest_version": version, **extra}


def ref(skill_id, creator, version=1):
    return skill_id, version, creator


class Lookup:
    """Portal stand-in: publisher of each exact version, names keyed by user."""

    def __init__(self, names, publishers=None, fail=False):
        self.names = names
        self.publishers = publishers or {}
        self.fail = fail
        self.calls = []

    def __call__(self, references):
        self.calls.append([dict(item) for item in references])
        if self.fail:
            return {}
        result = {}
        for item in references:
            key = (item["skill_id"], item["version"])
            publisher = self.publishers.get(key, item["skill_id"].split("-")[0])
            result[key] = {"published_by_user_id": publisher,
                           "publisher_display_name": self.names.get(publisher),
                           "team_display_name": "Team"}
        return result


def resolve(refs, lookup, names, *, binding=("b",), fence=None):
    return resolve_names(refs, viewer="me", lookup=lookup, binding=binding, names=names,
                         **({"fence": fence} if fence else {}))


def named(people):
    return {item["created_by_user_id"]: item["display_name"] for item in people}


def test_marking_rows_sends_nothing_says_you_and_drops_incoming_names():
    rows = [row("alex-a", "alex", created_by_display_name="Spoofed"), row("me-a", "me"),
            {"id": "x", "slug": "x"}]
    marked = mark_viewer(rows, viewer="me")
    assert [item["created_by_viewer"] for item in marked] == [False, True, False]
    assert all("created_by_display_name" not in item for item in marked)
    assert rows[0]["created_by_display_name"] == "Spoofed", "input rows are not mutated"


def test_one_lookup_per_distinct_author():
    names = PeopleNames(clock=Clock())
    lookup = Lookup({"alex": "Alex P", "sam": "Sam K"})
    people = resolve([ref("alex-a", "alex"), ref("alex-b", "alex", 3), ref("sam-a", "sam")],
                     lookup, names)
    assert named(people) == {"alex": "Alex P", "sam": "Sam K"}
    assert len(lookup.calls) == 1 and len(lookup.calls[0]) == 2  # one reference per author
    assert {item["skill_id"] for item in lookup.calls[0]} == {"alex-a", "sam-a"}


def test_namesake_people_stay_separate_people():
    names = PeopleNames(clock=Clock())
    lookup = Lookup({"alex": "Alex P", "alexp": "Alex P"})
    people = resolve([ref("alex-a", "alex"), ref("alexp-a", "alexp")], lookup, names)
    assert sorted(item["created_by_user_id"] for item in people) == ["alex", "alexp"]
    assert {item["display_name"] for item in people} == {"Alex P"}


def test_the_viewer_is_never_looked_up():
    names = PeopleNames(clock=Clock())
    lookup = Lookup({"me": "Me"})
    assert not resolve([ref("me-a", "me")], lookup, names)
    assert not lookup.calls


def test_names_are_cached_per_binding_and_expire():
    clock = Clock()
    names = PeopleNames(clock=clock)
    lookup = Lookup({"alex": "Alex P"})
    resolve([ref("alex-a", "alex")], lookup, names)
    again = resolve([ref("alex-z", "alex", 4)], lookup, names)
    assert named(again) == {"alex": "Alex P"} and len(lookup.calls) == 1
    other = resolve([ref("alex-a", "alex")], lookup, names, binding=("other-org",))
    assert named(other) == {"alex": "Alex P"} and len(lookup.calls) == 2, \
        "another organization never reads this one's names"
    clock.now += 601
    resolve([ref("alex-a", "alex")], lookup, names)
    assert len(lookup.calls) == 3


def test_reads_are_bounded_to_a_few_portal_batches():
    names = PeopleNames(clock=Clock())
    lookup = Lookup({})
    refs = [ref(f"user{index}-a", f"user{index}") for index in range(40)]
    resolve(refs, lookup, names)
    assert len(lookup.calls) == MAX_BATCHES_PER_READ
    assert all(len(batch) <= BATCH_SIZE for batch in lookup.calls)
    resolve(refs, lookup, names)  # the next read continues with authors not yet tried
    tried = {item["skill_id"] for batch in lookup.calls for item in batch}
    assert len(tried) == 2 * MAX_BATCHES_PER_READ * BATCH_SIZE


def test_a_failed_lookup_shows_no_names_and_pauses_retries():
    clock = Clock()
    names = PeopleNames(clock=clock)
    failing = Lookup({"alex": "Alex P"}, fail=True)
    assert not resolve([ref("alex-a", "alex")], failing, names)
    assert len(failing.calls) == 1
    resolve([ref("alex-a", "alex")], failing, names)
    assert len(failing.calls) == 1, "a rate-limited Portal is not retried on every keystroke"
    clock.now += 31
    working = Lookup({"alex": "Alex P"})
    assert named(resolve([ref("alex-a", "alex")], working, names)) == {"alex": "Alex P"}


def test_a_raising_lookup_returns_no_names():
    def broken(_references):
        raise RuntimeError("portal down")
    assert not resolve([ref("alex-a", "alex")], broken, PeopleNames(clock=Clock()))


def test_an_owner_change_during_the_portal_call_stores_nothing():
    names = PeopleNames(clock=Clock())
    lookup = Lookup({"alex": "Alex P"})

    def fence():
        raise WisdomAuthError("Collective Wisdom discovery owner changed")
    with pytest.raises(WisdomAuthError):
        resolve([ref("alex-a", "alex")], lookup, names, fence=fence)
    assert not names.known(("b",)) and not names.tried(("b",)) and not names.paused(("b",))


def test_a_different_publisher_name_is_not_attributed_to_the_creator():
    names = PeopleNames(clock=Clock())
    lookup = Lookup({"admin": "Admin A", "alex": "Alex P"},
                    publishers={("alex-a", 2): "admin"})
    people = resolve([ref("alex-a", "alex", 2), ref("admin-a", "admin")], lookup, names)
    assert named(people) == {"admin": "Admin A"}
    resolve([ref("alex-a", "alex", 2)], lookup, names)
    assert len(lookup.calls) == 1, "an answered reference is not asked again"


def test_unnamed_people_stay_unnamed_and_are_not_asked_again():
    names = PeopleNames(clock=Clock())
    lookup = Lookup({"alex": None})
    assert not resolve([ref("alex-a", "alex")], lookup, names)
    resolve([ref("alex-a", "alex")], lookup, names)
    assert len(lookup.calls) == 1, "a person without a display name is not asked again"


def test_reference_values_are_parsed_strictly_and_bounded():
    values = ["alex-a@1@alex", "x@2@did:privy:a@b", "bad id!@1@sam", "sam-b@0@sam",
              "sam-c@true@sam", "sam-d@1@", "sam-e@1@" + "s" * 129, "sam-f@1@sp ace", "nope"]
    assert parse_references(values) == [("alex-a", 1, "alex"), ("x", 2, "did:privy:a@b")]
    many = [f"s{index}@1@user{index}" for index in range(MAX_REFERENCES + 5)]
    assert len(parse_references(many)) == MAX_REFERENCES


def test_scope_tokens_differ_per_binding_and_hide_it():
    first = scope_token(("people", "https://portal", "org-1", "acct"))
    assert first == scope_token(("people", "https://portal", "org-1", "acct"))
    assert first != scope_token(("people", "https://portal", "org-2", "acct"))
    assert "org-1" not in first and len(first) == 24


def test_detail_row_projects_latest_published_version_and_dates():
    detail = {"skill": {"id": "s", "slug": "s", "created_by_user_id": "alex"}, "versions": [
        {"version": 1, "state": "published", "published_at": "2026-10-01T00:00:00Z"},
        {"version": 2, "published_at": "2026-12-01T00:00:00Z"},
        {"version": 3, "state": "withdrawn", "published_at": "2026-12-20T00:00:00Z"},
    ]}
    projected, version = detail_row(detail)
    assert version == 2
    assert "latest_version" not in projected, "install references keep the Gateway fields"
    assert projected["first_published_at"] == "2026-10-01T00:00:00Z"
    assert projected["latest_published_at"] == "2026-12-01T00:00:00Z"
    assert detail_row({"skill": "bad"}) is None
    assert detail_row({"skill": {"id": "s"}, "versions": []}) == ({"id": "s"}, None)


def _request(app, method, path):
    async def send():
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            return await http.request(method, path)
    return asyncio.run(send())


class CatalogService:
    def __init__(self, lookup=None):
        self.everyone = [
            row("alex-a", "alex", author_description="release notes", install_count=3,
                latest_published_at="2026-12-20T00:00:00Z"),
            row("sam-a", "sam", author_description="weekly report", install_count=0,
                latest_published_at="2026-12-01T00:00:00Z"),
        ]
        self.names = PeopleNames(clock=Clock())
        self.lookup = lookup or Lookup({"alex": "Alex P", "sam": "Sam K"})
        self.queries = []
        self.shown = []

    def search_skills(self, query=None):
        self.queries.append(query)
        needle = (query or "").strip().lower()
        return [dict(item) for item in self.everyone
                if not needle or needle in item["author_description"]]

    def catalog_people(self, rows):
        return mark_viewer(rows, viewer="me"), "scope-1"

    def catalog_names(self, references, *, scope=None):
        assert scope in (None, "scope-1")
        return {"scope": "scope-1",
                "people": resolve(references, self.lookup, self.names)}

    def show(self, skill_id):
        self.shown.append(skill_id)
        return {"skill": {"id": skill_id, "slug": skill_id, "created_by_user_id": "sam"},
                "versions": [{"version": 1, "published_at": "2026-12-01T00:00:00Z"}],
                "installation_status": {"state": "not_installed"}}


def _app(service):
    app = FastAPI()
    app.include_router(build_router(lambda: service))
    return app


def _unreachable_portal(_references):
    raise AssertionError("the catalog list must not wait for the Portal")


def test_catalog_route_never_waits_for_names():
    service = CatalogService(lookup=_unreachable_portal)
    body = _request(_app(service), "GET", "/catalog").json()
    assert [item["id"] for item in body["skills"]] == ["alex-a", "sam-a"]
    assert all("created_by_display_name" not in item for item in body["skills"])
    assert body["skills"][0]["install_count"] == 3
    assert body["people_scope"] == "scope-1"


def test_catalog_search_is_one_gateway_search_without_an_unfiltered_walk():
    service = CatalogService(lookup=_unreachable_portal)
    skills = _request(_app(service), "GET", "/catalog?q=weekly").json()["skills"]
    assert [item["id"] for item in skills] == ["sam-a"]
    assert service.queries == ["weekly"], "a search never adds a full listing walk"
    assert _request(_app(service), "GET", "/catalog?q=alex").json()["skills"] == []
    assert service.queries == ["weekly", "alex"]


def test_catalog_people_slug_still_opens_skill_details_without_refs():
    service = CatalogService()
    response = _request(_app(service), "GET", "/catalog/people")
    assert response.status_code == 200
    assert service.shown == ["people"]
    assert response.json()["skill"]["slug"] == "people"
    assert response.json()["people_version"] == 1
    assert not service.lookup.calls


def test_catalog_people_route_names_requested_creators_only():
    service = CatalogService()
    response = _request(_app(service), "GET",
                        "/catalog/people?ref=alex-a%401%40alex&ref=sam-a%401%40sam&ref=bad")
    assert response.status_code == 200
    assert response.json() == {"scope": "scope-1", "people": [
        {"created_by_user_id": "alex", "display_name": "Alex P"},
        {"created_by_user_id": "sam", "display_name": "Sam K"}]}
    assert not service.shown, "the names read is not captured by the detail route"
    assert not service.queries, "the names read never walks the Gateway"


def test_catalog_detail_route_carries_dates_and_the_named_version_without_a_lookup():
    service = CatalogService(lookup=_unreachable_portal)
    detail = _request(_app(service), "GET", "/catalog/sam-a").json()
    assert "created_by_display_name" not in detail["skill"]
    assert detail["skill"]["created_by_viewer"] is False
    assert detail["skill"]["latest_published_at"] == "2026-12-01T00:00:00Z"
    assert "latest_version" not in detail["skill"]
    assert detail["people_version"] == 1 and detail["people_scope"] == "scope-1"
    assert detail["installation_status"] == {"state": "not_installed"}


class Response:
    status_code = 200

    def __init__(self, rows):
        self.headers = {}
        self.raw = BytesIO(json.dumps({"publishers": rows}).encode())

    def close(self):
        pass


class Transport:
    def __init__(self, rows, on_request=None):
        self.rows = rows
        self.calls = []
        self.on_request = on_request

    def request(self, method, url, **options):
        self.calls.append((method, url, options))
        if self.on_request:
            self.on_request()
        return Response(self.rows)


class Account:
    portal_base_url = "https://portal.nousresearch.com"
    session_key = "session-1"

    def credentials(self):
        return SimpleNamespace(access_token="private-fixture")


def _runtime(transport, owner):
    service = InvocationService.__new__(InvocationService)
    service.discovery_owner = lambda: dict(owner[0])
    service.account = Account()
    service.client = SimpleNamespace(session=transport, close=lambda: None)
    return service


ALEX = [{"skill_id": "alex-a", "version": 1, "published_by_user_id": "alex",
         "publisher_display_name": "Alex P", "team_display_name": "Team"}]


def test_runtime_marks_rows_and_scopes_them_without_any_request(monkeypatch):
    from hermes_wisdom_plugin import catalog_people  # pylint: disable=import-outside-toplevel
    monkeypatch.setattr(catalog_people, "SHARED_NAMES", PeopleNames(clock=Clock()))
    owner = [{"account_id": "me", "organization_id": "org", "base_url": "https://gw"}]
    transport = Transport(ALEX)
    service = _runtime(transport, owner)
    rows, scope = service.catalog_people([row("alex-a", "alex"), row("mine", "me")])
    assert [item["created_by_viewer"] for item in rows] == [False, True]
    assert not transport.calls
    owner[0] = {**owner[0], "organization_id": "org-2"}
    assert service.catalog_people([])[1] != scope, "another organization has another scope"


def test_catalog_names_reject_stale_pages_before_contacting_portal(monkeypatch):
    from hermes_wisdom_plugin import catalog_people  # pylint: disable=import-outside-toplevel
    monkeypatch.setattr(catalog_people, "SHARED_NAMES", PeopleNames(clock=Clock()))
    owner = [{"account_id": "me", "organization_id": "org", "base_url": "https://gw"}]
    transport = Transport(ALEX)
    service = _runtime(transport, owner)
    app = _app(service)
    path = "/catalog/people?ref=alex-a%401%40alex&scope="
    _, scope = service.catalog_people([])
    owner[0] = {**owner[0], "organization_id": "org-2"}
    assert _request(app, "GET", path + scope).status_code == 401
    assert not transport.calls
    _, current = service.catalog_people([])
    assert _request(app, "GET", path + current).json()["people"][0]["display_name"] == "Alex P"
    assert len(transport.calls) == 1


def test_runtime_catalog_names_use_the_portal_batch_with_a_short_timeout(monkeypatch):
    from hermes_wisdom_plugin import catalog_people  # pylint: disable=import-outside-toplevel
    monkeypatch.setattr(catalog_people, "SHARED_NAMES", PeopleNames(clock=Clock()))
    owner = [{"account_id": "me", "organization_id": "org", "base_url": "https://gw"}]
    transport = Transport(ALEX)
    service = _runtime(transport, owner)
    result = service.catalog_names([("alex-a", 1, "alex"), ("mine", 1, "me")])
    assert result == {"scope": service.catalog_people([])[1],
                      "people": [{"created_by_user_id": "alex", "display_name": "Alex P"}]}
    assert len(transport.calls) == 1
    assert transport.calls[0][2]["timeout"] == catalog_people.LOOKUP_TIMEOUT
    assert transport.calls[0][2]["json"] == {"references": [{"skill_id": "alex-a", "version": 1}]}


def test_runtime_catalog_names_fail_closed_and_cache_nothing_when_the_owner_changes(monkeypatch):
    from hermes_wisdom_plugin import catalog_people  # pylint: disable=import-outside-toplevel
    memory = PeopleNames(clock=Clock())
    monkeypatch.setattr(catalog_people, "SHARED_NAMES", memory)
    owner = [{"account_id": "me", "organization_id": "org", "base_url": "https://gw"}]

    def switch():
        owner[0] = {"account_id": "me", "organization_id": "org-2", "base_url": "https://gw"}
    transport = Transport(ALEX, on_request=switch)
    service = _runtime(transport, owner)
    with pytest.raises(WisdomAuthError, match="owner changed"):
        service.catalog_names([("alex-a", 1, "alex")])
    assert not memory._names and not memory._tried and not memory._paused_until, \
        "a Portal answer that straddles an organization switch is never cached"
    transport.on_request = None
    service.catalog_names([("alex-a", 1, "alex")])
    assert len(transport.calls) == 2, "the new organization asks for itself"
