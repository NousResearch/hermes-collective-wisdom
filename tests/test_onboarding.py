"""Fresh profiles use Hermes access, not device status or setup approval."""
# pylint: disable=missing-function-docstring,protected-access,unused-import,redefined-outer-name
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_portal_access import portal, library
from test_lazy_device import device
from test_contribution_review import reviewer
from test_desktop_share_card import _pending, _choose, _card
from test_setup_prompt import _args, _native_invocation
from test_suggestions_before_enrollment import _host, _run

from hermes_wisdom_plugin.auto_suggest import SuggestionStore, slash_suggestions
from hermes_wisdom_plugin.install_suggest import INSTALL_STATE_KEY
from hermes_wisdom_plugin.commands import run_cli, run_slash
from hermes_wisdom_plugin.desktop_api import build_router
from hermes_wisdom_plugin.runtime import InvocationService
from hermes_wisdom_plugin import auto_suggest_host
from hermes_wisdom_plugin.native_review import NativeReviewController
from hermes_wisdom_plugin.review_state import ReviewState
from hermes_wisdom_plugin.errors import WisdomAuthError
from hermes_wisdom_plugin.package import source_fingerprint
from hermes_wisdom_plugin import top_skills

DISABLED = 'Your team does not have Collective Wisdom enabled.'
CONNECT = 'Connect with Nous'


def _access(portal, state):
    if state == 'signed_out':
        portal.provider = {'guest': True}
    elif state == 'team_disabled':
        portal.claims.pop('wisdom_scopes')
    elif state == 'unavailable':
        portal.claims['exp'] = 1


@pytest.mark.parametrize('state,copy', [
    ('ready', 'ready'), ('signed_out', CONNECT),
    ('team_disabled', DISABLED), ('unavailable', 'unavailable')])
@pytest.mark.parametrize('command', ['status', 'setup'])
def test_commands_explain_access_without_mutating(portal, capsys, state, copy, command):
    _access(portal, state)
    service = portal.service()
    service.gateway_injection = lambda *, apply_default: (
        None if not apply_default else pytest.fail('must not grant chat injection'))
    assert run_cli(_args(command), service) == 0
    for output in (capsys.readouterr().out, run_slash((command, []), service)):
        assert copy in output and 'Setup:' not in output and 'terminal' not in output
        assert (CONNECT in output) == (state == 'signed_out')
    assert not service._state.path.exists() and not portal.calls


def test_catalog_commands_work_immediately(portal, library, capsys):
    service = library.service
    assert run_cli(_args('browse', '--json'), service) == 0
    assert json.loads(capsys.readouterr().out)['skills'][0]['id'] == 'skill-1'
    assert 'Skills published by your team' in run_slash(('browse', []), service)
    assert portal.calls == ['list'] and not service._state.path.exists()


def test_signed_out_local_offer_is_not_an_account(tmp_path, monkeypatch):
    controller, _, services, posted, state = _host(tmp_path, monkeypatch)
    monkeypatch.setattr(InvocationService, 'access', lambda _: {'state': 'signed_out'})
    monkeypatch.setattr(InvocationService, 'binding', lambda _: (_ for _ in ()).throw(
        RuntimeError('no account')))
    controller.side_question = lambda *_a, **_kw: '{"share": true}'
    _run(controller)
    assert len(posted) == 1
    [row] = list(SuggestionStore(state, tmp_path).snapshot()['pending'].values())
    assert row['owner'] == {'profile_name': 'work', 'local_home': str(tmp_path)}
    assert all(value.client is None for value in services) and not state.get('wisdom-core')


def _http(portal):
    if hasattr(portal, 'packages'):
        portal.packages.close = lambda: None
    app = FastAPI()
    app.include_router(build_router(portal.service))
    return TestClient(app)


@pytest.mark.parametrize('state', ['ready', 'team_disabled', 'unavailable', 'signed_out'])
def test_bootstrap_does_not_need_device_or_registration(portal, state):
    _access(portal, state)
    http = _http(portal)
    data = http.get('/bootstrap').json()
    assert data['status']['state'] == state and data['installations'] == []
    assert 'private-session' not in repr(data) and not portal.calls
    assert http.post('/enrollment/confirm', json={'accepted': True,
        'view_id': 'wiv_12345678', 'disclosure_version': 'wisdom-desktop-v1'}).status_code >= 400
    assert not portal.service()._state.path.exists()


def test_native_catalog_and_install_offer_need_only_login(portal, library, tmp_path):
    service = library.service
    caller = replace(_native_invocation('telegram'), profile='work')
    reviews = NativeReviewController(ReviewState(service._state, tmp_path))
    browse = reviews.request_catalog(service, caller, 'browse')
    assert browse['owner'] == service.binding()
    offer = reviews.request_card(service, caller, 'install_suggest', {
        'operation': 'install_suggest', 'skill_name': 'skill-one', 'skill_id': 'skill-1',
        'version': 1, 'suggestion_id': 'i-1'})
    assert offer['owner'] == browse['owner'] and service._local_identity() is None
    reviews.bind_message(offer['id'], caller, 'first')
    portal.claims['sid'] = 'another-login'
    with pytest.raises(WisdomAuthError):
        reviews.act(offer['id'], 'installsuggest.dismiss', portal.service(),
                    replace(caller, message_id='first'))


def test_install_verdict_cannot_cross_login(portal, library):
    [chosen] = library.pool()
    portal.claims['sid'] = 'other'
    next_service = portal.service()
    next_service.client = library.service.client
    host = SimpleNamespace(_service=lambda: next_service, _close_service=lambda _: None)
    current = auto_suggest_host._install_current(host)
    assert current(chosen['skill_id'], chosen['version'])
    assert not current(chosen['skill_id'], chosen['version'], chosen['owner'])


@pytest.mark.parametrize('kind', ['install', 'share'])
@pytest.mark.parametrize('change', ['login', 'unowned'])
def test_injected_card_never_renders_for_new_login(tmp_path, monkeypatch, kind, change):
    controller, reader, _, posted, _ = _host(tmp_path, monkeypatch)
    first = controller.candidate('incident')
    if change == 'unowned':
        first.pop('owner')
    store = controller.install_store if kind == 'install' else controller.store
    store.add_pending({**first, 'id': 'suggest-1234', 'skill': 'incident', 'kind': kind,
                       'skill_id': 'skill-1', 'version': 1, 'state': 'pending',
                       'route': {'platform': 'desktop', 'session_key': 'chat-1'},
                       'session_id': 'session-1', 'expires_at': store.clock() + 60})
    reader.value = replace(reader.value, account_id='second')
    controller.install_current = lambda _id, _version, expected=None: expected is None
    show = controller.install_tool if kind == 'install' else controller.tool
    with pytest.raises(PermissionError):
        show({'skill': 'incident'}, session_id='session-1')
    assert not posted and not store.get('suggest-1234')
    assert store.snapshot()['day']['blocked'] is True


@pytest.mark.parametrize('change', ['same', 'edit', 'disabled', 'expired', 'new_login'])
def test_provider_to_real_review_without_registration(device, monkeypatch, change):
    service = device.service()
    prepared, source, _ = reviewer(service.profile[1])
    monkeypatch.setattr('hermes_wisdom_plugin.install_host.InstallationHost',
                        lambda _: prepared.host)
    facts = top_skills.TopSkill('reviewed-skill', 'Review.', 4, 2, None, False)
    monkeypatch.setattr(top_skills, 'owner_skill', lambda *_a, **_kw: (facts, source))
    monkeypatch.setattr(top_skills, 'collect_top_skills', lambda *_a, **_kw: SimpleNamespace(
        items=[facts]))
    device.claims['wisdom_scopes'].append('wisdom:publish')
    store = _pending(service)
    store.transition('sugg-0001', 'presented', 'presented', skill='reviewed-skill',
                     content_hash=source_fingerprint(source),
                     owner={'profile_name': 'work', 'local_home': str(service.profile[1])})
    device.provider['guest'] = True
    http = _http(device)
    assert _choose(http, 'share').json()['state'] == 'connect'
    assert not device.direct.identity()
    device.provider.pop('guest')
    if change == 'edit':
        (source / 'note.txt').write_text('different package')
    if change == 'disabled':
        device.claims.pop('wisdom_scopes')
    if change == 'expired':
        device.claims['exp'] = 1
    card = _card(http).json()
    if change == 'new_login':
        device.claims['sid'] = 'another-login'
    result = _choose(http, 'continue')
    if change == 'same':
        assert card['state'] == 'resume_ready' and result.json()['state'] == 'confirmed'
        assert device.direct.identity()['state'] == 'reserved'
        assert len(device.direct.read()['drafts']) == 1
    else:
        assert result.status_code >= 400 and not device.direct.read()['drafts']
    assert not device.direct.read()['publications'] and not device.gateway.calls


def test_desktop_review_rejects_login_change_during_registration(device):
    http = _http(device)
    view = http.post('/views').json()['view_id']
    register = device.packages.register_identity

    def replace_login(key):
        device.claims['sid'] = 'new-session'
        return register(key)

    device.packages.register_identity = replace_login
    result = http.post('/install/review', json={'view_id': view, 'reference': 'skill-1@v1'})
    assert result.status_code >= 400 and not device.packages.calls
    assert device.direct.identity()['state'] == 'registering'


def test_private_suggestions_list_never_projects_another_teams_names(portal):
    service = portal.service()
    store = SuggestionStore(service._state, service.root, key=INSTALL_STATE_KEY)
    store.add_pending({'id': 'inst-001', 'skill': 'private-item', 'skill_id': 'skill-1',
                       'state': 'presented', 'owner': service.binding(), 'version': 1,
                       'created_at': store.clock(), 'expires_at': store.clock() + 50})
    store.record('shown', 'private-item', skill_id='skill-1', version=1)
    assert 'private-item' in slash_suggestions([], service)
    portal.provider['org_id'] = portal.claims['org_id'] = 'another-org'
    assert 'private-item' not in slash_suggestions([], portal.service())
    portal.provider['guest'] = True
    assert 'private-item' not in slash_suggestions([], portal.service())


def test_view_does_not_revive_after_observed_login_roundtrip(portal):
    http = _http(portal)
    original = portal.claims['sid']
    view = http.post('/views').json()['view_id']
    portal.claims['sid'] = 'other'
    assert http.delete('/views/' + view).status_code == 401
    portal.claims['sid'] = original
    assert http.delete('/views/' + view).status_code == 401
