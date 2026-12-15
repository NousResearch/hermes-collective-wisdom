"""Exercise the invocation boundary with real host projection and disposable state."""
# pylint: disable=missing-function-docstring,protected-access,redefined-outer-name
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from installed_test_support import JsonState
from test_account import _host_modules, _provider_state, _pool_status
from test_runtime_composition import Model
from test_skill_catalog import request
from test_uninstall_review import _installed

from hermes_wisdom_plugin import account, auto_suggest_host, catalog_status, runtime
from hermes_wisdom_plugin.catalog_provider import CatalogProvider
from hermes_wisdom_plugin.contract import org_directory_name
from hermes_wisdom_plugin.direct_services import DirectState
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin.skill_catalog import WisdomCatalog


@pytest.fixture
def portal(tmp_path, monkeypatch):
    profile = ("work", Path(tmp_path / "home"))
    calls = []
    host = SimpleNamespace(provider=_provider_state(), pool=_pool_status(), calls=calls)
    modules = _host_modules(None, None, calls)
    host.claims = {"sub": "provider-user", "org_id": "provider-org", "exp": time.time()+3600,
                   "wisdom_scopes": ["wisdom:read"], "sid": "private-session"}
    host.auth = modules["hermes_cli.auth"]
    host.auth.get_provider_auth_state = lambda _key: host.provider
    host.auth.resolve_nous_runtime_credentials = lambda: calls.append("refresh")
    modules["hermes_cli.auth_nous"].get_nous_auth_status_local = lambda: host.pool
    modules["hermes_constants"].get_hermes_home = lambda: profile[1]
    modules["hermes_cli.anon_auth"].is_guest_state = lambda state: state.get("guest", False)
    setattr(modules["hermes_cli.auth_constants"], "_decode_jwt_claims", lambda _: host.claims)
    monkeypatch.setattr(account, "import_module", modules.__getitem__)
    monkeypatch.setattr(runtime, "current_profile", lambda: profile)
    host.service = lambda: runtime.InvocationService(tmp_path, profile, state=JsonState(tmp_path))
    return host


@pytest.mark.parametrize("pool", [False, True])
@pytest.mark.parametrize("scopes,expected", [
    ("omit", "team_disabled"), ([], "team_disabled"), (["wisdom:publish"], "team_disabled"),
    (["wisdom:read"], "ready"), (None, "unavailable"), ("wisdom:read", "unavailable"),
    (["wisdom:read", 3], "unavailable"), ([" "], "unavailable"),
])
def test_access_projection(portal, pool, scopes, expected):
    if pool:
        portal.provider = None
    if scopes == "omit":
        del portal.claims["wisdom_scopes"]
    else:
        portal.claims["wisdom_scopes"] = scopes
    service = portal.service()
    result = service.access()
    assert result["state"] == expected
    assert not result["can_publish"] and not result["can_install"]
    assert "private-session" not in repr(result) and "token" not in repr(result)
    if expected != "ready":
        with pytest.raises(WisdomAuthError):
            service.search_skills()
    assert not service._state.path.exists() and not portal.calls


@pytest.mark.parametrize("pool,expected", [
    ({"logged_in": False, "credential_source": None}, "signed_out"),
    ({"logged_in": False, "source": "pool:key", "access_token": None}, "signed_out"),
    ({**_pool_status(), "logged_in": False}, "unavailable"),
    ({**_pool_status(), "source": "auth_store_local"}, "unavailable"),
    ({**_pool_status(), "logged_in": True, "access_token": None}, "unavailable"),
    (None, "unavailable"),
])
def test_absent_provider(portal, pool, expected):
    portal.provider = None
    portal.pool = pool
    assert portal.service().access()["state"] == expected


@pytest.mark.parametrize("provider,claims,expected", [
    ({"guest": True}, {}, "signed_out"), ({}, {"account_tier": "anonymous"}, "signed_out"),
    ({}, {"nous_client": "nas-anonymous"}, "signed_out"),
    ({"user_id": "other"}, {}, "unavailable"), ({"user_id": 4}, {}, "unavailable"),
    ({}, {"exp": 1}, "unavailable"), ({}, {"nbf": 1e20}, "unavailable"),
    ({"last_auth_error": {"relogin_required": True}}, {}, "unavailable"),
    ({}, {"token_use": "id"}, "unavailable"),
])
def test_guest_or_unusable_provider_never_borrows_pool(portal, provider, claims, expected):
    portal.provider.update(provider)
    portal.claims.update(claims)
    service = portal.service()
    assert service.access()["state"] == expected
    with pytest.raises(WisdomAuthError):
        service.binding()


@pytest.mark.parametrize("change,expected", [("owner", "unavailable"), ("fail", "unavailable"),
                                              ("renew", "ready"), ("disabled", "team_disabled")])
def test_host_refresh_revalidates_original_owner(portal, change, expected):
    portal.claims["exp"] = 1
    portal.provider["refresh_token"] = "fixture"

    def refresh():
        portal.calls.append("refresh")
        if change == "fail":
            raise OSError("private failure")
        portal.claims.update(exp=time.time()+3600, wisdom_scopes=["wisdom:read", "wisdom:install"])
        if change == "owner":
            portal.provider["org_id"] = portal.claims["org_id"] = "other"
        if change == "disabled":
            del portal.claims["wisdom_scopes"]

    portal.auth.resolve_nous_runtime_credentials = refresh
    result = portal.service().access()
    assert result["state"] == expected and result["can_install"] == (expected == "ready")
    assert portal.calls == ["refresh"]


def test_sign_in_session_change_invalidates_binding(portal):
    service = portal.service()
    before = service.binding()
    assert "private-session" not in repr(before)
    portal.claims["sid"] = "new-session"
    with pytest.raises(WisdomAuthError):
        service.binding()
    assert portal.service().binding() != before


@pytest.fixture
def library(portal, monkeypatch):
    service = portal.service()
    row = {"id": "skill-1", "slug": "skill-one", "state": "active", "latest_version": 1,
           "recommendation": {"version": 1, "set_at": "today"}}
    def listing(**_kwargs):
        portal.calls.append("list")
        return Model(value={"skills": [row]}, skills=[Model(value=row)], next_cursor=None)

    service.client = SimpleNamespace(
        list_skills=listing, skill=lambda _: Model(value={"skill": row, "versions": []},
                                                   versions=[]), version=lambda *_: None)
    monkeypatch.setattr(catalog_status, "import_module", lambda _: SimpleNamespace(
        _find_skill_dir=lambda _slug: None))
    host = SimpleNamespace(_service=lambda: service, _close_service=lambda _: None)
    store = SimpleNamespace(suppressed=lambda _: False, seen=lambda *_: False)
    return SimpleNamespace(service=service, pool=auto_suggest_host._install_pool(host, store),
                           catalog=WisdomCatalog(lambda: nullcontext(service),
                                                 "collective-wisdom", None))


def test_fresh_discovery_and_suggestions_share_walk_without_device(portal, library):
    service = library.service
    assert service.search_skills()[0]["installation_status"]["state"] == "not_installed"
    assert library.pool()[0]["owner"] == service.binding()
    assert library.catalog.search(request(query=""))["data"]["items"][0]["id"] == "skill-1"
    assert portal.calls == ["list"]
    assert library.catalog.availability(request())["data"]["state"] == "ready"
    assert service.skill_detail("skill-1")["installation_status"]["state"] == "not_installed"
    assert service.list_skills()["skills"][0]["id"] == "skill-1"
    assert service.list_installations() == []
    assert service.prepared_drafts() == []
    assert not service._state.path.exists()
    portal.claims.pop("wisdom_scopes")
    assert not library.pool()
    with pytest.raises(WisdomAuthError, match="Your team does not have"):
        service.search_skills()
    assert portal.calls == ["list"] * 3 and not service._state.path.exists()


def test_fresh_cache_is_bound_to_login(portal, library):
    assert library.pool()
    portal.claims["sid"] = "new"
    second = portal.service()
    second.client = library.service.client
    assert second.search_skills() and portal.calls == ["list", "list"]


def test_late_revocation_during_cache_projection(portal, library, monkeypatch):
    assert library.pool()
    original = catalog_status.CatalogInstallationStatus.for_skill

    def revoke(*args):
        portal.claims.pop("wisdom_scopes")
        return original(*args)

    monkeypatch.setattr(catalog_status.CatalogInstallationStatus, "for_skill", revoke)
    with pytest.raises(WisdomAuthError):
        library.service.search_skills()
    assert portal.calls == ["list"]


@pytest.mark.parametrize("foreign", [True, False])
def test_prior_records_never_project_as_ours_or_installable(tmp_path, library, foreign):
    service = library.service
    _, store, _, owner, _ = _installed(tmp_path / "prior")
    service.installed.record_install(store.installations()[0])
    if foreign:
        direct = DirectState(service._state, tmp_path)
        direct.set_identity({"owner": {k: v for k, v in owner.items() if k != "installation_id"},
                             "installation_id": "hwi_" + "a"*32, "state": "active",
                             "disclosure_accepted_at": "private"})
    before = service._state.path.read_bytes()
    assert "private" not in repr(service.status()) and "hwi_" not in repr(service.status())
    assert service.search_skills()[0]["installation_status"]["state"] == "unavailable"
    assert not library.pool()
    assert not library.catalog.installed(request())["ok"]
    assert service._state.path.read_bytes() == before


def test_fresh_inspect_has_metadata_only_and_disabled_is_not_login(portal, library):
    response = library.catalog.inspect(request(id="skill-1", version="1"))
    assert response["ok"], response
    detail = response["data"]
    assert detail["entry"]["id"] == "skill-1"
    assert not detail["preview_complete"] and not detail["files"] and not detail["skill_md"]
    assert not library.service._state.path.exists()
    portal.claims.pop("wisdom_scopes")
    error = library.catalog.search(request(query=""))["error"]
    assert error["code"] != "sign_in_required"
    assert error["message"] == "Your team does not have Collective Wisdom enabled."


def test_fresh_update_check_is_an_empty_inventory_without_registration(library):
    service = library.service
    provider = CatalogProvider(lambda: nullcontext(service), 'collective-wisdom', None)
    assert provider.check(request(ids=[])) == {
        'ok': True, 'data': {'items': [], 'next_cursor': None}}
    assert not provider.check(request(ids=['skill-1']))['ok']
    assert not service._state.path.exists()


def test_continuation_does_not_cross_logins(portal):
    def service():
        item = portal.service()
        item.search_skills = lambda _: [{'id': key, 'slug': key} for key in ('one', 'two')]
        return nullcontext(item)
    provider = WisdomCatalog(service, 'collective-wisdom', None)
    cursor = provider.search(request(query='', limit=1))['data']['next_cursor']
    assert cursor
    portal.claims['sid'] = 'another-login'
    assert not provider.search(request(query='', limit=1, cursor=cursor))['ok']


def test_install_recheck_is_silent_on_scope_loss(portal, library):
    host = SimpleNamespace(_service=lambda: library.service, _close_service=lambda _: None)
    portal.claims.pop('wisdom_scopes')
    assert not auto_suggest_host._install_current(host)('skill-1', 1)
    assert not portal.calls


def test_missing_device_id_never_matches_an_incomplete_record(library):
    service = library.service
    partial = service.discovery_owner()
    directory = org_directory_name(partial['organization_id'])
    target = service.profile[1] / 'skills' / '_wisdom' / directory / 'skill-one'
    target.mkdir(parents=True)
    (target / 'SKILL.md').write_text('# Local')
    snapshot = service.installed._read()
    snapshot['installations']['skill-1'] = {
        'owner': partial, 'target_path': str(target), 'skill_id': 'skill-1', 'slug': 'skill-one',
        'state': 'active', 'baseline': {'SKILL.md': 'hash'}, 'version': 42,
    }
    service._state.set('installed-core', snapshot)
    status = service.skill_detail('skill-1')['installation_status']
    assert status['state'] == 'unavailable' and status['installed_version'] is None
