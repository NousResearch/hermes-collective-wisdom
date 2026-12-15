"""An observed interruption invalidates that card, even after reopening the chat."""
# pylint: disable=missing-function-docstring,protected-access,redefined-outer-name,unused-import
import asyncio
from dataclasses import replace

import pytest
import test_desktop_share_card as desktop
import test_install_suggest_cards as install
from test_auto_suggest_card import SHARE, _card
from test_connect import Guest, SlackHarness, TelegramHarness, _guest
from test_onboarding import device, portal, _http
from test_enrollment_share_recovery import _service
from hermes_wisdom_plugin.desktop_api import DesktopWorkflowApi
from hermes_wisdom_plugin.errors import WisdomAuthError


def _change(device, change):
    if change == 'signed_out':
        device.provider['guest'] = True
    elif change == 'disabled':
        device.claims.pop('wisdom_scopes')
    elif change == 'unavailable':
        device.claims['exp'] = 1
    elif change in ('user_id', 'org_id'):
        device.provider[change] = device.claims['sub' if change == 'user_id' else change] = 'B'
    elif change == 'permission':
        device.claims['wisdom_scopes'] = ['wisdom:read']
    else:
        device.claims['sid'] = 'another-login'


def _open(device, kind, monkeypatch):
    factory = device.service

    def fresh():
        instance = factory()
        instance.share_candidate = lambda _: {'content_hash': 'sha-1'}
        return instance

    monkeypatch.setattr(device, 'service', fresh)
    service = device.service()
    device.claims['wisdom_scopes'].append('wisdom:publish')
    http = _http(device)
    if kind == 'install':
        store = install._pending(service)
        store.transition('inst-0001', 'presented', 'presented', owner=service.binding())
        return http, store, install, 'inst-0001'
    store = desktop._pending(service)
    if kind == 'connect':
        store.transition('sugg-0001', 'presented', 'presented', owner={
            'profile_name': 'work', 'local_home': str(service.profile[1])})
        device.provider['guest'] = True
        assert desktop._choose(http, 'share').json()['state'] == 'connect'
        device.provider.pop('guest')
        assert desktop._card(http).json()['state'] == 'resume_ready'
    return http, store, desktop, 'sugg-0001'


@pytest.mark.parametrize('kind', ['connect', 'share', 'install'])
@pytest.mark.parametrize('change', ['sid', 'org_id', 'user_id', 'disabled', 'signed_out',
                                    'permission', 'old_view', 'wrong_chat', 'unavailable'])
def test_desktop_round_trip(device, monkeypatch, kind, change):
    http, store, api, sid = _open(device, kind, monkeypatch)
    original = store.get(sid)
    view = desktop._view(http)
    provider, claims = device.provider.copy(), device.claims.copy()
    _change(device, change)
    if change == 'wrong_chat':
        assert api._card(http, session='foreign').status_code == 404
    elif change == 'old_view':
        assert http.post(f'/suggestions/{sid}/choice', json={
            'view_id': view, 'session_id': original['session_id'],
            'choice': 'continue' if kind == 'connect' else kind}).status_code == 401
    else:
        result = api._card(http)
        assert result.status_code == 401 or result.json()['state'] == 'settled'
    device.provider.clear()
    device.provider.update(provider)
    device.claims.clear()
    device.claims.update(claims)
    reopened = _http(device)
    card = api._card(reopened)
    if change in ('wrong_chat', 'unavailable'):
        assert card.json()['state'] == ('resume_ready' if kind == 'connect' else 'pending')
        assert store.get(sid) == original
    else:
        assert card.status_code == 401 or card.json()['state'] == 'settled'
        assert api._choose(reopened, 'continue' if kind == 'connect' else kind).status_code >= 400
        assert store.get(sid)['state'] == 'closed'
    assert not device.direct.read()['drafts'] and not device.gateway.calls


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
@pytest.mark.parametrize('change', ['session_key', 'organization_id', 'signed_out',
                                    'team_disabled', 'wrong_actor', 'unavailable', 'stopped'])
def test_native_round_trip(tmp_path, surface, change):
    async def scenario():
        service = Guest(tmp_path)
        service.state = 'ready'
        ui = surface(tmp_path, service)
        service.profile = (ui.caller.profile, tmp_path)
        binding = service.binding
        stamp = {'session_key': 'A'}
        service.binding = lambda: {**binding(), **stamp}
        identity = await _card(ui)
        stranger = {'actor_id': 99} if surface is TelegramHarness else {'user': {'id': 'U2'}}
        if change in ('signed_out', 'team_disabled', 'unavailable'):
            service.state = change
        elif change == 'stopped':
            service._get_config = {'auto_suggest': False}.get
        else:
            stamp['organization_id' if change == 'organization_id' else 'session_key'] = 'B'
        await ui.click(identity, SHARE, **(stranger if change == 'wrong_actor' else {}))
        assert not service.enrolled
        stamp.clear()
        stamp['session_key'] = 'A'
        service._get_config = {}.get
        service.state = 'ready'
        await ui.click(identity, SHARE)
        assert service.enrolled is (change in ('wrong_actor', 'unavailable'))
        assert not service.applied
        ui.runtime.close()
    asyncio.run(scenario())


def test_first_login_can_retry_after_temporary_failure(tmp_path):
    service, http, _ = _guest(tmp_path)
    assert desktop._choose(http, 'share').json()['state'] == 'connect'
    service.state = 'unavailable'
    assert desktop._card(http).json()['state'] == 'unavailable'
    service.state = 'ready'
    assert desktop._card(http).json()['state'] == 'resume_ready'
    assert not service.prepared
    assert desktop._choose(http, 'continue').json()['state'] == 'confirmed'


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
def test_install_login_change_during_detail_retires_card(tmp_path, surface):
    async def scenario():
        service = install._InstallService()
        ui = surface(tmp_path, service)
        stamp = dict(service.native_owner())
        service.native_owner = stamp.copy
        identity = await install._native_card(ui)
        detail = service.skill_detail
        original = stamp.copy()

        def switch(skill_id):
            stamp['organization_id'] = 'another'
            return detail(skill_id)

        service.skill_detail = switch
        await ui.click(identity, install.INSTALL)
        assert ui.record(identity)['operation'] == 'install_suggest'
        stamp.update(original)
        service.skill_detail = detail
        await ui.click(identity, install.INSTALL)
        assert ui.record(identity)['operation'] == 'install_suggest'
        assert service.detail_reads == ['skill-1']
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
@pytest.mark.parametrize('change', ['team', 'permission', 'read', 'expired'])
def test_registration_wait_does_not_restore_invalid_authority(tmp_path, monkeypatch,
                                                              surface, change):
    async def scenario():
        service, gateway, state = _service(tmp_path, monkeypatch, 'default')
        service.close = lambda: None
        ui = surface(tmp_path, service)
        identity = await install._native_card(ui)
        reader = service.account._read_snapshot
        original = reader.value
        capability = gateway.capability

        def interrupt():
            delta = {'team': {'organization_id': 'other'},
                     'permission': {'scopes': ('wisdom:read',)},
                     'read': {'scopes': ()}, 'expired': {'expires_at': 1}}
            reader.value = replace(original, **delta[change])
            return capability()

        gateway.capability = interrupt
        await ui.click(identity, install.INSTALL)
        assert reader.value != original and ui.record(identity)['operation'] == 'install_suggest'
        attempt = state.identity()['installation_id']
        reader.value = original
        gateway.capability = capability
        await ui.click(identity, install.INSTALL)
        assert ui.record(identity)['operation'] == (
            'install' if change == 'expired' else 'install_suggest')
        assert state.identity()['installation_id'] == attempt
        assert not service.installed.installations()
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('change', ['team', 'read', 'expired'])
def test_desktop_registration_wait_retires_confirmed_offer(tmp_path, monkeypatch, change):
    service, gateway, state = _service(tmp_path, monkeypatch)
    store = install._pending(service, state='confirmed')
    store.transition('inst-0001', 'confirmed', 'confirmed', owner=service.binding())
    api = DesktopWorkflowApi()
    view = api.open_view(service)['view_id']
    card = api.suggestion(service, view, 'inst-0001', install.SESSION)
    reader = service.account._read_snapshot
    original = reader.value
    capability = gateway.capability

    def interrupt():
        delta = {'team': {'organization_id': 'other'}, 'read': {'scopes': ()},
                 'expired': {'expires_at': 1}}
        reader.value = replace(original, **delta[change])
        return capability()

    gateway.capability = interrupt
    with pytest.raises(WisdomAuthError):
        api.install_review(service, view, card['reference'])
    assert reader.value != original and state.identity()['state'] == 'registering'
    reader.value = original
    view = api.open_view(service)['view_id']
    result = api.suggestion(service, view, 'inst-0001', install.SESSION)
    assert result['state'] == ('confirmed' if change == 'expired' else 'settled')
