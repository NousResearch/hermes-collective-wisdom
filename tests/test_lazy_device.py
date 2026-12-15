"""Installation intent, device isolation and exact review through InvocationService."""
# pylint: disable=missing-function-docstring,protected-access,redefined-outer-name
# pylint: disable=unused-import
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from threading import Event

import pytest
from test_portal_access import portal
from test_install_review import Client as Packages, Host
from test_direct_services import Client, Identity
from test_skill_catalog import request
from test_runtime_composition import Gateway
from test_uninstall_review import _installed
from test_contribution_review import reviewer
from hermes_wisdom_plugin.catalog_provider import CatalogProvider
from hermes_wisdom_plugin.direct_services import DirectState
from hermes_wisdom_plugin.errors import WisdomAuthError, WisdomConflict, WisdomValidationError


@pytest.fixture
def device(portal, monkeypatch):
    portal.claims['wisdom_scopes'].append('wisdom:install')
    gateway = Client()
    packages = Packages()
    packages.capability = gateway.capability
    packages.register_identity = gateway.register_identity
    factory = portal.service

    def service():
        value = factory()
        value.client = packages
        return value

    portal.service = service
    portal.gateway = gateway
    portal.packages = packages
    portal.direct = DirectState(service()._state, service().root)
    monkeypatch.setattr('hermes_wisdom_plugin.install_host.InstallationHost', Host)
    return portal


def test_first_install_review_does_not_accept_disclosure_or_install(device):
    service = device.service()
    plan = service.install_plan('skill-1@v1')
    record = device.direct.identity()
    assert record['state'] == 'active' and not record.get('disclosure_accepted_at')
    assert not record.get('disclosure_version')
    key = record['installation_id']
    assert plan['owner'] == service.native_owner()
    assert device.gateway.calls == [('capability', None), ('register', key)]
    assert device.packages.calls[-1][-1]['installation_id'] == key
    assert plan['receipt'] and not service.installed.installations()
    assert not service.installed.pending_operations()
    assert not (service.profile[1] / 'skills' / '_wisdom').exists()
    assert service.status()['disclosure_accepted_at'] is None
    assert device.service().ensure_installation() == plan['owner']
    assert len(device.gateway.calls) == 2


def test_catalog_install_review_is_intent_but_confirm_is_not(device):
    service = device.service()
    provider = CatalogProvider(lambda: nullcontext(service), 'collective-wisdom',
                               Host(service.profile[1]))
    assert not provider.confirm(request(id='skill-1', action='install',
                                        review_token='a'*32, acknowledgements=[]))['ok']
    assert device.direct.identity() is None
    result = provider.review(request(id='skill-1', action='install', version='1'))
    assert result['ok'], result
    assert result['data']['review_token'] and not service.installed.installations()
    assert device.direct.identity()['state'] == 'active'
    device.claims['sid'] = 'another-login'
    other = CatalogProvider(lambda: nullcontext(device.service()), 'collective-wisdom',
                            Host(service.profile[1]))
    replay = other.confirm(request(id='skill-1', action='install',
                                   review_token=result['data']['review_token'],
                                   acknowledgements=[]))
    assert not replay['ok'] and not service.installed.pending_operations()


def test_two_callers_converge_without_holding_aggregate_over_network(device):
    first, second = device.service(), device.service()
    entered, finish = Event(), Event()

    def register(key):
        entered.set()
        assert finish.wait(5)
        return device.gateway.register_identity(key)

    device.packages.register_identity = register
    with ThreadPoolExecutor(2) as workers:
        one = workers.submit(first.ensure_installation)
        assert entered.wait(5)
        two = workers.submit(second.ensure_installation)
        try:
            with device.direct.change() as state:
                assert state['identity']['state'] == 'registering'
        finally:
            finish.set()
        assert one.result() == two.result()
    assert len(device.gateway.calls) == 2


@pytest.mark.parametrize('error', ['lost', 'wrong', 'revoked', 'conflict', 'cancel', 'drift'])
def test_registration_uncertainty_never_rotates_or_auto_retries(device, error):
    attempts = []
    current = [True]

    def register(key):
        attempts.append(key)
        if error == 'lost':
            raise TimeoutError()
        if error in ('revoked', 'conflict'):
            raise WisdomConflict('refused', code='identity_' + error)
        if error == 'cancel':
            current[0] = False
        if error == 'drift':
            device.claims['wisdom_scopes'].remove('wisdom:install')
        return Identity(installation_id='wrong' if error == 'wrong' else key, state='active')

    device.packages.register_identity = register
    with pytest.raises((TimeoutError, WisdomConflict, WisdomValidationError, WisdomAuthError)):
        device.service().ensure_installation(may_apply=lambda: current[0])
    pending = device.direct.identity()
    assert pending['state'] == 'registering' and not pending.get('disclosure_accepted_at')
    assert not device.service().status()['configured']
    assert attempts == [pending['installation_id']]
    if error in ('revoked', 'conflict'):
        with pytest.raises(WisdomConflict):
            device.service().ensure_installation()
        assert attempts == [pending['installation_id']] * 2
    else:
        device.claims['wisdom_scopes'] = ['wisdom:read', 'wisdom:install']
        device.packages.register_identity = device.gateway.register_identity
        assert device.service().ensure_installation()['installation_id'] == attempts[0]


def test_no_permission_no_intent_no_device(device):
    service = device.service()
    with pytest.raises(WisdomAuthError):
        service.suggest('anything')
    with pytest.raises(WisdomAuthError):
        service.ensure_installation(may_apply=lambda: False)
    device.claims['wisdom_scopes'] = ['wisdom:read']
    with pytest.raises(WisdomAuthError):
        service.install_plan('skill-1@v1')
    assert not device.gateway.calls and not device.packages.calls
    assert not service._state.path.exists()


def test_orphan_blocks_new_device(device, tmp_path):
    service = device.service()
    _, store, _, _, _ = _installed(tmp_path / 'prior')
    service.installed.record_install(store.installations()[0])
    with pytest.raises(WisdomConflict):
        service.ensure_installation()
    assert device.direct.identity() is None and not device.gateway.calls


@pytest.mark.parametrize('change', ['sub', 'org_id'])
def test_legacy_and_new_owner_return_to_their_own_device(device, change):
    first = device.service()
    original = first.setup(accept_disclosure=True)
    owner = first.native_owner()
    legacy = device.direct.identity()
    assert original['disclosure_accepted_at'] and first.ensure_installation() == owner
    before = device.claims[change]
    key = 'user_id' if change == 'sub' else change
    device.provider[key] = device.claims[change] = 'other'
    with pytest.raises(WisdomAuthError):
        first.ensure_installation()
    second = device.service()
    assert not second.status().get('installation_id')
    another = second.ensure_installation()
    assert another['installation_id'] != owner['installation_id']
    assert not second.status().get('disclosure_accepted_at')
    device.provider[key] = device.claims[change] = before
    returning = device.service()
    assert returning.discovery_owner() == owner
    assert returning.ensure_installation() == owner
    assert returning.status()['disclosure_accepted_at'] == legacy['disclosure_accepted_at']
    assert len(device.gateway.calls) == 4


@pytest.mark.parametrize('state', ['revoked', 'broken', 'registering'])
def test_old_intent_or_revocation_is_not_a_blank_profile(device, state):
    service = device.service()
    old = service.setup(accept_disclosure=True)
    identity = {**device.direct.identity(), 'state': state}
    device.direct.set_identity(identity)
    device.gateway.calls.clear()
    if state == 'registering':
        assert service.ensure_installation()['installation_id'] == old['installation_id']
        assert device.gateway.calls[-1] == ('register', old['installation_id'])
        assert service.status()['disclosure_accepted_at'] == old['disclosure_accepted_at']
    else:
        with pytest.raises(WisdomConflict):
            service.ensure_installation()
        assert not device.gateway.calls and device.direct.identity() == identity


def test_publish_only_draft_uses_local_reservation_until_install_intent(device, monkeypatch):
    service = device.service()
    prepared, _, _ = reviewer(service.profile[1])
    monkeypatch.setattr('hermes_wisdom_plugin.install_host.InstallationHost',
                        lambda _: prepared.host)
    device.claims['wisdom_scopes'] = ['wisdom:read', 'wisdom:publish']
    assert service.share_status('reviewed-skill') is None
    assert device.direct.identity() is None
    draft = service.suggest('reviewed-skill', allow_model_review=False)
    assert service.prepared_drafts() and not device.gateway.calls
    assert not device.direct.identity().get('disclosure_accepted_at')
    assert not device.direct.read()['publications']
    owner = device.direct.draft(draft['draft_id'])['owner']
    assert service.native_owner() == owner
    assert service.list_installations() == []
    device.claims['wisdom_scopes'] = ['wisdom:read', 'wisdom:install']
    with pytest.raises(WisdomAuthError):
        service.prepared_inspect(draft['draft_id'])
    assert service.ensure_installation() == owner
    assert device.gateway.calls[-1] == ('register', owner['installation_id'])
    device.claims['wisdom_scopes'].append('wisdom:publish')
    assert service.prepared_inspect(draft['draft_id'])['draft_id'] == draft['draft_id']


def test_unstarted_install_receipt_is_not_authority_after_relogin(device):
    service = device.service()
    plan = service.install_plan('skill-1@v1')
    device.claims['sid'] = 'another-login'
    with pytest.raises(WisdomAuthError):
        device.service().native_install_inspect(plan['receipt'])


def test_publication_review_cannot_cross_login_or_team(device, monkeypatch):
    service = device.service()
    prepared, _, _ = reviewer(service.profile[1])
    monkeypatch.setattr('hermes_wisdom_plugin.install_host.InstallationHost',
                        lambda _: prepared.host)
    device.claims['wisdom_scopes'] = ['wisdom:read', 'wisdom:publish']
    gateway = Gateway(service.binding(), mode='open')
    service.client = gateway
    draft = service.suggest('reviewed-skill', allow_model_review=False)
    draft_id = draft['draft_id']
    review = service.publication_review(draft_id)
    assert not gateway.state.calls and not device.gateway.calls
    device.claims['sid'] = 'new-login'
    other = device.service()
    other.client = gateway
    with pytest.raises(WisdomAuthError):
        other.publication_preflight(review['receipt'])
    assert other.resolve_local_draft('reviewed-skill') == draft_id
    assert not other.draft_publication(draft_id)
    assert other.prepared_review(draft_id)['draft_id'] == draft_id
    device.provider['org_id'] = device.claims['org_id'] = 'other-org'
    foreign = device.service()
    foreign.ensure_publication()
    assert not foreign.prepared_drafts()
    with pytest.raises(WisdomAuthError):
        foreign.prepared_inspect(draft_id)
    assert not gateway.state.calls and not device.gateway.calls


def test_orphan_draft_cannot_be_adopted(device):
    device.direct.save_draft({'id': 'private', 'owner': {'account_id': 'former'}})
    with pytest.raises(WisdomConflict):
        device.service().ensure_installation()
    assert not device.gateway.calls


def test_candidate_publication_is_not_shared_between_accounts(device):
    device.claims['wisdom_scopes'].append('wisdom:publish')
    current = device.service()
    owner = current.ensure_installation()
    row = {'owner': owner, 'candidate_assessment_id': 'candidate', 'id': 'private'}
    with device.direct.change() as state:
        state['publications']['private'] = row
    assert current.publication_for_candidate('candidate') == row
    device.provider['org_id'] = device.claims['org_id'] = 'another'
    other = device.service()
    other.ensure_installation()
    assert other.publication_for_candidate('candidate') is None


def test_parked_identity_cannot_use_another_notice_checkpoint(device):
    device.service().ensure_installation()
    before = device.claims['sub']
    device.provider['user_id'] = device.claims['sub'] = 'another'
    device.service().ensure_installation()
    with device.direct.change() as state:
        state['notices']['cursor'] = 'private'
    device.provider['user_id'] = device.claims['sub'] = before
    reads = []
    device.packages.feed = lambda *a, **k: reads.append((a, k))
    assert not device.service().end_turn_notices(None)['offered']
    assert not reads


def test_other_portal_cannot_use_current_device_or_private_status(device):
    service = device.service()
    owner = service.ensure_installation()
    device.provider['portal_base_url'] = 'https://another.invalid'
    other = device.service()
    with pytest.raises(WisdomAuthError):
        other.ensure_installation()
    with pytest.raises(WisdomAuthError):
        other.status()
    assert device.gateway.calls[-1] == ('register', owner['installation_id'])


def test_scope_revocation_during_registration_never_activates(device):
    def register(key):
        device.provider['user_id'] = device.claims['sub'] = 'other'
        return Identity(installation_id=key, state='active')

    device.packages.register_identity = register
    with pytest.raises(WisdomAuthError):
        device.service().ensure_installation()
    assert device.direct.identity()['state'] == 'registering'
    assert not device.service().status().get('installation_id')


def test_unfiltered_inventory_does_not_hide_foreign_installs(device, tmp_path):
    service = device.service()
    service.ensure_installation()
    _, store, _, _, _ = _installed(tmp_path / 'prior')
    service.installed.record_install(store.installations()[0])
    provider = CatalogProvider(lambda: nullcontext(service), 'collective-wisdom',
                               Host(service.profile[1]))
    assert not provider.installed(request())['ok']


def test_no_install_permission_does_not_lose_discovery_when_device_exists(device):
    service = device.service()
    service.ensure_installation()
    device.claims['wisdom_scopes'] = ['wisdom:read']
    provider = CatalogProvider(lambda: nullcontext(service), 'collective-wisdom',
                               Host(service.profile[1]))
    service.skill_detail = lambda _: {'skill': {'id': 'skill-1', 'slug': 'skill-one'},
                                      'installation_status': {'state': 'not_installed'}}
    result = provider.inspect(request(id='skill-1', version='1'))
    assert result['ok'] and not result['data']['preview_complete']
    assert not device.packages.calls


def test_legacy_registration_without_portal_stamp_keeps_exact_owner(device):
    service = device.service()
    original = service.setup(accept_disclosure=True)
    with device.direct.change() as state:
        state['identity'].pop('portal_base_url', None)
    before = device.direct.read()
    assert service.discovery_owner()['installation_id'] == original['installation_id']
    assert device.direct.read() == before
    assert service.ensure_installation()['installation_id'] == original['installation_id']
    assert device.direct.identity()['portal_base_url'] == device.provider['portal_base_url']
    assert len(device.gateway.calls) == 2


def test_scripted_setup_does_not_accept_truthy_non_boolean_or_infer_consent(device):
    service = device.service()
    with pytest.raises(WisdomValidationError):
        service.setup(accept_disclosure='yes')
    assert not device.gateway.calls and not device.direct.identity()
    owner = service.ensure_installation()
    before = device.direct.identity()
    assert not before.get('disclosure_accepted_at') and 'disclosure_version' not in before
    explicit = service.setup(accept_disclosure=True)
    assert explicit['disclosure_accepted_at'] and service.native_owner() == owner
    assert len(device.gateway.calls) == 2


def test_orphan_pending_journal_refuses_inventory_and_registration(device):
    service = device.service()
    snapshot = service.installed._read()
    snapshot['operations']['p'] = {'status': 'pending', 'created_at': 1,
                                    'payload': {'owner': {'account_id': 'former'}}}
    service._state.set('installed-core', snapshot)
    with pytest.raises(WisdomAuthError):
        service.inventory_owner()
    with pytest.raises(WisdomConflict):
        service.ensure_installation()
    assert not device.gateway.calls and not device.direct.identity()


def test_gateway_lost_reply_survives_account_switch(device):
    def lost(_):
        raise TimeoutError()

    device.packages.register_identity = lost
    with pytest.raises(TimeoutError):
        device.service().ensure_installation()
    reserved = device.direct.identity()['installation_id']
    device.packages.register_identity = device.gateway.register_identity
    before = device.claims['org_id']
    device.provider['org_id'] = device.claims['org_id'] = 'away'
    assert device.service().ensure_installation()['installation_id'] != reserved
    device.provider['org_id'] = device.claims['org_id'] = before
    assert device.service().ensure_installation()['installation_id'] == reserved
    assert device.gateway.calls[-1] == ('register', reserved)
