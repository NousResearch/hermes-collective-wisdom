"""Owner-bound read-only discovery operations."""

# pylint: disable=missing-class-docstring,missing-function-docstring,too-few-public-methods

from __future__ import annotations

from copy import deepcopy
import time
from types import SimpleNamespace

import pytest

from test_client import Response, Session
from hermes_wisdom_plugin.catalog_deadline import deadline_scope
from hermes_wisdom_plugin.client import WisdomClient, WisdomGatewayCredentials
from hermes_wisdom_plugin.discovery import MAX_DISCOVERY_PAGES, Discovery
from hermes_wisdom_plugin.errors import WisdomNotFound, WisdomUnavailable, WisdomValidationError
from hermes_wisdom_plugin.listing_cache import ListingCache


class _Model(SimpleNamespace):
    def model_dump(self, *, mode):
        assert mode == "json"
        return deepcopy(self.value)


def _item(**overrides):
    value = {
        "id": "skill-1",
        "slug": "incident-handoff",
        "author_description": "Summarize an incident",
    }
    value.update(overrides)
    return _Model(value=value)


def _page(items, cursor=None):
    value = {
        "skills": [item.model_dump(mode="json") for item in items],
        "next_cursor": cursor,
    }
    return _Model(value=value, skills=items, next_cursor=cursor)


def _detail(skill_id="skill-1", versions=None):
    value = {
        "skill": {"id": skill_id, "slug": "incident-handoff"},
        "versions": deepcopy(versions or [{"version": 2}, {"version": 1}]),
    }
    return _Model(value=value, versions=value["versions"])


class _Client:
    def __init__(self):
        self.pages = [_page([_item()])]
        self.skill_calls = []
        self.version_calls = []
        self.list_calls = []

    def list_skills(self, *, cursor=None, limit=None, q=None):
        self.list_calls.append({"cursor": cursor, "limit": limit, "q": q})
        index = 0 if cursor is None else int(cursor)
        return self.pages[index]

    def skill(self, skill_id):
        self.skill_calls.append(skill_id)
        return _detail(skill_id)

    def version(self, skill_id, version):
        self.version_calls.append((skill_id, version))
        value = {
            "skill": {"id": skill_id, "slug": "incident-handoff"},
            "version": {"version": version, "author_description": "Latest"},
        }
        return _Model(value=value)


def _discovery(client=None, checks=None):
    checks = checks if checks is not None else []
    return Discovery(
        client or _Client(),
        lambda: checks.append("owner"),
        "https://portal.example/",
        "nas_organisation:team one",
    )


def test_list_skills_preserves_wire_shape_and_checks_owner_before_and_after():
    checks = []
    result = _discovery(checks=checks).list_skills()

    assert result == {
        "skills": [
            {
                "id": "skill-1",
                "slug": "incident-handoff",
                "author_description": "Summarize an incident",
            }
        ],
        "next_cursor": None,
    }
    assert checks == ["owner", "owner"]


def test_probe_reads_one_unenriched_row_between_owner_checks():
    """Availability needs authority and reachability, not a status for every row."""
    client, checks, enriched = _Client(), [], []
    discovery = Discovery(
        client, lambda: checks.append("owner"), "https://portal.example", "org-1",
        installation_status=lambda *args: enriched.append(args) or {"state": "not_installed"},
    )

    assert discovery.probe() is None
    assert client.list_calls == [{"cursor": None, "limit": 1, "q": None}]
    assert checks == ["owner", "owner"]
    assert not enriched


def test_local_status_overwrites_untrusted_remote_status():
    client = _Client()
    client.pages = [_page([_item(
        latest_version=2,
        installation_status={"state": "installed", "text": "remote claim"},
    )])]
    discovery = Discovery(
        client, lambda: None, "https://portal.example", "org-1",
        installation_status=lambda _skill_id, _slug, latest: {
            "state": "not_installed", "text": "Not installed",
            "installed_version": None, "latest_version": latest,
        },
    )

    result = discovery.search_skills()

    assert result[0]["installation_status"]["text"] == "Not installed"


def test_owner_is_rechecked_when_client_raises():
    checks = []
    client = _Client()
    client.list_skills = lambda **_kwargs: (_ for _ in ()).throw(TimeoutError("late"))

    with pytest.raises(TimeoutError, match="late"):
        _discovery(client, checks).search_skills()

    assert checks == ["owner", "owner"]


def test_search_forwards_the_trimmed_query_to_every_gateway_page_and_filters_nothing_locally():
    """The Gateway matches slug and author_description (ILIKE); the plugin no longer
    re-filters rows against fields the listing does not carry (display names)."""
    client = _Client()
    client.pages = [
        _page([_item(id="one", slug="Deploy")], "1"),
        _page([_item(id="two", slug="other", author_description="a DEPLOYer wrote this")]),
    ]
    checks = []

    result = _discovery(client, checks).search_skills("  DEPLOY  ")

    assert [item["id"] for item in result] == ["one", "two"]
    assert client.list_calls == [
        {"cursor": None, "limit": 100, "q": "DEPLOY"},
        {"cursor": "1", "limit": 100, "q": "DEPLOY"},
    ]
    assert len(checks) == 4


@pytest.mark.parametrize("query", [None, "", "   "])
def test_blank_queries_walk_the_whole_listing_at_one_hundred_per_page(query):
    client = _Client()
    client.pages = [_page([_item(id="one")], "1"), _page([_item(id="two")])]

    result = _discovery(client).search_skills(query)

    assert [item["id"] for item in result] == ["one", "two"]
    assert client.list_calls == [
        {"cursor": None, "limit": 100, "q": None},
        {"cursor": "1", "limit": 100, "q": None},
    ]


def _cached_discovery(client, checks, cache, **overrides):
    """Discovery over ``cache``; ``overrides``: key, ttl, status."""
    return Discovery(
        client, lambda: checks.append("owner"), "https://portal.example", "org-1",
        installation_status=overrides.get("status"),
        listing_cache=cache, listing_cache_key=overrides.get("key", ("binding",)),
        listing_cache_ttl=overrides.get("ttl", 60),
    )


def test_unfiltered_results_are_equal_with_and_without_the_cache_and_hits_skip_the_gateway():
    cache = ListingCache()
    pages = [
        _page([_item(id="old", latest_published_at="2026-09-17T00:32:42.877Z",
                     latest_version=1)], "1"),
        _page([_item(id="newest", latest_published_at="2026-10-22T17:21:16.842Z",
                     latest_version=3)]),
    ]
    def status(_skill_id, _slug, latest):
        return {"state": "not_installed", "latest_version": latest}
    plain_client, plain_checks = _Client(), []
    plain_client.pages = pages
    cached_client, cached_checks = _Client(), []
    cached_client.pages = pages

    plain = Discovery(plain_client, lambda: plain_checks.append("owner"),
                      "https://portal.example", "org-1",
                      installation_status=status).search_skills()
    first = _cached_discovery(cached_client, cached_checks, cache, status=status).search_skills()
    second = _cached_discovery(cached_client, cached_checks, cache, status=status).search_skills()

    assert plain == first == second
    assert [item["id"] for item in second] == ["newest", "old"]
    assert second[0]["installation_status"] == {"state": "not_installed", "latest_version": 3}
    assert len(cached_client.list_calls) == 2  # one walk of two pages, then served from the cache
    # Both paths additionally fence the result after local installation enrichment.
    assert plain_checks == ["owner"] * 5
    assert cached_checks == plain_checks + ["owner", "owner"]


def test_cache_hits_apply_the_current_local_installation_status():
    """Only the Gateway rows are cached; what is installed locally is read fresh."""
    cache, client = ListingCache(), _Client()
    client.pages = [_page([_item(latest_version=2)])]

    before = _cached_discovery(
        client, [], cache, status=lambda *_: {"state": "not_installed"},
    ).search_skills()
    after = _cached_discovery(
        client, [], cache, status=lambda *_: {"state": "installed", "installed_version": 2},
    ).search_skills()

    assert before[0]["installation_status"] == {"state": "not_installed"}
    assert after[0]["installation_status"] == {"state": "installed", "installed_version": 2}
    assert len(client.list_calls) == 1


def test_cache_hit_still_runs_the_owner_check_and_the_catalog_deadline():
    cache, client = ListingCache(), _Client()
    _cached_discovery(client, [], cache).search_skills()

    switched = Discovery(
        client, lambda: (_ for _ in ()).throw(WisdomValidationError("owner changed")),
        "https://portal.example", "org-1",
        listing_cache=cache, listing_cache_key=("binding",), listing_cache_ttl=60,
    )
    with pytest.raises(WisdomValidationError, match="owner changed"):
        switched.search_skills()
    with deadline_scope(int(time.time() * 1000) + 30):
        time.sleep(0.05)
        with pytest.raises(WisdomUnavailable):
            _cached_discovery(client, [], cache).search_skills()
    assert len(client.list_calls) == 1


def test_queries_bypass_the_cache_and_cache_misses_follow_key_and_ttl():
    clock = {"now": 0.0}
    cache, client = ListingCache(clock=lambda: clock["now"]), _Client()
    _cached_discovery(client, [], cache).search_skills()

    _cached_discovery(client, [], cache).search_skills("incident")
    _cached_discovery(client, [], cache, key=("other-binding",)).search_skills()
    clock["now"] = 61
    _cached_discovery(client, [], cache).search_skills()

    assert [(call["cursor"], call["q"]) for call in client.list_calls] == [
        (None, None), (None, "incident"), (None, None), (None, None),
    ]


def test_cache_misses_do_not_store_a_failed_walk():
    cache, client = ListingCache(), _Client()
    client.pages = [_page([], "1"), _page([], "1")]
    with pytest.raises(WisdomValidationError, match="repeated"):
        _cached_discovery(client, [], cache).search_skills()

    client.pages = [_page([_item(id="fixed")])]
    rows = _cached_discovery(client, [], cache).search_skills()
    assert [item["id"] for item in rows] == ["fixed"]


def test_cache_wiring_requires_a_key_and_a_non_negative_ttl():
    with pytest.raises(ValueError):
        Discovery(_Client(), lambda: None, "https://portal.example", "org-1",
                  listing_cache=ListingCache(), listing_cache_key=None)
    with pytest.raises(ValueError):
        Discovery(_Client(), lambda: None, "https://portal.example", "org-1",
                  listing_cache=ListingCache(), listing_cache_key=("k",), listing_cache_ttl=-1)


def test_search_rejects_repeated_cursor():
    client = _Client()
    client.pages = [_page([], "1"), _page([], "1")]

    with pytest.raises(WisdomValidationError, match="repeated"):
        _discovery(client).search_skills()


def test_search_enforces_one_hundred_page_limit():
    class EndlessClient(_Client):
        def list_skills(self, *, cursor=None, **_page_options):
            number = int(cursor or 0)
            return _page([], str(number + 1))

    checks = []
    with pytest.raises(WisdomValidationError, match="page limit"):
        _discovery(EndlessClient(), checks).search_skills()

    assert len(checks) == MAX_DISCOVERY_PAGES * 2


def test_resolve_prefers_id_then_uses_one_exact_case_sensitive_slug():
    client = _Client()

    def skill(skill_id):
        client.skill_calls.append(skill_id)
        if skill_id in {"incident-handoff", "Incident-Handoff"}:
            raise WisdomNotFound("opaque miss")
        return _detail(skill_id)

    client.skill = skill
    assert _discovery(client).resolve_skill("skill-1")["skill"]["id"] == "skill-1"
    assert _discovery(client).resolve_skill("incident-handoff")["skill"]["id"] == "skill-1"
    with pytest.raises(WisdomNotFound, match="Team skill not found"):
        _discovery(client).resolve_skill("Incident-Handoff")


def test_resolve_prefers_exact_name_when_another_skill_has_matching_id():
    class CollisionClient(_Client):
        def __init__(self):
            super().__init__()
            self.pages = [_page([_item(id="skill-1", slug="incident-handoff")])]

        def skill(self, skill_id):
            self.skill_calls.append(skill_id)
            if skill_id == "incident-handoff":
                return _Model(value={"skill": {"id": skill_id, "slug": "other-skill"},
                                     "versions": []}, versions=[])
            return _detail(skill_id)

    client = CollisionClient()
    assert _discovery(client).resolve_skill("incident-handoff")["skill"]["id"] == "skill-1"
    assert client.skill_calls == ["incident-handoff", "skill-1"]


def test_resolve_keeps_missing_and_ambiguous_slug_opaque():
    client = _Client()
    client.skill = lambda _skill_id: (_ for _ in ()).throw(WisdomNotFound("secret"))
    client.pages = [
        _page(
            [
                _item(id="one", slug="duplicate"),
                _item(id="two", slug="duplicate"),
            ]
        )
    ]

    with pytest.raises(WisdomNotFound, match="Team skill not found"):
        _discovery(client).resolve_skill("duplicate")


def test_show_fetches_only_latest_positive_published_version_and_portal_url():
    client = _Client()
    versions = [
        {"version": True},
        {"version": -1},
        {"version": 0},
        {"version": 9, "state": "draft"},
        {"version": 3, "state": "published"},
        {"version": 2},
    ]
    client.skill = lambda skill_id: _detail(skill_id, versions)

    result = _discovery(client).show("skill/a")

    assert client.version_calls == [("skill/a", 3)]
    assert result["latest_version_detail"]["version"]["version"] == 3
    assert result["portal_url"] == (
        "https://portal.example/wisdom/skills/skill%2Fa?"
        "org_id=nas_organisation%3Ateam+one"
    )
    assert "local_compatibility" not in result
    assert "local_installation" not in result


def test_versions_returns_authoritative_index_with_owner_checks():
    checks = []
    result = _discovery(checks=checks).versions("skill-1")

    assert result == [{"version": 2}, {"version": 1}]
    assert checks == ["owner", "owner"]


@pytest.mark.parametrize(
    "arguments",
    [
        (object(), lambda: None, "https://portal.example", "org"),
        (_Client(), object(), "https://portal.example", "org"),
        (_Client(), lambda: None, "", "org"),
        (_Client(), lambda: None, "https://portal.example", ""),
    ],
)
def test_constructor_rejects_malformed_dependencies(arguments):
    with pytest.raises((TypeError, ValueError)):
        Discovery(*arguments)


@pytest.mark.parametrize("value", [None, "", "\x00bad"])
def test_public_reads_reject_malformed_references(value):
    with pytest.raises(WisdomValidationError, match="reference"):
        _discovery().show(value)


def test_show_uses_canonical_org_route_when_slug_is_verified():
    discovery = Discovery(
        _Client(), lambda: None, "https://portal.example/", "org-1",
        org_slug=lambda: "incident-team",
    )
    assert discovery.show("skill/a")["portal_url"] == (
        "https://portal.example/orgs/incident-team/wisdom/skills/skill%2Fa"
    )


@pytest.mark.parametrize("slug", [lambda: None, lambda: (_ for _ in ()).throw(OSError())])
def test_show_falls_back_to_slug_resolving_redirect_route(slug):
    discovery = Discovery(
        _Client(), lambda: None, "https://portal.example", "org-1", org_slug=slug,
    )
    assert discovery.show("skill-1")["portal_url"] == (
        "https://portal.example/wisdom/skills/skill-1?org_id=org-1"
    )


def test_show_reads_the_org_slug_inside_the_owner_checked_path():
    """A switch observed around the slug read fails closed instead of linking."""
    state = {"switched": False}
    def check_owner():
        if state["switched"]:
            raise WisdomValidationError("owner changed")
    def org_slug():
        state["switched"] = True
        return "team-one"
    discovery = Discovery(
        _Client(), check_owner, "https://portal.example", "org-1", org_slug=org_slug,
    )
    with pytest.raises(WisdomValidationError, match="owner changed"):
        discovery.show("skill-1")


def test_portal_skill_url_carries_version_on_both_routes():
    from hermes_wisdom_plugin.portal_urls import portal_skill_url  # pylint: disable=import-outside-toplevel
    assert portal_skill_url("https://p.example/", "s 1", org_slug="team",
                            organization_id="org-1", version=3) == (
        "https://p.example/orgs/team/wisdom/skills/s%201?version=3")
    assert portal_skill_url("https://p.example", "s1", org_slug=None,
                            organization_id="org 1", version=2) == (
        "https://p.example/wisdom/skills/s1?org_id=org+1&version=2")


def test_search_lists_newest_publication_first_across_pages():
    client = _Client()
    client.pages = [
        _page([_item(id="old", latest_published_at="2026-09-17T00:32:42.877Z"),
               _item(id="undated")], "1"),
        _page([_item(id="newest", latest_published_at="2026-10-22T17:21:16.842Z"),
               _item(id="first-only", first_published_at="2026-10-01T08:00:00.000Z")]),
    ]

    result = _discovery(client).search_skills()

    assert [item["id"] for item in result] == ["newest", "first-only", "old", "undated"]


def _real_client(response):
    """The real wire client over a recording session (what every surface calls)."""
    def credentials():
        return WisdomGatewayCredentials("https://gateway.example", "token", "org-1")
    return WisdomClient(
        credentials, "org-1", session=Session(response),
        install_credential_provider=credentials, publish_credential_provider=credentials,
    )


@pytest.mark.parametrize(
    "query",
    ["x" * 300, "a\x00b", "  " + "y" * 257 + "  "],
    ids=["300 chars", "NUL inside", "257 chars once trimmed"],
)
def test_a_query_the_gateway_would_refuse_finds_nothing_as_the_local_filter_did(query):
    """main matched these locally and found nothing (one Gateway call, ``[]``); the
    Skills tab, slash browse and resolve_skill must still get ``[]``, never a
    validation error, and nothing is sent for a query the Gateway rejects."""
    client = _real_client(Response(200, {"skills": [], "next_cursor": None}))

    result = Discovery(client, lambda: None, "https://portal.example", "org-1").search_skills(query)

    assert result == []
    assert client.session.calls == []


def test_resolving_an_overlong_reference_stays_an_opaque_not_found():
    client = _real_client(Response(404, {"error": "not_found"}))
    discovery = Discovery(client, lambda: None, "https://portal.example", "org-1")

    with pytest.raises(WisdomNotFound):
        discovery.resolve_skill("x" * 300)


@pytest.mark.parametrize("query", [None, "matching"])
def test_shared_catalog_remains_newest_first_regardless_of_recommendations_or_usage(query):
    client = _Client()
    client.pages = [_page([
        _item(id="busy", latest_published_at="2026-02-01", members_30d=9),
        _item(id="picked", latest_published_at="2026-01-01", recommendation={"version": 1}),
        _item(id="quiet", latest_published_at="2026-03-01", members_30d=None),
    ])]

    result = _discovery(client).search_skills(query)

    assert [item["id"] for item in result] == ["quiet", "busy", "picked"]
