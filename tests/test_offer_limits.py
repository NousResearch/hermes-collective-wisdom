"""One profile reservation follows each automatic offer through every surface."""
# pylint: disable=missing-function-docstring,protected-access
import asyncio
import time

import pytest
import test_auto_suggest_cards as share
import test_desktop_share_card as desktop
import test_install_suggest_cards as install
from test_connect import Guest, SlackHarness, TelegramHarness, _guest


@pytest.mark.parametrize('kind', ['auto_suggest', 'install_suggest'])
@pytest.mark.parametrize('limit', [0, -1, '0', 1, '3', False, True, None, 'invalid', {}, 0.5])
def test_reserved_card_can_be_chosen_once(tmp_path, kind, limit):
    is_install = kind == 'install_suggest'
    delivery = install if is_install else share
    api = install if is_install else desktop
    host, cards, ctl = delivery._build(tmp_path)
    host.clock.value = time.time()
    ctl.clock = host.store.clock = time.time
    store = host.install_store if is_install else host.store
    store.clock = time.time
    host.settings.update(auto_suggest_daily_limit=0, install_suggest_daily_limit=0)
    host.settings[kind + '_daily_limit'] = limit
    if is_install:
        install._turn(ctl, signals=install.DUE, platform='desktop')
    else:
        share._suggest(ctl)
    if str(limit) in ('0', '-1'):
        assert not cards.posted and not delivery._rows(host)
        return
    row, = delivery._rows(host)
    assert cards.posted and store.snapshot()['day']['shown'] == 1
    service = api._Service(tmp_path)
    service._state = host.store.state
    service._get_config = host.settings.get
    service.binding = lambda: row['owner']
    service.share_candidate = lambda _: {'content_hash': row['content_hash']}
    http = api._app(service)
    args = row['id'], row['session_id']
    assert api._card(http, *args).json()['state'] == 'pending'
    choice = 'install' if is_install else 'share'
    assert api._choose(http, choice, *args).json()['state'] == 'confirmed'
    assert store.snapshot()['day']['shown'] == 1


@pytest.mark.parametrize('kind', ['auto_suggest', 'install_suggest'])
@pytest.mark.parametrize('stop', ['limit', 'parent', 'switch'])
def test_delayed_tool_cannot_present_stopped_offer(tmp_path, kind, stop):
    is_install = kind == 'install_suggest'
    delivery = install if is_install else share
    host, _, ctl = delivery._build(tmp_path, api=False)
    if is_install:
        install._turn(ctl, signals=install.DUE, platform='desktop')
    else:
        share._suggest(ctl)
    row, = delivery._rows(host)
    if stop == 'limit':
        host.settings[kind + '_daily_limit'] = '0'
    else:
        host.settings['auto_suggest' if stop == 'parent' else kind] = False
    with pytest.raises(PermissionError):
        (ctl.install_tool if is_install else ctl.tool)({'skill': row['skill']},
                                                       session_id=row['session_id'])
    assert not any(event['event'] == 'shown' for event in
                   (host.install_store if is_install else host.store).snapshot()['decisions'])


@pytest.mark.parametrize('limit', [None, False, 'invalid', '3', 1])
def test_connect_keeps_the_reserved_offer(tmp_path, limit):
    service, http, _ = _guest(tmp_path)
    assert desktop._choose(http, 'share').json()['state'] == 'connect'
    service.state = 'ready'
    service._get_config = {'auto_suggest_daily_limit': limit}.get
    assert desktop._card(http).json()['state'] == 'resume_ready'
    assert desktop._choose(http, 'continue').json()['state'] == 'confirmed'
    assert service.prepared == ['incident']


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
def test_manual_share_return_is_not_an_automatic_offer(tmp_path, surface):
    async def scenario():
        service = Guest(tmp_path)
        ui = surface(tmp_path, service)
        service.profile = (ui.caller.profile, tmp_path)
        owner = {'profile_name': ui.caller.profile, 'local_home': str(tmp_path)}
        ui.runtime.begin_connect(ui.caller, 'incident', 'sha-1', owner)
        await ui.flush()
        identity, = ui.runtime.reviews.state._load()['records']
        service.state = 'ready'
        service._get_config = {'auto_suggest': False, 'auto_suggest_daily_limit': 0}.get
        await ui.click(identity, 'connect.return')
        assert ui.record(identity)['operation'] == 'suggest' and not service.applied
        ui.runtime.close()
    asyncio.run(scenario())
