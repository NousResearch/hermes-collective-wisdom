"""Access-aware CLI and slash dispatch, before any worker, device or private data."""
# pylint: disable=missing-function-docstring
import argparse
import asyncio
import inspect
import json
from types import SimpleNamespace

import pytest
from installed_test_support import JsonState

from hermes_wisdom_plugin.commands import build_parser, run_cli, command_access
from hermes_wisdom_plugin.direct_services import DirectState
from hermes_wisdom_plugin.native_context import NativeInvocation
from hermes_wisdom_plugin.runtime import CommandRuntime, InvocationService


def _args(*argv):
    parser = argparse.ArgumentParser(prog="hermes wisdom")
    build_parser(parser)
    return parser.parse_args(list(argv))


def _native_invocation(platform):
    return NativeInvocation(
        platform=platform, profile="default", chat_type="private",
        chat_id="D1" if platform == "slack" else "123", actor_id="native-user",
        actor_name="Alex", thread_id="", scope_id="W1" if platform == "slack" else "",
        message_id="command-1", session_key=f"{platform}:private", adapter=object(),
    )


def _runtime(tmp_path):
    return CommandRuntime(
        tmp_path, ("default", tmp_path), state=JsonState(tmp_path), llm=None,
        spawn_task=lambda coroutine, **_kwargs: coroutine.close(),
    )


def _resolve(value):
    return asyncio.run(value) if inspect.isawaitable(value) else value


@pytest.mark.parametrize('state,copy', [
    ('team_disabled', 'Your team does not have Collective Wisdom enabled.'),
    ('signed_out', 'Connect with Nous'), ('unavailable', 'temporarily unavailable')])
@pytest.mark.parametrize('argv', [('share', 'local-skill'), ('browse',), ('show', 'skill'),
                                  ('install', 'skill'), ('installed',), ('update', 'skill'),
                                  ('publication', 'status', 'op')])
def test_commands_explain_access_before_any_service_call(argv, state, copy, capsys):
    service = SimpleNamespace(access=lambda: {'state': state})
    assert run_cli(_args(*argv), service) == 6
    captured = capsys.readouterr()
    assert copy in captured.err and not captured.out
    assert run_cli(_args(*argv, '--json'), service) == 6
    envelope = json.loads(capsys.readouterr().out)
    assert envelope == {'ok': False, 'error': captured.err.strip().removeprefix('Error: '),
                        'code': state, 'category': 6}


@pytest.mark.parametrize('command', [
    'setup', 'status', 'help', 'top', 'share-suggest', 'suggestions'])
def test_local_commands_not_redirected(command):
    assert command_access(command, object()) == 'ready'


def test_setup_pending_reads_local_enrollment_without_credentials(tmp_path, monkeypatch):
    service = InvocationService(tmp_path, ("default", tmp_path), state=JsonState(tmp_path))

    def no_account(*_args, **_kwargs):
        raise AssertionError("setup_pending must not touch the account")

    monkeypatch.setattr(InvocationService, "check_owner", no_account)
    assert service.setup_pending() is True
    assert not (tmp_path / "state.json").exists()
    DirectState(JsonState(tmp_path), tmp_path).set_identity({"state": "active"})
    assert service.setup_pending() is False


@pytest.mark.parametrize('platform', ['telegram', 'slack', None])
@pytest.mark.parametrize('raw', ['browse', 'show skill', 'install skill', 'share local-skill'])
@pytest.mark.parametrize('state', ['team_disabled', 'signed_out', 'unavailable'])
def test_slash_access_precedes_dispatch(tmp_path, monkeypatch, raw, platform, state):
    runtime = _runtime(tmp_path)
    invocation = _native_invocation(platform) if platform else None
    monkeypatch.setattr(runtime.native, 'consume_request', lambda _raw: invocation)
    monkeypatch.setattr(InvocationService, 'access', lambda _: {'state': state})
    monkeypatch.setattr(runtime, '_slash', lambda *_: pytest.fail('must not start worker'))
    try:
        output = _resolve(runtime.slash(raw))
        if state == 'team_disabled':
            assert output == 'Your team does not have Collective Wisdom enabled.'
        elif state == 'signed_out':
            assert 'Connect with Nous' in output and '/login' in output
        else:
            assert 'unavailable' in output and '/login' not in output
    finally:
        runtime.close()


@pytest.mark.parametrize('platform', ['telegram', 'slack'])
def test_private_share_reaches_review_without_device(tmp_path, monkeypatch, platform):
    runtime = _runtime(tmp_path)
    invocation = _native_invocation(platform)
    monkeypatch.setattr(runtime.native, 'consume_request', lambda _raw: invocation)
    monkeypatch.setattr(InvocationService, 'access', lambda _: {'state': 'ready'})
    opened = []
    monkeypatch.setattr(runtime.native, 'begin_suggest', lambda *args: (
        opened.append(args) or {'state': 'queued', 'review_id': 'r1'}))
    try:
        _resolve(runtime.slash('share local-skill'))
        assert opened == [(invocation, 'local-skill')]
    finally:
        runtime.close()


def test_gateway_setup_and_status_keep_their_own_answers(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path)
    monkeypatch.setattr(runtime.native, 'consume_request',
                        lambda _raw: _native_invocation('telegram'))
    reads = []

    async def read_view(parsed):
        reads.append(parsed)
        return 'own view'

    monkeypatch.setattr(runtime, '_slash', read_view)
    try:
        assert _resolve(runtime.slash('setup')) == 'own view'
        assert _resolve(runtime.slash('status')) == 'own view'
        assert reads == [('setup', []), ('status', [])]
    finally:
        runtime.close()
