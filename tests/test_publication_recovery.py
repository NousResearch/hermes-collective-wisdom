"""A missing submission acknowledgement belongs to the original operation, not today's bytes."""
# pylint: disable=missing-function-docstring,protected-access,redefined-outer-name,unused-import
from collections import Counter
from types import SimpleNamespace

import pytest
from test_desktop_share_card import _card, _choose, _pending
from test_onboarding import device, portal, _http, reviewer, top_skills, source_fingerprint, _args
from test_runtime_composition import Gateway

from hermes_wisdom_plugin.access import status
from hermes_wisdom_plugin.commands import run_cli
from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomConflict

NAME = 'reviewed-skill'


@pytest.fixture
def author(device, monkeypatch):
    device.claims['wisdom_scopes'].append('wisdom:publish')
    factory = device.service
    initial = factory()
    host, source, _ = reviewer(initial.profile[1])
    monkeypatch.setattr('hermes_wisdom_plugin.install_host.InstallationHost', lambda _: host.host)
    facts = top_skills.TopSkill(NAME, 'Review.', 4, 2, None, False)
    monkeypatch.setattr(top_skills, 'owner_skill', lambda *_a, **_kw: (facts, source))
    monkeypatch.setattr(top_skills, 'collect_top_skills', lambda *_a, **_kw: SimpleNamespace(
        items=[facts]))
    gateway = Gateway(initial.binding(), mode='open')
    gateway.capability = device.gateway.capability
    gateway.register_identity = device.gateway.register_identity
    gateway.close = lambda: None
    gateway.state.fail_after_effect.add('submit')

    def service():
        value = factory()
        value.client = gateway
        return value

    device.service = service
    return SimpleNamespace(host=device, service=service, source=source, effects=gateway.state)


def _receipt(author):
    service = author.service()
    draft = service.suggest(NAME, allow_model_review=False)
    return service.publication_review(draft['draft_id'])['receipt']


def _unknown(author):
    receipt = _receipt(author)
    result = author.service().publication_submit(receipt)
    assert result['phase'] == 'draft_submission_unknown'
    assert author.effects.calls == Counter(upload=1, submit=1)
    return result['operation_id']


def _edit(author):
    path = author.source / 'SKILL.md'
    path.write_text(path.read_text() + '\nChanged after review.\n')


@pytest.mark.parametrize('active', [False, True])
def test_status_reopens_exact_operation_without_registration(author, active, capsys):
    device = author.host
    if active:
        device.service().ensure_installation()
    device.claims['wisdom_scopes'].remove('wisdom:install')
    operation = _unknown(author)
    prior = device.direct.identity()
    for result in (status(author.service(), operations=True), _http(device).get('/bootstrap')
                   .json()['status']):
        row, = result.get('pending_operations', [])
        assert row['operation_id'] == operation and row['phase'] == 'draft_submission_unknown'
        assert row['kind'] == 'publication' and result['can_install'] is False
    assert run_cli(_args('status'), author.service()) == 0
    assert 'hermes wisdom publication reopen ' + operation in capsys.readouterr().out
    assert device.direct.identity() == prior and author.effects.calls == Counter(upload=1, submit=1)
    author.effects.fail_after_effect.clear()
    assert author.service().publication_reopen(operation)['publication_state'] == 'published'
    assert author.effects.calls == Counter(upload=1, submit=1, approve=1, head=1, publish=1)
    assert author.service().share_status(NAME) is None
    assert not status(author.service(), operations=True).get('pending_operations')
    assert len(device.gateway.calls) == (2 if active else 0)
    _edit(author)
    assert _receipt(author)


@pytest.mark.parametrize('change', ['publish', 'read', 'account', 'team'])
@pytest.mark.parametrize('active', [False, True])
def test_foreign_or_unentitled_owner_cannot_reopen(author, change, active):
    device = author.host
    if active:
        device.service().ensure_installation()
    operation = _unknown(author)
    if change in ('publish', 'read'):
        device.claims['wisdom_scopes'].remove('wisdom:' + change)
    elif change == 'account':
        device.provider['user_id'] = device.claims['sub'] = 'another'
    else:
        device.provider['org_id'] = device.claims['org_id'] = 'another'
    assert operation not in repr(status(author.service(), operations=True))
    with pytest.raises((WisdomAuthError, WisdomConflict)):
        author.service().publication_reopen(operation)
    assert author.effects.calls == Counter(upload=1, submit=1)
    assert device.direct.publication(operation)['phase'] == 'draft_submission_unknown'


@pytest.mark.parametrize('entry', ['direct', 'connect'])
@pytest.mark.parametrize('edited', [False, True])
@pytest.mark.parametrize('active', [False, True])
def test_offer_routes_to_original_recovery_before_new_draft(author, entry, edited, active):
    device = author.host
    if active:
        device.service().ensure_installation()
    device.claims['wisdom_scopes'].remove('wisdom:install')
    operation = _unknown(author)
    original = device.direct.publication(operation)
    if edited:
        _edit(author)
    service = author.service()
    store = _pending(service)
    local = {'profile_name': 'work', 'local_home': str(service.profile[1])}
    store.transition('sugg-0001', 'presented', 'presented', skill=NAME,
                     content_hash=source_fingerprint(author.source),
                     owner=local if entry == 'connect' else service.binding())
    http = _http(device)
    if entry == 'connect':
        device.provider['guest'] = True
        assert _choose(http, 'share').json()['state'] == 'connect'
        device.provider.pop('guest')
        device.claims['sid'] = 'fresh-session'
        assert _card(http).json()['state'] == 'resume_ready'
    card = _choose(http, 'continue' if entry == 'connect' else 'share').json()
    assert card['state'] == 'settled' and 'draft_id' not in card and not card['actions']
    assert card['operation_id'] == operation
    assert 'hermes wisdom publication reopen ' + operation in str(card['items'])
    assert _card(_http(device)).json() == card
    assert _choose(http, 'share').status_code >= 400
    assert len(device.direct.read()['drafts']) == 1
    assert device.direct.read()['publications'] == {operation: original}
    assert author.effects.calls == Counter(upload=1, submit=1)


def test_direct_preparation_refuses_unresolved_source_after_edit(author):
    operation = _unknown(author)
    _edit(author)
    with pytest.raises(WisdomConflict, match=operation):
        author.service().suggest(NAME, allow_model_review=False)
    assert len(author.host.direct.read()['drafts']) == 1
    assert author.effects.calls == Counter(upload=1, submit=1)


def test_local_reviewer_also_fences_edited_source(author):
    operation = _unknown(author)
    _edit(author)
    service = author.service()
    with pytest.raises(WisdomConflict, match=operation):
        service._contribution_reviewer().prepare(NAME, allow_model_review=False)
    assert len(author.host.direct.read()['drafts']) == 1
    assert author.effects.calls == Counter(upload=1, submit=1)


def test_previously_reviewed_second_revision_cannot_race_recovery(author):
    first = _receipt(author)
    original = (author.source / 'SKILL.md').read_bytes()
    _edit(author)
    second = _receipt(author)
    path = author.source / 'SKILL.md'
    edited = path.read_bytes()
    path.write_bytes(original)
    prior = author.service().publication_submit(first)
    assert prior['phase'] == 'draft_submission_unknown'
    path.write_bytes(edited)
    with pytest.raises(WisdomConflict, match=prior['operation_id']):
        author.service().publication_submit(second)
    assert author.effects.calls == Counter(upload=1, submit=1)
    assert list(author.host.direct.read()['publications']) == [prior['operation_id']]
