"""Slim catalog seam: native receipts, skill-local markers and local adoption."""
# pylint: disable=missing-function-docstring,import-outside-toplevel,protected-access
# pylint: disable=missing-class-docstring,redefined-outer-name,too-many-locals
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import json
import time

import pytest

from installed_test_support import installed_store
from test_install_review import Client, Host
from test_update_execution import executor as update_executor  # pylint: disable=unused-import
from hermes_wisdom_plugin.install_receipts import InstallReceipts
from hermes_wisdom_plugin.install_review import InstallReviewer
from hermes_wisdom_plugin.install_execution import InstallExecutor
from hermes_wisdom_plugin.catalog_provider import CatalogProvider


def fixture(tmp_path):
    owner = {'profile_name': 'default', 'profile_home': str(tmp_path), 'account_id': 'account-1',
             'organization_id': 'org-1', 'base_url': 'https://gateway.example',
             'installation_id': 'install-1'}
    store = installed_store(tmp_path / 'state')
    client, host = Client(), Host(tmp_path)
    receipts = InstallReceipts(store, lambda: owner)
    reviewer = InstallReviewer(client, store, receipts, host, lambda: owner)
    executor = InstallExecutor(client, store, receipts, reviewer, host, lambda: owner)
    service = SimpleNamespace(installed=store, native_owner=lambda: owner,
        _installation_services=lambda: (reviewer, executor))
    @contextmanager
    def services():
        yield service
    client.record_install = lambda **_kw: SimpleNamespace(effective_update_mode='MANUAL')
    return CatalogProvider(services, 'collective-wisdom', host), service, executor, host


def request(**kwargs):
    context = {'profile_key': 'profile_fixture_01', 'plugin_key': 'collective-wisdom',
               'request_id': 'request_fixture_01', 'deadline_ms': int(time.time() * 1000) + 60000}
    return {'context': context, **kwargs}


def test_catalog_confirm_uses_native_receipt_without_core_admission(tmp_path):
    provider, service, _executor, _host = fixture(tmp_path)
    reviewed = provider.review(request(action='install', id='skill-1', version='1'))
    assert reviewed['ok'], reviewed
    plan = reviewed['data']
    result = provider.confirm(request(action='install', id='skill-1',
        review_token=plan['review_token'], acknowledgements=[]))
    assert result['ok'], result
    assert result['data']['outcome'] == 'installed'
    row = service.installed.installation('skill-1')
    marker = tmp_path / 'skills' / plan['target_relative_path'] / '.hermes-catalog.json'
    assert json.loads(marker.read_text())['identifier'] == plan['identifier']
    replay = provider.confirm(request(action='install', id='skill-1',
        review_token=plan['review_token'], acknowledgements=[]))
    assert replay == result
    assert row == service.installed.installation('skill-1')


def test_native_adoption_is_local_and_marker_does_not_change_integrity(tmp_path):
    from test_uninstall_review import _installed
    from hermes_wisdom_plugin.catalog_provenance import adopt
    from hermes_wisdom_plugin.package_application import tree_hashes
    _executor, store, _client, _owner, target = _installed(tmp_path)
    before = tree_hashes(target)
    adopt(store, _executor.host, 'collective-wisdom')
    first = (target / '.hermes-catalog.json').read_bytes()
    adopt(store, _executor.host, 'collective-wisdom')
    assert (target / '.hermes-catalog.json').read_bytes() == first
    assert tree_hashes(target) == before
    assert json.loads(first)['plugin_id'] == 'collective-wisdom'


def test_adoption_marks_an_edited_tree_whose_record_is_active(tmp_path):
    """Edited team skills stay managed, so re-enable gives them the same marker protection."""
    from test_uninstall_review import _installed
    from hermes_wisdom_plugin.catalog_provenance import adopt
    from hermes_wisdom_plugin.package_application import tree_hashes
    _executor, store, _client, _owner, target = _installed(tmp_path)
    edited = b'# refined locally while the plugin was disabled\n'
    target.joinpath('SKILL.md').write_bytes(edited)
    assert tree_hashes(target) != store.installation('skill-1')['baseline']
    adopt(store, _executor.host, 'collective-wisdom')
    marker = json.loads((target / '.hermes-catalog.json').read_text())
    assert marker['plugin_id'] == 'collective-wisdom'
    assert marker['identifier'].endswith(':skill-1') and marker['local_edits'] == 'allow'
    assert target.joinpath('SKILL.md').read_bytes() == edited
    # An inactive record is still never claimed, edited or not.
    store.deactivate_install('skill-1')
    (target / '.hermes-catalog.json').unlink()
    adopt(store, _executor.host, 'collective-wisdom')
    assert not (target / '.hermes-catalog.json').exists()


def test_pending_review_reuses_native_receipt(tmp_path):
    provider, service, executor, _host = fixture(tmp_path)
    def unavailable(**_kwargs):
        raise ConnectionError('offline')
    executor.client.record_install = unavailable
    executor.client.installations = lambda _installation: []
    first = provider.review(request(action='install', id='skill-1', version='1'))['data']
    pending = provider.confirm(request(action='install', id='skill-1',
        review_token=first['review_token'], acknowledgements=[]))
    assert pending['ok'] and pending['data']['state'] == 'pending', pending
    receipt = provider.record(service, first['review_token'])['native_receipt_id']
    next_review = provider.review(request(action='install', id='skill-1', version='1'))
    assert next_review['ok'], next_review
    next_token = next_review['data']['review_token']
    next_receipt = provider.record(service, next_token)['native_receipt_id']
    assert next_receipt == receipt
    assert len(service.installed.pending_operations()) == 1


def test_share_source_excludes_installer_marker(tmp_path):
    from hermes_wisdom_plugin.package import read_validated_source_files, source_fingerprint
    target = tmp_path / 'source'
    target.mkdir()
    (target / 'SKILL.md').write_text('---\nname: example\ndescription: Example\n---\nExample')
    before = source_fingerprint(target)
    (target / '.hermes-catalog.json').write_text('{"private":"provenance"}')
    files = read_validated_source_files(target)
    assert [row[0] for row in files] == ['SKILL.md']
    assert source_fingerprint(target) == before


def test_pending_confirmation_keeps_exact_acknowledgements(tmp_path):
    provider, service, executor, host = fixture(tmp_path)
    host.scan_allowed = False
    def unavailable(**_kwargs):
        raise ConnectionError('offline')
    executor.client.record_install = unavailable
    review = provider.review(request(action='install', id='skill-1', version='1'))['data']
    required = review['acknowledgements_required']
    assert required
    first = provider.confirm(request(action='install', id='skill-1',
        review_token=review['review_token'], acknowledgements=required))
    assert first['ok'] and first['data']['state'] == 'pending', first
    result = provider.confirm(request(action='install', id='skill-1',
        review_token=review['review_token'], acknowledgements=[]))
    assert not result['ok'], result
    assert result['error']['code'] == 'acknowledgement_required'
    assert len(service.installed.pending_operations()) == 1


def test_catalog_gateway_refusal_keeps_published_files(tmp_path):
    from hermes_wisdom_plugin.errors import WisdomConflict
    provider, service, executor, _host = fixture(tmp_path)
    def refused(**_kwargs):
        raise WisdomConflict('refused', status=409)
    executor.client.record_install = refused
    review = provider.review(request(action='install', id='skill-1', version='1'))['data']
    result = provider.confirm(request(action='install', id='skill-1',
        review_token=review['review_token'], acknowledgements=[]))
    assert result['ok'], result
    assert result['data']['state'] == 'failed'
    target = tmp_path / 'skills' / review['target_relative_path']
    assert (target / 'SKILL.md').is_file()
    assert (target / '.hermes-catalog.json').is_file()
    assert not service.installed.pending_operations()


def test_catalog_deadline_bounds_real_slow_http_client():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from hermes_wisdom_plugin.catalog_deadline import deadline_scope
    entered, release = threading.Event(), threading.Event()
    class Handler(BaseHTTPRequestHandler):
        """Hold the response past the catalog deadline."""
        def log_message(self, *_args):
            pass
        def do_GET(self):  # pylint: disable=invalid-name
            entered.set()
            release.wait(5)
            try:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{}')
            except OSError:
                pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        start = time.monotonic()
        with deadline_scope(int(time.time()*1000)+100):
            from hermes_wisdom_plugin.client import WisdomClient
            from test_client import _credentials
            from hermes_wisdom_plugin.errors import WisdomUnavailable
            url = f'http://127.0.0.1:{server.server_port}'
            client = WisdomClient(lambda: _credentials(base_url=url), 'org-1')
            try:
                client._request('capabilities', model=None, sync_root=True, package_io=True)
                assert False, 'slow response exceeded deadline without timeout'
            except WisdomUnavailable:
                pass
            finally:
                client.close()
        assert entered.is_set()
        assert time.monotonic() - start < 2
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(2)


MARKER = '.hermes-catalog.json'


def _uninstall_provider(tmp_path):
    from test_uninstall_review import _installed
    executor, store, client, owner, target = _installed(tmp_path)
    service = SimpleNamespace(installed=store, native_owner=lambda: dict(owner),
                              _installation_services=lambda: (None, executor))

    @contextmanager
    def services():
        yield service
    provider = CatalogProvider(services, 'collective-wisdom', executor.host)
    return provider, executor, store, client, target


def _confirm(provider, review, action='install'):
    return provider.confirm(request(action=action, id='skill-1',
                                    review_token=review['review_token'], acknowledgements=[]))


@pytest.mark.parametrize('configured,expected', [
    (None, 'allow'), ('allow', 'allow'), ('refuse', 'refuse')])
def test_marker_records_plugin_local_edit_setting(tmp_path, configured, expected):
    provider, _service, _executor, _host = fixture(tmp_path)
    settings = {} if configured is None else {'catalog.local_edits': configured}
    provider.get_config = lambda key, default=None: settings.get(key, default)
    review = provider.review(request(action='install', id='skill-1', version='1'))['data']
    assert _confirm(provider, review)['data']['outcome'] == 'installed'
    marker = tmp_path / 'skills' / review['target_relative_path'] / MARKER
    assert json.loads(marker.read_text())['local_edits'] == expected


def test_marker_publication_is_atomic_and_durable(tmp_path, monkeypatch):
    import os
    import stat
    from hermes_wisdom_plugin.catalog_provenance import write_marker
    target = tmp_path / 'skill'
    target.mkdir()
    events = []
    fsync, replace = os.fsync, os.replace

    def record_fsync(descriptor):
        events.append(('fsync', stat.S_ISDIR(os.fstat(descriptor).st_mode)))
        fsync(descriptor)

    def record_replace(source, destination):
        events.append(('replace', Path(destination).name))
        replace(source, destination)
    monkeypatch.setattr(os, 'fsync', record_fsync)
    monkeypatch.setattr(os, 'replace', record_replace)
    write_marker(target, 'collective-wisdom', 'skill-1', 'refuse')
    published = events.index(('replace', MARKER))
    assert ('fsync', False) in events[:published]
    assert ('fsync', True) in events[published:]
    assert json.loads((target / MARKER).read_text())['local_edits'] == 'refuse'
    assert sorted(path.name for path in tmp_path.rglob('*')) == sorted(['skill', MARKER])

    def interrupted(_source, _destination):
        raise OSError('power lost')
    monkeypatch.setattr(os, 'replace', interrupted)
    with pytest.raises(OSError):
        write_marker(target, 'collective-wisdom', 'skill-1', 'allow')
    assert json.loads((target / MARKER).read_text())['local_edits'] == 'refuse'
    assert sorted(path.name for path in tmp_path.rglob('*')) == sorted(['skill', MARKER])


def test_adoption_repairs_corrupt_and_changed_policy_markers(tmp_path):
    from test_uninstall_review import _installed
    from hermes_wisdom_plugin.catalog_provenance import adopt
    from hermes_wisdom_plugin.package_application import tree_hashes
    executor, store, _client, _owner, target = _installed(tmp_path)
    before = tree_hashes(target)
    (target / MARKER).write_text('{unreadable')
    adopt(store, executor.host, 'collective-wisdom')
    repaired = json.loads((target / MARKER).read_text())
    assert repaired['plugin_id'] == 'collective-wisdom' and repaired['local_edits'] == 'allow'
    adopt(store, executor.host, 'collective-wisdom', 'refuse')
    assert json.loads((target / MARKER).read_text())['local_edits'] == 'refuse'
    assert tree_hashes(target) == before


def test_preserved_unmanaged_copy_is_published_without_marker(update_executor, monkeypatch):
    from contextlib import nullcontext
    from test_update_execution import _hash
    from hermes_wisdom_plugin import update_execution
    from hermes_wisdom_plugin.catalog_provenance import write_marker
    value, _store, _client, receipts, plan, target, _owner = update_executor
    write_marker(target, 'collective-wisdom', 'skill-1')
    edited = b'# local edits\n'
    target.joinpath('SKILL.md').write_bytes(edited)
    destination = value.host.skills_root / 'managed-skill-local-before-v2-fixed'
    payload = {key: val for key, val in plan.items()
               if key not in {'receipt', 'operation', 'owner', 'created_at', 'expires_at'}}
    reviewed = receipts.create({
        **payload, 'local_snapshot': {'SKILL.md': _hash(edited)}, 'modified': True,
        'preservation': {'action': 'preserve_unmanaged_copy', 'destination': str(destination)},
    })
    held, published = [], []
    replace = update_execution._durable_replace

    @contextmanager
    def lock(_host):
        held.append(True)
        with nullcontext():
            yield
        held.pop()

    def record(source, target_path):
        if target_path == destination:
            published.append(bool(held))
        replace(source, target_path)
    monkeypatch.setattr(update_execution, 'marker_lock', lock)
    monkeypatch.setattr(update_execution, '_durable_replace', record)
    value.marker_plugin = 'collective-wisdom'
    assert value.apply(reviewed['receipt'])['updated'] is True
    assert destination.joinpath('SKILL.md').read_bytes() == edited
    assert not destination.joinpath(MARKER).exists()
    assert target.joinpath(MARKER).is_file()
    assert published == [True]


def test_legacy_native_pending_uninstall_resumes_through_review(tmp_path):
    provider, executor, store, client, target = _uninstall_provider(tmp_path)
    client.deactivate_error = ConnectionError('offline')
    assert executor.uninstall('skill-1').get('uninstalled') is not True
    assert not target.exists() and len(store.pending_operations()) == 1
    reviewed = provider.review(request(action='uninstall', id='skill-1'))
    assert reviewed['ok'], reviewed
    review = reviewed['data']
    assert review['files'] and {row['change'] for row in review['files']} == {'remove'}
    client.deactivate_error = None
    result = _confirm(provider, review, 'uninstall')
    assert result['ok'] and result['data']['outcome'] == 'uninstalled', result
    assert not store.pending_operations()
    assert len(store._read()['operations']) == 1


def test_catalog_uninstall_gateway_refusal_is_terminal(tmp_path):
    from hermes_wisdom_plugin.errors import WisdomConflict
    provider, _executor, store, client, _target = _uninstall_provider(tmp_path)
    client.deactivate_error = WisdomConflict('refused', status=409)
    review = provider.review(request(action='uninstall', id='skill-1'))['data']
    result = _confirm(provider, review, 'uninstall')
    assert result['ok'], result
    assert (result['data']['state'], result['data']['outcome']) == ('failed', 'refused')
    assert not store.pending_operations()
    assert _confirm(provider, review, 'uninstall') == result
    assert len(client.deactivate_calls) == 1


def test_native_uninstall_gateway_refusal_is_unchanged(tmp_path):
    from hermes_wisdom_plugin.errors import WisdomConflict
    _provider, executor, store, client, _target = _uninstall_provider(tmp_path)
    client.deactivate_error = WisdomConflict('refused', status=409)
    with pytest.raises(WisdomConflict):
        executor.uninstall('skill-1')
    assert len(store.pending_operations()) == 1


def test_unexpected_confirm_error_after_journal_reports_unknown(tmp_path, monkeypatch):
    provider, service, executor, _host = fixture(tmp_path)
    review = provider.review(request(action='install', id='skill-1', version='1'))['data']

    def broken(*_args, **_kwargs):
        raise RuntimeError('disk failure')
    monkeypatch.setattr(executor.reviewer, 'verify', broken)
    early = _confirm(provider, review)
    assert early['error']['code'] == 'provider_error', early
    assert not service.installed.pending_operations()
    monkeypatch.undo()
    monkeypatch.setattr(service.installed, 'record_install', broken)
    late = _confirm(provider, review)
    assert late['error']['code'] == 'outcome_unknown', late
    assert len(service.installed.pending_operations()) == 1


def test_dashboard_service_follows_catalog_registrar_and_grant(tmp_path, monkeypatch):
    import importlib.util
    import sys
    granted = []

    class Context:
        def __init__(self, *_args, **_kwargs):
            self.state = SimpleNamespace(data_dir=tmp_path)

        def get_config(self, _key, default=None):
            return default

        def set_config(self, _key, _value):
            return None

        def register_skill_catalog(self, _provider):
            return None

        def has_capability(self, name):
            return name in granted
    stubs = {
        'hermes_cli': SimpleNamespace(__path__=[]),
        'hermes_cli.config': SimpleNamespace(load_config=dict),
        'hermes_cli.plugins': SimpleNamespace(PluginContext=Context),
        'hermes_cli.plugins_manifest': SimpleNamespace(PluginManifest=lambda **_kw: None),
        'hermes_cli.web_server_profiles': SimpleNamespace(_config_profile_scope=None),
    }
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location('cw_dashboard_probe',
                                                  root / 'dashboard/plugin_api.py')
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        monkeypatch.setattr(module, 'current_profile', lambda: ('default', tmp_path))
        assert module._service().catalog_enabled is False
        granted.append('skills.catalog')
        assert module._service().catalog_enabled is True
        del Context.register_skill_catalog
        assert module._service().catalog_enabled is False
    finally:
        for name in [key for key in sys.modules if key.startswith('cw_dashboard_probe')]:
            sys.modules.pop(name)


def test_slash_worker_service_keeps_runtime_catalog_flag(tmp_path, monkeypatch):
    import sys
    import threading
    from installed_test_support import JsonState
    from hermes_wisdom_plugin import runtime as runtime_module
    runtime = runtime_module.CommandRuntime(
        tmp_path, ('fixture', tmp_path), state=JsonState(tmp_path),
        llm=None, spawn_task=lambda *_args, **_kwargs: None)
    runtime.catalog_enabled = True
    captured = {}

    class Child:
        returncode = 0

        def communicate(self, payload=None, timeout=None):
            del timeout
            if payload is not None:
                captured['request'] = json.loads(payload)
            return json.dumps('rendered'), ''

        @staticmethod
        def poll():
            return 0
    monkeypatch.setattr(runtime_module.subprocess, 'Popen', lambda *_a, **_kw: Child())
    try:
        runtime._run_worker(('list', []), {'account_id': 'owner'}, threading.Event())
    finally:
        runtime.native.close()
    seen = []

    class Service:
        def __init__(self, *_args, **_kwargs):
            self.catalog_enabled = False

        def binding(self):
            seen.append(self.catalog_enabled)

        def close(self):
            return None
    monkeypatch.setitem(sys.modules, 'hermes_cli.plugins_state',
                        SimpleNamespace(PluginState=lambda _name: None))
    monkeypatch.setattr(runtime_module, 'InvocationService', Service)
    runtime_module.worker_main(captured['request'])
    assert seen == [True]


def test_catalog_deadline_stops_host_scan_cooperatively(tmp_path, monkeypatch):
    from hermes_wisdom_plugin.catalog_deadline import deadline_scope
    from hermes_wisdom_plugin.errors import WisdomUnavailable
    from hermes_wisdom_plugin.install_host import InstallationHost
    host = InstallationHost(tmp_path)
    scanned = []

    def scan_skill(_directory, source):
        scanned.append(source)
        time.sleep(0.08)
        return SimpleNamespace(verdict='safe', findings=[])
    guard = SimpleNamespace(scan_skill=scan_skill,
                            should_allow_install=lambda *_a, **_k: (True, ''))
    constants = SimpleNamespace(get_hermes_home=lambda: tmp_path)
    monkeypatch.setattr(host, '_module', lambda name: guard if name == 'tools.skills_guard'
                        else constants)
    assert host.scan(tmp_path)['allowed'] is True
    with deadline_scope(int(time.time() * 1000) + 40):
        with pytest.raises(WisdomUnavailable):
            host.scan(tmp_path)
        assert scanned == ['community', 'community']
        with pytest.raises(WisdomUnavailable):
            host.scan(tmp_path)
    assert len(scanned) == 2


def test_catalog_deadline_stops_discovery_paging(monkeypatch):
    from hermes_wisdom_plugin.catalog_deadline import deadline_scope
    from hermes_wisdom_plugin.discovery import Discovery
    from hermes_wisdom_plugin.errors import WisdomUnavailable
    del monkeypatch
    calls = []

    def list_skills(cursor=None, **_page_options):
        calls.append(cursor)
        time.sleep(0.08)
        return SimpleNamespace(skills=[], next_cursor=f'page-{len(calls)}')
    client = SimpleNamespace(list_skills=list_skills, skill=None, version=None)
    client.skill = client.version = lambda *_a, **_k: None
    discovery = Discovery(client, lambda: None, 'https://portal.example', 'org-1')
    with deadline_scope(int(time.time() * 1000) + 40):
        with pytest.raises(WisdomUnavailable):
            discovery.search_skills('x')
    assert calls == [None]


def test_catalog_deadline_skips_late_account_refresh(monkeypatch):
    import test_account
    from hermes_wisdom_plugin.account import HermesAccountAdapter
    from hermes_wisdom_plugin.catalog_deadline import deadline_scope
    from hermes_wisdom_plugin.errors import WisdomUnavailable
    calls, clock = [], [test_account.NOW]
    state = {**test_account._provider_state('expired-token'), 'refresh_token': 'private-refresh'}
    modules = test_account._host_modules(state, test_account._pool_status(), calls)
    setattr(modules['hermes_cli.auth_constants'], '_decode_jwt_claims', lambda _token: {
        'sub': 'provider-user', 'org_id': 'provider-org', 'exp': test_account.NOW - 1,
        'nbf': 0, 'wisdom_scopes': ['wisdom:read']})
    modules['hermes_cli.auth'].resolve_nous_runtime_credentials = lambda: calls.append('refresh')
    monkeypatch.setattr('hermes_wisdom_plugin.account.import_module', lambda name: modules[name])
    monkeypatch.setattr('hermes_wisdom_plugin.account.time.time', lambda: clock[0])
    with deadline_scope(int(test_account.NOW * 1000) + 1000):
        clock[0] += 2
        with pytest.raises(WisdomUnavailable):
            HermesAccountAdapter.current(_clock=lambda: clock[0])
    assert 'refresh' not in calls
