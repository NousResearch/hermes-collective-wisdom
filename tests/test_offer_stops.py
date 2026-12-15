"""A platform message is not proof its automatic suggestion is still open."""
# pylint: disable=missing-function-docstring,protected-access
import asyncio

import pytest
from restoration_support import SlackHarness, TelegramHarness
from test_auto_suggest_card import SHARE, _card, _store
from test_connect import Guest
from test_enrollment_share_recovery import _service
from test_install_suggest_cards import INSTALL, _native_card, _install_store
import test_install_suggest_cards as desktop

from hermes_wisdom_plugin.auto_suggest import SuggestionStore, slash_suggestions


def _interrupt(change, store, service, gateway, settings):
    if change in ('dismiss', 'never'):
        slash_suggestions([change, 'install:incident'], service)
    if change in ('auto_suggest', 'install_suggest'):
        settings[change] = False
    if change == 'zero':
        settings['install_suggest_daily_limit'] = 0
    if change == 'version':
        store.transition('i-1', 'presented', 'presented', version=3)
    if change in ('revision', 'other_revision'):
        store.dismiss('skill-1', '2' if change == 'revision' else '3', source='slash')
    if change == 'expired':
        store.transition('i-1', 'presented', 'presented', expires_at=1)
    if change == 'missing':
        store.unreserve('i-1', None)
    if change.startswith('mid'):
        capability = gateway.capability

        def stop():
            if change == 'mid-dismiss':
                slash_suggestions(['dismiss', 'install:incident'], service)
            else:
                settings['install_suggest'] = False
            return capability()
        gateway.capability = stop


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
@pytest.mark.parametrize('change', ['ready', 'never', 'dismiss', 'auto_suggest', 'install_suggest',
                                    'zero', 'mid', 'mid-dismiss', 'expired', 'version', 'missing',
                                    'revision', 'other_revision', 'lost_claim'])
def test_install_review_requires_current_offer(tmp_path, monkeypatch, surface, change):
    async def scenario():
        service, gateway, state = _service(tmp_path, monkeypatch, 'default')
        service.close = lambda: None
        ui = surface(tmp_path, service)
        identity = await _native_card(ui)
        store = _install_store(ui)
        settings = {}
        service._get_config = settings.get
        _interrupt(change, store, service, gateway, settings)
        if change == 'lost_claim':
            monkeypatch.setattr(SuggestionStore, 'transition', lambda *_a, **_kw: None)
        await ui.click(identity, INSTALL)
        calls = [name for name, _ in gateway.calls]
        if change in ('ready', 'other_revision'):
            assert calls == ['capability', 'register'] and state.identity()['state'] == 'active'
            assert ui.record(identity)['operation'] == 'install'
            assert store.get('i-1')['state'] == 'confirmed'
        else:
            assert ui.record(identity)['operation'] == 'install_suggest'
            if change.startswith('mid'):
                assert 'capability' in calls  # The interrupt actually ran.
            assert (store.get('i-1') or {}).get('state') != 'confirmed'
            assert not any(d.get('choice') == 'install' for d in store.snapshot()['decisions'])
        assert not service.installed.installations()
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
@pytest.mark.parametrize('change', ['closed', 'hash', 'expired', 'owner'])
def test_share_requires_the_original_presented_row(tmp_path, surface, change):
    async def scenario():
        service = Guest(tmp_path)
        service.state = 'ready'
        ui = surface(tmp_path, service)
        identity = await _card(ui)
        updates = {'closed': {}, 'hash': {'content_hash': 'other'}, 'expired': {'expires_at': 1},
                   'owner': {'owner': {'account_id': 'other'}}}
        state = 'closed' if change == 'closed' else 'presented'
        _store(tmp_path).transition('s-1', 'presented', state, **updates[change])
        await ui.click(identity, SHARE)
        assert not service.enrolled and not service.applied
        ui.runtime.close()
    asyncio.run(scenario())


def test_desktop_stop_during_detail_never_confirms(tmp_path):
    service = desktop._Service(tmp_path)
    store = desktop._pending(service)
    detail = service.skill_detail
    settings = {}
    service._get_config = settings.get

    def stop(skill):
        settings['install_suggest'] = False
        return detail(skill)

    service.skill_detail = stop
    result = desktop._choose(desktop._app(service), 'install')
    assert result.json()['state'] == 'settled'
    assert store.get('inst-0001')['state'] == 'closed'
