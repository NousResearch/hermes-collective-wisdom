"""Capture actual fork and fallback inputs across changes after candidate selection."""
# pylint: disable=missing-function-docstring,protected-access,redefined-outer-name,unused-import
from types import SimpleNamespace

import pytest
from test_auto_suggest import DUE
from test_auto_suggest_cards import _build as share_build
from test_auto_suggest_fork import _learn, _turn
from test_install_suggest_cards import _build
from test_portal_access import library, portal
from test_suggestions_before_enrollment import _host, _run

from hermes_wisdom_plugin import auto_suggest, auto_suggest_host
from hermes_wisdom_plugin.install_suggest import INSTALL_TOOL


@pytest.fixture
def background(library, tmp_path):
    host, cards, ctl = _build(tmp_path)
    runtime = SimpleNamespace(_service=lambda: library.service, _close_service=lambda _: None)
    ctl.install_pool = auto_suggest_host._install_pool(runtime, host.install_store)
    ctl.install_current = auto_suggest_host._install_current(runtime)
    host.install_script = [{'skill': 'skill-one', 'reason': 'Useful.'}]
    listing = library.service.client.list_skills

    def described(**kwargs):
        page = listing(**kwargs)
        page.skills[0].value['author_description'] = 'Team description sentinel'
        return page

    library.service.client.list_skills = described
    return host, cards, ctl


def _change(portal, host, change):
    if change == 'signed_out':
        portal.provider['guest'] = True
    if change == 'disabled':
        portal.claims['wisdom_scopes'] = []
    if change == 'org':
        portal.claims['org_id'] = portal.provider['org_id'] = 'another'
    if change == 'session':
        portal.claims['sid'] = 'another'
    if change == 'stop':
        host.settings['install_suggest'] = False
    if change == 'zero':
        host.settings['install_suggest_daily_limit'] = 0
    if change == 'parent':
        host.settings['auto_suggest'] = False


@pytest.mark.parametrize('change', ['ready', 'signed_out', 'disabled', 'org', 'session', 'stop',
                                    'zero', 'parent'])
@pytest.mark.parametrize('mixed', [False, True])
def test_fork_only_receives_still_eligible_sections(background, portal, change, mixed):
    host, cards, ctl = background
    record = host.install_store.record

    def interrupt(event, *args, **kwargs):
        record(event, *args, **kwargs)
        if event == 'asked':
            _change(portal, host, change)

    host.install_store.record = interrupt
    if mixed:
        _learn(ctl)
        host.fork_script = [{'skill': 'incident', 'reason': 'Useful.'}]
    _turn(ctl, signals=DUE, platform='desktop')
    assert portal.calls == ['list']
    team = change == 'ready'
    personal = mixed and change != 'parent'
    assert len(host.forks) == int(team or personal)
    for fork in host.forks:
        assert ('skill-one' in fork['prompt']) is team
        assert ('Team description sentinel' in fork['prompt']) is team
        assert (INSTALL_TOOL in fork['tools']) is team
        assert ('Review incident notes.' in fork['prompt']) is personal
    assert len(cards.posted) == int(team) + int(personal)
    assert not host.injected


@pytest.mark.parametrize('when', ['prompt', 'verdict', 'reservation', 'fallback'])
def test_recheck_at_dispatch_and_delivery(background, portal, monkeypatch, when):
    host, cards, ctl = background
    obj, method = {'prompt': (auto_suggest, 'fork_prompt'), 'verdict': (ctl, 'fork_session'),
                   'reservation': (host.install_store, 'add_pending'),
                   'fallback': (ctl.cards, 'post')}[when]
    original = getattr(obj, method)

    def interrupt(*args, **kwargs):
        if when == 'fallback':
            _change(portal, host, 'org')
            return auto_suggest.CARD_REFUSED
        result = original(*args, **kwargs)
        _change(portal, host, 'org' if when != 'verdict' else 'stop')
        return result

    monkeypatch.setattr(obj, method, interrupt)
    _turn(ctl, signals=DUE, platform='desktop')
    assert portal.calls == ['list']
    assert len(host.forks) == int(when != 'prompt')
    assert not cards.posted and not host.injected
    assert not host.install_store.snapshot()['day'].get('shown')


@pytest.mark.parametrize('fork', [False, True])
@pytest.mark.parametrize('change', ['stop', 'owner', 'zero'])
def test_no_obsolete_local_input(tmp_path, fork, change):
    host, cards, ctl = share_build(tmp_path, fork=fork)
    record = host.store.record

    def interrupt(event, *args, **kwargs):
        record(event, *args, **kwargs)
        if event == 'asked':
            if change == 'owner':
                host.facts['incident'] = {**host.facts['incident'], 'owner': {'account_id': 'B'}}
            elif change == 'stop':
                host.settings['auto_suggest'] = False
            else:
                host.settings['auto_suggest_daily_limit'] = 0

    host.store.record = interrupt
    _learn(ctl)
    _turn(ctl, signals=DUE, platform='desktop')
    assert not host.forks and not host.asked
    assert not cards.posted and not host.injected


def test_revalidation_does_not_repeat_local_ranking(tmp_path, monkeypatch):
    ctl, _, _, posted, _ = _host(tmp_path, monkeypatch)
    candidate = ctl.candidate
    reads = []

    def read(name):
        reads.append(name)
        return candidate(name)

    ctl.candidate = read
    ctl.side_question = lambda *_a, **_kw: '{"share": true}'
    _run(ctl)
    assert len(posted) == 1
    assert reads == ['incident', 'incident']  # Initial selection and post-model file check.


def test_tool_rechecks_switch_after_slow_reread(tmp_path):
    host, _, ctl = _build(tmp_path, api=False)
    _turn(ctl, signals=DUE, platform='desktop')
    check = ctl.install_current

    def stop(*args):
        host.settings['install_suggest'] = False
        return check(*args)

    ctl.install_current = stop
    with pytest.raises(PermissionError):
        ctl.install_tool({'skill': 'incident-handoff'}, session_id='s1')
