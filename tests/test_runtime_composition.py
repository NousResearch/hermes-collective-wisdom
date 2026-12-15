"""Real runtime/service composition with only account, host and Gateway faked."""
# pylint: disable=missing-function-docstring,too-few-public-methods
# pylint: disable=protected-access,redefined-outer-name

from collections import Counter
from copy import deepcopy
from types import SimpleNamespace

import pytest

from installed_test_support import JsonState
from test_contribution_review import reviewer
from test_direct_services import Account, Capability, Identity
from test_publication import RecordingPublicationClient
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin import listing_cache, runtime
from hermes_wisdom_plugin.contract import org_directory_name
from hermes_wisdom_plugin.commands import parse_slash, run_slash
from hermes_wisdom_plugin.runtime import InvocationService


class Gateway(RecordingPublicationClient):
    """In-memory enrollment/publication boundary; never contacts a service."""

    def capability(self):
        return Capability(features=["wisdom"])

    def register_identity(self, installation_id):
        return Identity(installation_id=installation_id, state="active")


class Model(SimpleNamespace):
    """Small Gateway response fixture with the production serialization seam."""

    def model_dump(self, *, mode):
        assert mode == "json"
        return deepcopy(self.value)


def test_catalog_browse_renders_owner_local_managed_install_status(tmp_path, monkeypatch):
    profile = ("fixture", tmp_path / "profile")
    root = tmp_path / "runtime-state"
    state = JsonState(root)
    service = InvocationService(root, profile, state=state)
    owner = {
        "profile_name": profile[0], "profile_home": str(profile[1]),
        "account_id": "account-1", "organization_id": "org-1",
        "base_url": "https://gateway.example", "installation_id": "install-1",
    }
    target = (
        profile[1] / "skills" / "_wisdom" / org_directory_name(owner["organization_id"])
        / "incident-handoff"
    )
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("# Managed\n", encoding="utf-8")
    service.installed.record_install({
        "skill_id": "skill-1", "slug": "incident-handoff", "version": 1,
        "content_hash": "sha256:one", "baseline": {"SKILL.md": "sha256:one"},
        "target_path": str(target), "update_mode": "MANUAL", "state": "active",
        "owner": owner,
    })
    item = Model(value={
        "id": "skill-1", "slug": "incident-handoff", "latest_version": 2,
        "author_description": "Summarize an incident",
    })
    service.account = SimpleNamespace(
        portal_base_url="https://portal.example", organization_id="org-1"
    )
    service.client = SimpleNamespace(
        list_skills=lambda **_kwargs: Model(
            value={"skills": [item.value], "next_cursor": None},
            skills=[item], next_cursor=None,
        ),
        skill=lambda _skill_id: None,
        version=lambda _skill_id, _version: None,
    )
    monkeypatch.setattr(service, "require_setup", lambda: None)
    monkeypatch.setattr(service, "_installation_owner", lambda: owner)
    monkeypatch.setattr(service, "check_owner", lambda: owner)
    monkeypatch.setattr("hermes_wisdom_plugin.runtime.current_profile", lambda: profile)

    rows = service.search_skills()
    rendered = run_slash(parse_slash("browse"), service)

    assert rows[0]["installation_status"] == {
        "state": "installed", "text": "Installed v1 · update to v2 available",
        "installed_version": 1, "latest_version": 2,
    }
    assert "| `" in rendered and "| v2 | v1 (update to v2) |" in rendered


def _browse_service(tmp_path, monkeypatch, calls, *, profile_name="fixture",  # pylint: disable=too-many-arguments
                    installation_id="install-1", base_url="https://gateway.example",
                    organization_id="org-1", account_id="account-1"):
    profile = (profile_name, tmp_path / profile_name)
    root = tmp_path / f"runtime-state-{profile_name}-{installation_id}"
    service = InvocationService(root, profile, state=JsonState(root))
    owner = {
        "profile_name": profile[0], "profile_home": str(profile[1]),
        "account_id": account_id, "organization_id": organization_id,
        "base_url": base_url, "installation_id": installation_id,
    }
    item = Model(value={"id": "skill-1", "slug": "incident-handoff", "latest_version": 2})
    service.account = SimpleNamespace(
        portal_base_url="https://portal.example", organization_id="org-1",
    )
    service.client = SimpleNamespace(
        list_skills=lambda **kwargs: calls.append((profile_name, installation_id, kwargs)) or Model(
            value={"skills": [item.value], "next_cursor": None}, skills=[item], next_cursor=None,
        ),
        skill=lambda _skill_id: None,
        version=lambda _skill_id, _version: None,
    )
    monkeypatch.setattr(service, "require_setup", lambda: None)
    monkeypatch.setattr(service, "_installation_owner", lambda: owner)
    monkeypatch.setattr(service, "check_owner", lambda: owner)
    monkeypatch.setattr("hermes_wisdom_plugin.runtime.current_profile", lambda: profile)
    return service


def test_unfiltered_catalog_walks_are_shared_per_owner_binding_for_sixty_seconds(
    tmp_path, monkeypatch,
):
    """Two invocations (two services, as the Desktop routes build them) share one walk;
    a Gateway write or another binding (profile, enrollment) walks again."""
    calls = []

    first = _browse_service(tmp_path, monkeypatch, calls).search_skills()
    second = _browse_service(tmp_path, monkeypatch, calls).search_skills()
    assert first == second
    assert [call[2] for call in calls] == [{"cursor": None, "limit": 100, "q": None}]

    _browse_service(tmp_path, monkeypatch, calls, profile_name="other").search_skills()
    _browse_service(tmp_path, monkeypatch, calls, installation_id="install-2").search_skills()
    assert [(call[0], call[1]) for call in calls] == [
        ("fixture", "install-1"), ("other", "install-1"), ("fixture", "install-2"),
    ]

    listing_cache.invalidate()  # what every Gateway write does (test_listing_cache_invalidation)
    _browse_service(tmp_path, monkeypatch, calls).search_skills()
    assert len(calls) == 4

    _browse_service(tmp_path, monkeypatch, calls).search_skills("incident")
    assert calls[-1][2] == {"cursor": None, "limit": 100, "q": "incident"}


@pytest.mark.parametrize(
    "other_binding",
    [
        {"base_url": "https://other-gateway.example"},
        {"organization_id": "org-2"},
        {"account_id": "account-2"},
    ],
    ids=["gateway", "organization", "account"],
)
def test_a_different_gateway_organization_or_account_never_reads_another_bindings_rows(
    tmp_path, monkeypatch, other_binding,
):
    """The owner record's Gateway, organization and account are each part of the key:
    a reader bound differently in any one of them walks its own listing."""
    calls = []

    _browse_service(tmp_path, monkeypatch, calls).search_skills()
    _browse_service(tmp_path, monkeypatch, calls).search_skills()
    assert len(calls) == 1

    _browse_service(tmp_path, monkeypatch, calls, **other_binding).search_skills()
    assert len(calls) == 2
    _browse_service(tmp_path, monkeypatch, calls, **other_binding).search_skills()
    _browse_service(tmp_path, monkeypatch, calls).search_skills()
    assert len(calls) == 2  # both bindings now served from their own entry


def test_catalog_listing_cache_ttl_is_sixty_seconds(tmp_path, monkeypatch):
    clock = {"now": 0.0}
    monkeypatch.setattr(listing_cache.SHARED, "_clock", lambda: clock["now"])
    calls = []
    assert runtime.LISTING_CACHE_TTL_SECONDS == 60

    _browse_service(tmp_path, monkeypatch, calls).search_skills()
    clock["now"] = 59.0
    _browse_service(tmp_path, monkeypatch, calls).search_skills()
    assert len(calls) == 1
    clock["now"] = 61.0
    _browse_service(tmp_path, monkeypatch, calls).search_skills()
    assert len(calls) == 2


def test_probe_and_exact_detail_read_the_gateway_without_status_scans(tmp_path, monkeypatch):
    """Availability and preview read the Gateway, never the local skills tree row by row."""
    profile = ("fixture", tmp_path / "profile")
    root = tmp_path / "runtime-state"
    service = InvocationService(root, profile, state=JsonState(root))
    owner = {
        "profile_name": profile[0], "profile_home": str(profile[1]),
        "account_id": "account-1", "organization_id": "org-1",
        "base_url": "https://gateway.example", "installation_id": "install-1",
    }
    item = Model(value={"id": "skill-1", "slug": "incident-handoff", "latest_version": 2})
    calls = []
    service.account = SimpleNamespace(
        portal_base_url="https://portal.example", organization_id="org-1",
    )
    service.client = SimpleNamespace(
        list_skills=lambda **kwargs: calls.append(("list", kwargs)) or Model(
            value={"skills": [item.value], "next_cursor": None}, skills=[item], next_cursor=None,
        ),
        skill=lambda skill_id: calls.append(("skill", skill_id)) or Model(
            value={"skill": {"id": skill_id, "slug": "incident-handoff"},
                   "versions": [{"version": 2}]},
            versions=[{"version": 2}],
        ),
        version=lambda skill_id, version: calls.append(("version", skill_id, version)) or Model(
            value={"skill": {"id": skill_id}, "version": {"version": version}},
        ),
    )
    monkeypatch.setattr(service, "require_setup", lambda: None)
    monkeypatch.setattr(service, "_installation_owner", lambda: owner)
    monkeypatch.setattr(service, "check_owner", lambda: owner)
    monkeypatch.setattr("hermes_wisdom_plugin.runtime.current_profile", lambda: profile)
    scans = []
    monkeypatch.setattr(
        "hermes_wisdom_plugin.catalog_status.CatalogInstallationStatus._unmanaged_status",
        lambda _self, slug, latest: scans.append(slug)
        or {"state": "not_installed", "latest_version": latest},
    )

    assert service.probe_discovery() is None
    assert calls == [("list", {"limit": 1})]
    assert not scans  # availability never resolves local copies row by row

    calls.clear()
    detail = service.skill_detail("skill-1")

    assert detail["skill"]["id"] == "skill-1"
    assert detail["latest_version_detail"]["version"]["version"] == 2
    assert detail["installation_status"]["state"] == "not_installed"
    assert [call[0] for call in calls] == ["skill", "version"], calls  # no slug search listing
    assert scans == ["incident-handoff"]


def test_check_installed_update_asks_the_checker_by_exact_id_without_a_reference_read(monkeypatch):
    """The catalog's update check never resolves a reference: its ids are exact Gateway ids.

    ``check_update`` serves readable slash references and pays one detail read
    plus one slug listing per call; a page's update check for N installed team
    skills paid that N times before the checker was even asked.
    """
    service = InvocationService.__new__(InvocationService)
    calls = []
    reviewer = SimpleNamespace(
        check=lambda skill_id, **values: calls.append(("check", skill_id, values)) or {
            "state": "update_available", "installed_version": 1, "latest_version": 2,
        },
    )
    service._update_services = lambda: (reviewer, None)
    service.check_owner = lambda: calls.append(("owner",))
    monkeypatch.setattr(service, "resolve_skill",
                        lambda _reference: pytest.fail("a reference read for an exact id"),
                        raising=False)
    monkeypatch.setattr(service, "skill_detail",
                        lambda _skill_id: pytest.fail("a detail read before the checker"),
                        raising=False)

    assert service.check_installed_update("skill-1") == {
        "state": "update_available", "installed_version": 1, "latest_version": 2,
    }
    assert calls == [("check", "skill-1", {}), ("owner",)]


def test_public_update_routes_resolve_unique_skill_name_before_review():
    service = InvocationService.__new__(InvocationService)
    calls = []
    reviewer = SimpleNamespace(
        check=lambda skill_id, **values: (
            calls.append(("check", skill_id, values)) or {"ok": True}
        ),
        plan=lambda skill_id, **values: (
            calls.append(("plan", skill_id, values)) or {"receipt": "r"}
        ),
    )
    service._update_services = lambda: (reviewer, None)
    service.resolve_skill = lambda reference: {
        "skill": {"id": "skill-1", "slug": "hermes-agent-dev", "reference": reference}
    }
    service.check_owner = lambda: None

    assert service.check_update("hermes-agent-dev") == {
        "ok": True, "slug": "hermes-agent-dev",
    }
    assert service.update_plan("hermes-agent-dev", preserve_modified=True) == {"receipt": "r"}
    assert calls == [
        ("check", "skill-1", {"slug": "hermes-agent-dev"}),
        ("plan", "skill-1", {
            "slug": "hermes-agent-dev", "preserve_modified": True,
            "accept_sensitive": False, "accept_partial": False, "accept_warnings": False,
        }),
    ]


@pytest.mark.parametrize(
    "mode,expected", [("open", "published"), ("moderated", "pending_moderation")],
)
def test_runtime_publication(tmp_path, monkeypatch, mode, expected):
    # pylint: disable=too-many-locals
    # Keep the complete workflow visible; only external boundaries are substituted.
    prepared, source, owner = reviewer(tmp_path)
    profile = ("fixture", source.parent.parent)
    account = Account()
    account.profile_home = str(profile[1])
    account.account_id = owner["account_id"]
    account.organization_id = owner["organization_id"]
    gateway = Gateway(owner, mode=mode)
    root = tmp_path / "runtime-state"
    service = InvocationService(root, profile, state=JsonState(root))
    service.account = account
    service.client = gateway
    monkeypatch.setattr("hermes_wisdom_plugin.runtime.current_profile", lambda: profile)
    monkeypatch.setattr(
        "hermes_wisdom_plugin.install_host.InstallationHost", lambda _home: prepared.host,
    )
    original = (source / "SKILL.md").read_bytes()

    assert service.status()["configured"] is False
    assert service.setup(accept_disclosure=True)["configured"] is True
    assert service._publication_service().enrollment is not None  # pylint: disable=protected-access
    local = service.suggest("reviewed-skill")
    review = service.publication_review(local["draft_id"])
    assert review["files"] == local["files"]
    assert gateway.state.calls == Counter()
    result = service.publication_submit(review["receipt"])
    assert result["publication_state"] == expected
    assert gateway.state.calls == Counter(upload=1, submit=1, approve=1, head=1, publish=1)
    assert (source / "SKILL.md").read_bytes() == original

    reopened = InvocationService(root, profile, state=JsonState(root))
    reopened.account = account
    reopened.client = gateway
    assert reopened.status()["configured"] is True
    monkeypatch.setattr(
        "hermes_wisdom_plugin.runtime.current_profile", lambda: ("other", profile[1]),
    )
    with pytest.raises(WisdomAuthError, match="profile changed"):
        reopened.publication_submit(review["receipt"])
    assert gateway.state.calls["publish"] == 1
