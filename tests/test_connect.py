"""Share an exact local offer across first sign-in, never across signed-in users."""
# pylint: disable=missing-function-docstring,protected-access
import asyncio

import pytest
from restoration_support import SlackHarness, TelegramHarness
from test_auto_suggest_card import _NotEnrolled, _presented, _rendered_labels, _suggestion, _store
from test_desktop_share_card import SESSION, _UnenrolledService, _app, _card, _choose, _pending
from test_setup_prompt import _runtime

from hermes_wisdom_plugin.auto_suggest_card import SHARE
from hermes_wisdom_plugin.errors import WisdomAuthError


def _guest(tmp_path):
    service = _UnenrolledService(tmp_path)
    service.state = 'signed_out'
    service.access = lambda: {'state': service.state, 'can_publish': True}
    service.share_candidate = lambda _: {'content_hash': 'sha-1'}
    account = service.binding

    def binding():
        if service.state != 'ready':
            raise WisdomAuthError('No login', code=service.state)
        return account()

    store = _pending(service)
    service.binding = binding
    store.transition('sugg-0001', 'presented', 'presented', owner={
        'profile_name': 'default', 'local_home': str(tmp_path)})
    return service, _app(service), store


def test_first_login_reopens_only_the_requested_review(tmp_path):
    service, http, store = _guest(tmp_path)
    assert _card(http).json()['state'] == 'pending'
    assert _choose(http, 'continue').status_code >= 400
    assert _choose(http, 'share').json()['state'] == 'connect'
    assert _card(http).json()['state'] == 'connect' and not service.prepared
    assert _card(http, session='other').status_code == 404
    service.state = 'ready'
    assert _card(http).json()['state'] == 'resume_ready' and not service.prepared
    assert _choose(http, 'continue').json()['state'] == 'confirmed'
    assert _card(http).json()['draft_id'] == 'local:draft-1'
    assert _choose(http, 'continue').status_code >= 400
    assert store.get('sugg-0001')['owner'] == service.binding()
    assert service.prepared == ['incident'] and not service.enrolled
    service.account_id = 'other'
    assert _card(http).status_code == 401


@pytest.mark.parametrize('change', ['dismiss', 'source', 'expiry', 'team_disabled', 'unavailable',
                                    'account', 'session', 'never', 'permission'])
def test_stale_connect_does_not_prepare(tmp_path, change):
    service, http, store = _guest(tmp_path)
    assert _choose(http, 'share').json()['state'] == 'connect'
    if change == 'dismiss':
        assert _choose(http, 'dismiss').json()['state'] == 'settled'
    service.state = 'ready'
    session = SESSION
    if change == 'source':
        service.share_candidate = lambda _: {'content_hash': 'sha-2'}
    if change == 'expiry':
        store.transition('sugg-0001', 'connecting', 'connecting', expires_at=1)
    if change == 'never':
        store.set_suppressed('incident', True, source='desktop')
    if change == 'session':
        session = 'other'
    if change == 'permission':
        service.access = lambda: {'state': 'ready', 'can_publish': False}
    if change == 'account':
        assert _card(http).json()['state'] == 'resume_ready'
        service.account_id = 'other'
    if change in ('team_disabled', 'unavailable'):
        service.state = change
        data = _card(http).json()
        assert data['state'] == change and 'Connect' not in repr(data)
        service.state = 'ready'
    assert _choose(http, 'continue', session=session).status_code >= 400
    assert not service.enrolled and not service.prepared


@pytest.mark.parametrize('change', ['edited', 'stopped', 'daily_zero', 'already_shared'])
def test_obsolete_intent_cannot_rearm_on_a_later_reopen(tmp_path, change):
    service, http, _ = _guest(tmp_path)
    assert _choose(http, 'share').json()['state'] == 'connect'
    service.state = 'ready'
    settings = {'stopped': {'auto_suggest': False}, 'daily_zero': {'auto_suggest_daily_limit': 0}}
    service._get_config = settings.get(change, {}).get
    original = service.share_candidate
    if change == 'edited':
        service.share_candidate = lambda _: {'content_hash': 'other'}
    if change == 'already_shared':
        service.share_candidate = lambda _: {'content_hash': 'sha-1', 'shared': True}
    assert _card(http).json()['state'] == 'settled'
    service.share_candidate = original
    service._get_config = {}.get
    assert _choose(http, 'continue').status_code >= 400 and not service.prepared


class Guest(_NotEnrolled):
    """The same Hermes profile before and after the operator signs in."""

    def __init__(self, path):
        super().__init__()
        self.profile = ('default', path)
        self.state = 'signed_out'
        self.source = 'sha-1'
        self._get_config = {}.get

    def access(self):
        return {'state': self.state, 'can_publish': self.state == 'ready'}

    def binding(self):
        if self.state != 'ready':
            raise WisdomAuthError('Sign-in needed', code=self.state)
        return super().binding()

    def share_candidate(self, _):
        return {'content_hash': self.source}

    def suggest(self, name):
        self.enrolled = True
        return super().suggest(name)


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
@pytest.mark.parametrize('change', [
    'ready', 'cancel', 'source', 'team_disabled', 'unavailable', 'stopped', 'dismissed'])
def test_native_return_to_same_message(tmp_path, surface, change):
    async def scenario():
        service = Guest(tmp_path)
        ui = surface(tmp_path, service)
        service.profile = (ui.caller.profile, tmp_path)
        route, suggestion = _suggestion(ui)
        suggestion['owner'] = {'profile_name': ui.caller.profile, 'local_home': str(tmp_path)}
        _presented(ui, route, suggestion)
        identity = ui.runtime.present_auto_suggest(route, 'session-1', suggestion)['review_id']
        await ui.flush()
        message = ui.record(identity)['message_id']
        await ui.click(identity, SHARE)
        assert 'Connect with Nous' in ui.view(identity).to_text()
        assert '/login' in ui.view(identity).to_text()
        assert _rendered_labels(ui, ui.edits[-1]) == ['Back from sign-in', 'Cancel']
        if change == 'cancel':
            await ui.click(identity, 'cancel')
        if change == 'source':
            service.source = 'changed'
        if change == 'stopped':
            service._get_config = {'auto_suggest': False}.get
        if change == 'dismissed':
            _store(tmp_path).dismiss('incident', 'sha-1', source='slash')
        service.state = change if change in {'team_disabled', 'unavailable'} else 'ready'
        await ui.click(identity, 'connect.return')
        assert ui.record(identity)['message_id'] == message
        assert not service.applied and not service.registrations
        if change == 'ready':
            assert 'Review warnings' in ui.view(identity).title
            assert ui.record(identity)['owner'] == service.native_owner()
            assert 'cancel' in [item.action for item in ui.view(identity).actions]
        else:
            assert not service.enrolled
            if change in ('source', 'stopped', 'dismissed'):
                assert 'Nothing was shared' in ui.view(identity).to_text()
                assert not ui.view(identity).actions
            if change == 'team_disabled':
                assert ('Your team does not have Collective Wisdom enabled.'
                        in ui.view(identity).to_text())
                assert '/login' not in ui.view(identity).to_text()
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
def test_native_post_fences_login_even_when_device_is_unchanged(tmp_path, surface):
    async def scenario():
        service = Guest(tmp_path)
        service.state = 'ready'
        service.enrolled = True
        binding = service.binding
        stamp = ['first']
        service.binding = lambda: {**binding(), 'session_key': stamp[0]}
        ui = surface(tmp_path, service)
        ui.runtime.begin_suggest(ui.caller, 'incident')
        stamp[0] = 'next'
        await ui.flush()
        assert not ui.posts and not service.applied
        ui.runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('surface', [SlackHarness, TelegramHarness])
def test_private_slash_preserves_the_named_skill_through_login(tmp_path, surface, monkeypatch):
    async def scenario():
        service = Guest(tmp_path)
        ui = surface(tmp_path, service)
        runtime = _runtime(tmp_path)
        runtime.native.close()
        runtime.native = ui.runtime
        monkeypatch.setattr(runtime, '_service', lambda: service)
        monkeypatch.setattr(runtime, '_close_service', lambda _: None)
        monkeypatch.setattr(ui.runtime, 'consume_request', lambda _: ui.caller)
        assert runtime.slash('share incident') == ''
        await ui.flush()
        [row] = list(ui.runtime.reviews.state._load()['records'].values())
        assert row['operation'] == 'connect' and 'Connect with Nous' in ui.view(row['id']).title
        assert not service.enrolled and not service.applied
        service.state = 'ready'
        await ui.click(row['id'], 'connect.return')
        assert 'Review warnings' in ui.view(row['id']).title and not service.applied
        runtime.close()
    asyncio.run(scenario())
