"""Slim catalog seam: native receipts, skill-local markers and local adoption."""
# pylint: disable=missing-function-docstring,import-outside-toplevel,protected-access
from contextlib import contextmanager
from types import SimpleNamespace
import json
import time

from installed_test_support import installed_store
from test_install_review import Client, Host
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
