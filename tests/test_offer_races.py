"""Exercise account and per-skill interruptions inside a single suggestion check."""
# pylint: disable=missing-function-docstring,protected-access,redefined-outer-name,unused-import
from types import SimpleNamespace

import pytest
import test_desktop_share_card as share
import test_install_suggest_cards as install
from test_auto_suggest import DUE
from test_auto_suggest_fork import _learn, _turn
from test_offer_lifetime import _change
from test_offer_prompts import background, library, portal
from test_onboarding import _http

from hermes_wisdom_plugin import auto_suggest, auto_suggest_host


def _fresh_reader(portal, library):
    factory = portal.service
    client = library.service.client
    client.close = lambda: None

    def fresh():
        service = factory()
        service.client = client
        return service

    portal.service = fresh
    return SimpleNamespace(_service=fresh, _close_service=lambda _: None)


@pytest.mark.parametrize('change', ['sid', 'org_id', 'signed_out', 'disabled', 'permission',
                                    'unavailable', 'ready'])
def test_install_interrupted_during_detail_read(portal, library, change):
    _fresh_reader(portal, library)
    portal.claims['wisdom_scopes'].append('wisdom:install')
    service = library.service
    store = install._pending(service, version=1)
    store.transition('inst-0001', 'presented', 'presented', owner=service.binding())
    original = service.client.skill
    claims, provider = portal.claims.copy(), portal.provider.copy()
    reads = []

    def interrupt(key):
        reads.append(key)
        result = original(key)
        if change != 'ready':
            _change(portal, change)
        return result

    service.client.skill = interrupt
    first = install._choose(_http(portal), 'install')
    assert reads == ['skill-1']
    portal.claims, portal.provider = claims, provider
    service.client.skill = original
    reopened = _http(portal)
    state = install._card(reopened).json()['state']
    if change == 'unavailable':
        assert first.status_code == 401 and state == 'pending'
        assert install._choose(reopened, 'install').json()['state'] == 'confirmed'
    elif change == 'ready':
        assert first.json()['state'] == state == 'confirmed'
    else:
        assert state == 'settled' and first.json().get('state') != 'confirmed'
        assert install._choose(reopened, 'install').status_code == 409


@pytest.mark.parametrize('sid', [False, True])
def test_portal_change_excludes_old_team_input_and_listing(background, portal, library, sid):
    host, cards, ctl = background
    if not sid:
        portal.claims.pop('sid')
    runtime = _fresh_reader(portal, library)
    ctl.install_pool = auto_suggest_host._install_pool(runtime, host.install_store)
    ctl.install_current = auto_suggest_host._install_current(runtime)
    owner = portal.service().binding()
    record = host.install_store.record

    def interrupt(event, *args, **kwargs):
        record(event, *args, **kwargs)
        if event == 'asked':
            portal.provider['portal_base_url'] = 'https://other.invalid'

    host.install_store.record = interrupt
    _turn(ctl, signals=DUE, platform='desktop')
    assert not host.forks and not cards.posted
    assert portal.service().binding() != owner
    assert ctl.install_pool() and portal.calls == ['list', 'list']
    portal.provider['access_token'] = 'rotated'
    assert ctl.install_pool() and portal.calls == ['list', 'list']


@pytest.mark.parametrize('team,action', [(True, 'never'), (False, 'dismiss'), (False, 'never')])
@pytest.mark.parametrize('when', ['asked', 'verdict', 'reserve', 'fallback'])
def test_stop_before_dispatch_or_delivery(background, library, team, action, when):
    host, cards, ctl = background
    store = host.install_store if team else host.store
    if not team:
        host.settings['install_suggest'] = False
        _learn(ctl)
        host.fork_script = [{'skill': 'incident', 'reason': 'Useful.'}]
    service = SimpleNamespace(binding=library.service.binding, root=store.root, _state=store.state,
                              resolve_skill=lambda _: {'skill': {'id': 'skill-1'}},
                              share_candidate=lambda _: host.facts['incident'])
    replies = []

    def stop(event):
        if when == event:
            name = 'install:skill-one' if team else 'incident'
            replies.append(auto_suggest.slash_suggestions([action, name], service))

    _interrupt_at(store, ctl, when, stop)
    _turn(ctl, signals=DUE, platform='desktop')
    assert replies and "won't suggest" in replies[0]
    assert len(host.forks) == int(when != 'asked')
    assert not cards.posted and not host.injected
    assert not store.snapshot()['day'].get('shown')
    assert not store.snapshot()['day'].get('blocked')


def _interrupt_at(store, ctl, when, stop):
    record, add = store.record, store.add_pending

    def interrupt(event, *args, **kwargs):
        record(event, *args, **kwargs)
        stop(event)

    def reserve(row):
        add(row)
        stop('reserve')

    def refuse(*_args, **_kwargs):
        stop('fallback')
        return auto_suggest.CARD_REFUSED

    store.record, store.add_pending = interrupt, reserve
    if when == 'fallback':
        ctl.cards.post = refuse


@pytest.mark.parametrize('action', ['never', 'dismiss', None])
def test_local_stop_during_final_team_check(background, library, monkeypatch, action):
    host, cards, ctl = background
    _learn(ctl)
    service = SimpleNamespace(binding=library.service.binding, root=host.store.root,
                              _state=host.store.state,
                              share_candidate=lambda _: host.facts['incident'])
    pool, prompt = ctl.install_pool, auto_suggest.fork_prompt
    composed, replies = [], []

    def compose(*args):
        composed.append(prompt(*args))
        return composed[-1]

    def binding():
        if action and composed and not replies:
            replies.append(auto_suggest.slash_suggestions([action, 'incident'], service))
        return pool.binding()

    monkeypatch.setattr(auto_suggest, 'fork_prompt', compose)
    ctl.install_pool = type(pool)(pool, binding)
    _turn(ctl, signals=DUE, platform='desktop')
    if action:
        assert len(replies) == 1 and "won't suggest" in replies[0]
    assert 'Review incident notes.' in composed[0]
    assert len(host.forks) == len(cards.posted) == 1 and not host.injected
    sent = host.forks[0]['prompt']
    assert 'Team description sentinel' in sent
    assert ('Review incident notes.' in sent) is (action is None)


def test_stopped_team_version_does_not_remove_sibling(tmp_path, monkeypatch):
    host, cards, ctl = install._build(tmp_path)
    sibling = {**host.pool[0], 'slug': 'weekly-report', 'skill_id': 'skill-2'}
    host.pool.append(sibling)
    host.install_script = [{'skill': sibling['slug'], 'reason': 'Useful.'}]
    prompt = auto_suggest.fork_prompt

    def interrupt(*args):
        text = prompt(*args)
        host.install_store.dismiss('skill-1', '2', source='slash')
        return text

    monkeypatch.setattr(auto_suggest, 'fork_prompt', interrupt)
    _turn(ctl, signals=DUE, platform='desktop')
    assert len(host.forks) == len(cards.posted) == 1
    assert 'incident-handoff' not in host.forks[0]['prompt']
    assert 'weekly-report' in host.forks[0]['prompt']


@pytest.mark.parametrize('team', [True, False])
def test_retired_reservation_cannot_post(background, team):
    host, cards, ctl = background
    store = host.install_store if team else host.store
    if not team:
        host.settings['install_suggest'] = False
        _learn(ctl)
        host.fork_script = [{'skill': 'incident', 'reason': 'Useful.'}]
    add = store.add_pending

    def retire(row):
        add(row)
        store.set_pending_state(row['id'], 'closed')

    store.add_pending = retire
    _turn(ctl, signals=DUE, platform='desktop')
    assert len(host.forks) == 1 and not cards.posted and not host.injected
    assert not store.snapshot()['day'].get('shown')


def test_refused_card_does_not_extend_an_expired_reservation(background):
    host, cards, ctl = background

    def expire(*_args, **_kwargs):
        host.clock.now += auto_suggest.CARD_TTL_SECONDS + 1
        return auto_suggest.CARD_REFUSED

    ctl.cards.post = expire
    _turn(ctl, signals=DUE, platform='desktop')
    assert len(host.forks) == 1 and not cards.posted and not host.injected
    assert not host.install_store.snapshot()['day'].get('shown')


@pytest.mark.parametrize('revision', ['sha-1', 'other'])
def test_late_row_cannot_reopen_dismissed_revision(tmp_path, revision):
    service = share._Service(tmp_path)
    store = share._pending(service)
    store.dismiss('incident', revision, source='slash')
    share._pending(service)
    http = share._app(service)
    if revision == 'sha-1':
        assert share._card(http).json()['state'] == 'settled'
        assert share._choose(http, 'share').status_code == 409
    else:
        assert share._choose(http, 'share').json()['state'] == 'confirmed'
