"""The Desktop team library heading uses a verified team name without a Portal wait."""

from __future__ import annotations

import sys
from contextvars import Context, ContextVar
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from hermes_wisdom_plugin import account as account_module, runtime
from hermes_wisdom_plugin.account import HermesAccountAdapter, _HostAccountSnapshot
from hermes_wisdom_plugin.desktop_api import DesktopWorkflowApi
from hermes_wisdom_plugin.runtime import InvocationService

NOW = 2_000.0


@pytest.fixture(autouse=True)
def _isolated_team_names(monkeypatch):
    """Do not carry fresh entries or queued test work between tests."""
    monkeypatch.setattr(account_module, "_TEAM_NAMES", account_module._TeamNameCache())  # pylint: disable=protected-access


def _snapshot(**overrides: object) -> _HostAccountSnapshot:
    values = {
        "session_key": "login-1",
        "profile_name": "work",
        "profile_home": "/profiles/work",
        "account_id": "user-1",
        "organization_id": "org-1",
        "scopes": ("wisdom:read", "wisdom:install"),
        "expires_at": NOW + 3_600,
        "access_token": "secret-token",
        "base_url": "https://gateway.example",
        "portal_base_url": "https://portal.example",
        "not_before": 0.0,
    }
    values.update(overrides)
    return _HostAccountSnapshot(**values)


class _Reader:  # pylint: disable=too-few-public-methods
    def __init__(self) -> None:
        self.value = _snapshot()

    def __call__(self) -> _HostAccountSnapshot:
        return self.value


def _adapter(monkeypatch, organisation, clock):
    reader = _Reader()
    fetches = []

    def fetch(token, base):
        fetches.append((token, base))
        return {"organisation": organisation}

    monkeypatch.setitem(sys.modules, "hermes_cli.nous_account",
                        SimpleNamespace(_fetch_nous_account_info=fetch))
    adapter = HermesAccountAdapter.current(_read_snapshot=reader, _clock=lambda: clock[0])
    return adapter, reader, fetches


def test_team_name_cache_never_fetches_and_refresh_runs_off_the_caller(monkeypatch):
    """A miss schedules one background read; the caller never waits on Portal."""
    clock = [NOW]
    adapter, _reader, fetches = _adapter(
        monkeypatch, {"id": "org-1", "name": " Incident Response "}, clock)
    queued = []
    assert adapter.cached_team_name() is None
    assert not fetches
    assert adapter.refresh_team_name(queued.append) is True
    assert adapter.refresh_team_name(queued.append) is False, "one read per login at a time"
    assert not fetches and len(queued) == 1, "the read was handed off, not run inline"
    queued.pop()()
    assert fetches == [("secret-token", "https://portal.example")]
    assert adapter.cached_team_name() == "Incident Response"
    assert adapter.refresh_team_name(queued.append) is False, "a fresh name is not reread"
    clock[0] += 15 * 60
    assert adapter.cached_team_name() is None, "an expired name is not served"
    assert adapter.refresh_team_name(queued.append) is True


@pytest.mark.parametrize("change", [
    {"account_id": "user-2"},
    {"organization_id": "org-2"},
    {"profile_home": "/profiles/other"},
    {"session_key": "login-2"},
    {"scopes": ("wisdom:install",)},
    {"scopes": ()},
    {"expires_at": NOW - 1},
])
def test_cached_team_name_fails_closed_on_stale_login_or_missing_scope(monkeypatch, change):
    """Another login, a lost read scope or an expired token never shows the old name."""
    clock = [NOW]
    adapter, reader, _fetches = _adapter(monkeypatch, {"id": "org-1", "name": "Acme"}, clock)
    assert adapter.team_name() == "Acme"
    assert adapter.cached_team_name() == "Acme"
    reader.value = replace(reader.value, **change)
    assert adapter.cached_team_name() is None
    assert adapter.refresh_team_name(lambda _: pytest.fail("no read for a stale login")) is False
    reader.value = _snapshot()
    assert adapter.cached_team_name() == "Acme"


@pytest.mark.parametrize("organisation", [
    {"id": "org-2", "name": "Other team"},
    {"id": "org-1"},
    {"id": "org-1", "name": "org-1"},
    {"id": "org-1", "name": "Acme\x7fLabs"},
    None,
])
def test_unverified_names_are_not_cached_and_retry_sooner(monkeypatch, organisation):
    """Wrong-team, missing, ID-like or control-character names are never shown."""
    clock = [NOW]
    adapter, _reader, fetches = _adapter(monkeypatch, organisation, clock)
    assert adapter.team_name() is None
    assert adapter.cached_team_name() is None
    assert adapter.refresh_team_name(lambda _work: pytest.fail("retry too soon")) is False
    clock[0] += 61
    assert adapter.refresh_team_name(lambda _work: None) is True
    assert len(fetches) == 1


def test_scope_lost_during_the_read_is_not_cached(monkeypatch):
    """A name read while read access is revoked is dropped, not remembered."""
    clock = [NOW]
    adapter, reader, _fetches = _adapter(monkeypatch, {"id": "org-1", "name": "Acme"}, clock)
    module = sys.modules["hermes_cli.nous_account"]
    original = module._fetch_nous_account_info  # pylint: disable=protected-access

    def revoking(token, base):
        result = original(token, base)
        reader.value = replace(reader.value, scopes=())
        return result

    monkeypatch.setattr(module, "_fetch_nous_account_info", revoking)
    assert adapter.team_name() is None
    reader.value = _snapshot()
    assert adapter.cached_team_name() is None


def test_failed_background_start_releases_the_reservation(monkeypatch):
    """A thread that cannot start does not block every later refresh."""
    clock = [NOW]
    adapter, _reader, _fetches = _adapter(monkeypatch, {"id": "org-1", "name": "Acme"}, clock)

    def broken(_work):
        raise RuntimeError("no threads")

    assert adapter.refresh_team_name(broken) is False
    queued = []
    assert adapter.refresh_team_name(queued.append) is True


def test_service_serves_cache_and_refreshes_only_on_a_miss():
    """The service hot path reads the cache and hands a miss to the background reader."""
    calls = []
    account = SimpleNamespace(cached_team_name=lambda: calls.append("read") or None,
                              refresh_team_name=lambda: calls.append("refresh") or True)
    service = SimpleNamespace(account=account)
    assert InvocationService.cached_team_name(service) is None
    assert calls == ["read", "refresh"]
    account.cached_team_name = lambda: "Acme"
    assert InvocationService.cached_team_name(service) == "Acme"
    assert calls == ["read", "refresh"]
    assert InvocationService.cached_team_name(SimpleNamespace(account=None)) is None


class _ViewService:  # pylint: disable=too-few-public-methods
    def __init__(self, home: Path, state: str = "ready", name: object = "Acme Labs") -> None:
        self.profile = (home.name, home)
        self.state = state
        self.name = name
        self.reads = 0

    def access(self):
        """Report the selected access state."""
        return {"state": self.state, "can_install": True, "can_publish": False}

    def binding(self):
        """Bind the view to the fixture profile and team."""
        return {"profile_name": self.profile[0], "profile_home": str(self.profile[1]),
                "account_id": "user-1", "organization_id": "org-1",
                "base_url": "https://gateway.invalid"}

    def cached_team_name(self):
        """Record any attempt to read display metadata."""
        self.reads += 1
        if isinstance(self.name, Exception):
            raise self.name
        return self.name


def test_open_view_sends_a_verified_cached_team_name(tmp_path):
    """A ready view carries the cached name for the Desktop heading."""
    service = _ViewService(tmp_path / "work", name="  Acme Labs ")
    view = DesktopWorkflowApi().open_view(service)
    assert view["team_name"] == "Acme Labs"
    assert view["access"] == "ready"


@pytest.mark.parametrize("state", ["signed_out", "team_disabled", "unavailable"])
def test_open_view_never_names_a_team_without_ready_access(tmp_path, state):
    """Signed out, disabled and unavailable views show the generic heading."""
    service = _ViewService(tmp_path / "work", state=state)
    view = DesktopWorkflowApi().open_view(service)
    assert view["access"] == state
    assert "team_name" not in view
    assert service.reads == 0, "no name lookup for a view without library access"


@pytest.mark.parametrize("name", [
    None, "", "   ", "org-1", "A" * 201, "Acme\x07Labs", {"name": "Acme"},
    RuntimeError("portal down"),
])
def test_open_view_omits_missing_or_unsafe_team_names(tmp_path, name):
    """A missing, ID-like, oversized or failing name leaves the field out."""
    view = DesktopWorkflowApi().open_view(_ViewService(tmp_path / "work", name=name))
    assert "team_name" not in view
    assert view["view_id"].startswith("wiv_")


def test_open_view_works_for_services_without_a_name_cache(tmp_path):
    """Older or device-only services keep the generic heading."""
    service = _ViewService(tmp_path / "work")
    service.cached_team_name = None
    assert "team_name" not in DesktopWorkflowApi().open_view(service)


@pytest.fixture(name="requests")
def _requests(tmp_path, monkeypatch):
    """Each Desktop request closes its own service, even before a refresh runs."""
    api = DesktopWorkflowApi()
    reader = _Reader()
    reader.value = _snapshot(profile_home=str(tmp_path))
    clock = [NOW]
    queued, fetches, adapters = [], [], []
    current = HermesAccountAdapter.current
    monkeypatch.setattr(HermesAccountAdapter, "current", staticmethod(
        lambda: current(_read_snapshot=reader, _clock=lambda: clock[0])))
    monkeypatch.setattr(runtime, "current_profile", lambda: (
        reader.value.profile_name, Path(reader.value.profile_home)))
    monkeypatch.setattr(account_module, "_start_daemon", queued.append)
    organisation = {"id": "org-1", "name": "Acme"}

    def fetch(token, base):
        fetches.append((token, base))
        return {"organisation": organisation}

    monkeypatch.setitem(sys.modules, "hermes_cli.nous_account",
                        SimpleNamespace(_fetch_nous_account_info=fetch))

    def open_view():
        service = InvocationService(tmp_path, runtime.current_profile(), state=object())
        try:
            view = api.open_view(service)
            assert view["access"] == "ready"
            adapters.append(service.account)
            return view.get("team_name")
        finally:
            service.close()

    return SimpleNamespace(open=open_view, reader=reader, clock=clock, queued=queued,
                           fetches=fetches, adapters=adapters, organisation=organisation)


def test_next_request_uses_completed_team_name_refresh(requests):
    """A different adapter sees the result, but not after the freshness deadline."""
    assert requests.open() is None
    assert not requests.fetches
    Context().run(requests.queued.pop())
    assert requests.fetches == [("secret-token", "https://portal.example")]
    assert requests.open() == "Acme"
    assert requests.adapters[0] is not requests.adapters[1]
    assert not requests.queued
    requests.clock[0] += 15 * 60
    assert requests.open() is None
    assert len(requests.queued) == 1


def test_requests_share_inflight_read_and_negative_expiry(requests):
    """Concurrent views and missing names do not trigger duplicate reads."""
    requests.organisation.clear()
    assert requests.open() is None
    assert requests.open() is None
    assert len(requests.queued) == 1
    requests.queued.pop()()
    assert requests.open() is None
    assert not requests.queued
    requests.clock[0] += 60
    assert requests.open() is None
    assert len(requests.queued) == 1


@pytest.mark.parametrize("field", ["profile_name", "profile_home", "account_id",
                                  "organization_id", "session_key", "base_url", "portal_base_url"])
def test_requests_isolate_team_name_by_complete_binding(requests, field):
    """Only a new request with exactly the original binding may reuse the name."""
    assert requests.open() is None
    requests.queued.pop()()
    original = requests.reader.value
    requests.reader.value = replace(original, **{field: getattr(original, field) + "-other"})
    assert requests.open() is None
    assert len(requests.queued) == 1
    requests.reader.value = replace(original, access_token="rotated")
    assert requests.open() == "Acme"


def test_refresh_rechecks_credentials_in_request_profile(monkeypatch):
    """The worker must read the selected profile, not the thread's default home."""
    scope = ContextVar("selected_profile", default=_snapshot(profile_name="default"))
    queued = []
    monkeypatch.setitem(sys.modules, "hermes_cli.nous_account", SimpleNamespace(
        _fetch_nous_account_info=lambda *_: {"organisation": {"id": "org-1", "name": "Acme"}}))
    token = scope.set(_snapshot())
    try:
        adapter = HermesAccountAdapter.current(_read_snapshot=scope.get, _clock=lambda: NOW)
        assert adapter.refresh_team_name(queued.append)
        Context().run(queued.pop())
        assert adapter.cached_team_name() == "Acme"
    finally:
        scope.reset(token)


def test_requests_bound_entries_and_outstanding_refreshes(requests):
    """An excess of distinct logins neither grows the store nor starts unlimited work."""
    original = requests.reader.value
    for index in range(33):
        requests.reader.value = replace(original, session_key=f"session-{index}")
        assert requests.open() is None
        requests.queued.pop()()
    requests.reader.value = replace(original, session_key="session-0")
    assert requests.open() is None
    for index in range(32):
        requests.reader.value = replace(original, session_key=f"pending-{index}")
        assert requests.open() is None
    assert len(requests.queued) == 32
