"""Local catalog inventory must not require enrollment to admit ordinary skills."""
# pylint: disable=missing-function-docstring,protected-access,import-outside-toplevel
# pylint: disable=redefined-outer-name
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from installed_test_support import JsonState
from test_skill_catalog import catalog, request  # pylint: disable=unused-import
from test_uninstall_review import _installed

from hermes_wisdom_plugin.direct_services import DirectState
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin.runtime import InvocationService
from hermes_wisdom_plugin.skill_catalog import WisdomCatalog


def _catalog(tmp_path, monkeypatch):
    state = JsonState(tmp_path)
    monkeypatch.setattr("hermes_wisdom_plugin.runtime.current_profile",
                        lambda: ("default", tmp_path))
    service = InvocationService(tmp_path, ("default", tmp_path), state=state)

    def no_credentials(*_args, **_kwargs):
        raise AssertionError("never-enrolled inventory must not read credentials")

    monkeypatch.setattr(service, "check_owner", no_credentials)

    @contextmanager
    def services():
        yield service

    provider = WisdomCatalog(services, "collective-wisdom",
                             SimpleNamespace(skills_root=tmp_path / "skills"))
    return provider, service, state


def test_never_enrolled_inventory_is_empty_complete_without_writes(tmp_path, monkeypatch):
    provider, _service, state = _catalog(tmp_path, monkeypatch)
    assert provider.installed(request(limit=100, cursor=None)) == {
        "ok": True, "data": {"items": [], "next_cursor": None},
    }
    assert not state.path.exists()


@pytest.mark.parametrize("record_state", ["active", "inactive"])
def test_missing_owner_with_any_installation_record_refuses(tmp_path, monkeypatch, record_state):
    provider, service, state = _catalog(tmp_path, monkeypatch)
    _executor, store, _client, _owner, _target = _installed(tmp_path / "prior")
    row, = store.installations()
    service.installed.record_install({**row, "state": record_state})
    before = state.path.read_bytes()
    assert provider.installed(request())["ok"] is False
    assert state.path.read_bytes() == before


def test_enrolled_credentials_failure_is_not_empty_inventory(tmp_path, monkeypatch):
    provider, service, state = _catalog(tmp_path, monkeypatch)
    DirectState(state, tmp_path).set_identity({"state": "active"})

    def lost_credentials():
        raise WisdomAuthError("credentials lost")

    monkeypatch.setattr(service, "native_owner", lost_credentials)
    before = state.path.read_bytes()
    result = provider.installed(request())
    assert result["error"]["code"] == "sign_in_required"
    assert state.path.read_bytes() == before


@pytest.mark.parametrize("change", ["identity", "record"])
def test_enrollment_or_records_appearing_mid_read_refuses(tmp_path, monkeypatch, change):
    provider, service, state = _catalog(tmp_path, monkeypatch)
    original = provider._page

    def changed(*args, **kwargs):
        page = original(*args, **kwargs)
        if change == "identity":
            DirectState(state, tmp_path).set_identity({"state": "active"})
        else:
            _executor, store, _client, _owner, _target = _installed(tmp_path / "prior")
            row, = store.installations()
            service.installed.record_install(row)
        return page

    monkeypatch.setattr(provider, "_page", changed)
    assert provider.installed(request())["ok"] is False


def test_enrolled_owner_changing_mid_inventory_refuses(catalog, monkeypatch):
    provider, service, _rows, _target, _closed = catalog
    owner = service.native_owner()
    original = provider._page

    def changed(*args, **kwargs):
        page = original(*args, **kwargs)
        service.native_owner = lambda: {**owner, "installation_id": "new-installation"}
        return page

    monkeypatch.setattr(provider, "_page", changed)
    assert provider.installed(request())["error"]["code"] == "sign_in_required"


def test_enrolled_inventory_lists_records_through_real_service(tmp_path, monkeypatch):
    provider, service, state = _catalog(tmp_path, monkeypatch)
    executor, store, _client, owner, _target = _installed(tmp_path)
    provider.host = executor.host
    row, = store.installations()
    service.installed.record_install(row)
    DirectState(state, tmp_path).set_identity({"state": "active"})
    monkeypatch.setattr(service, "native_owner", lambda: dict(owner))
    before = state.path.read_bytes()
    result = provider.installed(request())
    assert result["ok"] is True
    item, = result["data"]["items"]
    assert item["identifier"] == provider.source + ":" + row["skill_id"]
    assert item["managed_state"] == "installed"
    assert state.path.read_bytes() == before


def test_real_service_owner_changing_mid_inventory_refuses(tmp_path, monkeypatch):
    provider, service, state = _catalog(tmp_path, monkeypatch)
    DirectState(state, tmp_path).set_identity({"state": "active"})
    _executor, _store, _client, owner, _target = _installed(tmp_path)
    owners = iter([owner, {**owner, "installation_id": "second"}])
    monkeypatch.setattr(service, "native_owner", lambda: next(owners))
    assert provider.installed(request())["error"]["code"] == "sign_in_required"


@pytest.mark.parametrize("boundary", ["profile", "closed", "corrupt-state"])
def test_unknown_local_authority_never_becomes_empty_inventory(tmp_path, monkeypatch, boundary):
    provider, service, state = _catalog(tmp_path, monkeypatch)
    if boundary == "profile":
        monkeypatch.setattr("hermes_wisdom_plugin.runtime.current_profile",
                            lambda: ("other", tmp_path / "other"))
    elif boundary == "closed":
        service.close()
    else:
        state.set("installed-core", {"version": 1})
    before = state.path.read_bytes() if state.path.exists() else None
    assert provider.installed(request())["ok"] is False
    assert (state.path.read_bytes() if state.path.exists() else None) == before


def test_never_enrolled_inventory_rejects_an_unknown_cursor(tmp_path, monkeypatch):
    provider, _service, state = _catalog(tmp_path, monkeypatch)
    assert provider.installed(request(cursor="unknown_cursor_fixture"))["ok"] is False
    assert not state.path.exists()
