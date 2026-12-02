"""Primary adapters belong to the process profile, not necessarily default."""
# pylint: disable=missing-function-docstring
import os
from pathlib import Path
import subprocess
import sys

import pytest


PROBE = r'''
import asyncio
from datetime import datetime, timezone
from functools import partial
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from gateway.config import GatewayConfig, PlatformConfig, Platform
from gateway.platforms.event import MessageType
from gateway.run import GatewayRunner
from hermes_cli.plugins import PluginManager
from hermes_constants import set_hermes_home_override, reset_hermes_home_override
from hermes_wisdom_plugin.native_context import adapter_profile
from hermes_wisdom_plugin.native_runtime import NativeSurfaceRuntime
from hermes_wisdom_plugin.native_telegram import callback_invocation
from plugins.platforms.telegram.adapter import TelegramAdapter
from telegram import Chat, Message, User


async def main():
    profile = __import__('os').environ['PROBE_PROFILE']
    adapter = TelegramAdapter(PlatformConfig(enabled=True))
    runner = object.__new__(GatewayRunner)
    runner.config = GatewayConfig(multiplex_profiles=False)
    runner.session_store = None
    runner.adapters = {Platform.TELEGRAM: adapter}
    adapter.gateway_runner = runner
    # Exercise the real adapter authorization callback with no network or secrets.
    allowed = [True]
    adapter.set_authorization_check(lambda *_a, **_kw: allowed[0])
    runner._is_user_authorized_for_source = lambda _source: allowed[0]
    user = User(123456, 'Fixture', False)
    message = Message(100, datetime.now(timezone.utc), Chat(123456, 'private'),
                      from_user=user, text='/wisdom share incident-notes')
    message.set_bot(SimpleNamespace())
    event = adapter._build_message_event(message, MessageType.TEXT)
    assert adapter._owner_profile is None
    assert event.source.profile is None
    assert event.source.chat_type == 'dm'
    native = NativeSurfaceRuntime(Path.home() / 'review-state', profile, lambda: None,
                                  None, lambda *_a, **_kw: None, installed_state=object())
    application = SimpleNamespace(add_handler=lambda *_a, **_kw: None)
    native.wire_telegram(application, adapter)
    manager = PluginManager()
    manager._hooks['pre_gateway_dispatch'] = [native.hook]
    # Real async hook dispatcher followed by the host command worker boundary.
    with patch('hermes_cli.plugins._delivery_manager', return_value=manager):
        assert await runner._hm_pre_gateway_dispatch_hook(event, event.source) is event
    assert native.command_pending()
    invocation = await runner._run_in_executor_with_context(partial(
        native.capture.consume_command, 'share incident-notes', profile_name=profile))
    assert invocation.profile == profile
    assert invocation.session_key == runner._session_key_for_source(event.source)
    sdk, token, loop = native._direct_route(invocation)
    assert native._direct_authorized(invocation, sdk, token, loop)
    assert native.auto_suggest_available('telegram')
    # A task-local served-profile override cannot relabel a PRIMARY transport.
    override = set_hermes_home_override(Path.home() / '.hermes/profiles/foreign')
    try:
        assert adapter_profile(adapter) == profile
        assert native._notice_route_current(invocation, sdk, token, loop)
    finally:
        reset_hermes_home_override(override)
    query = SimpleNamespace(from_user=user, message=message)
    callback = callback_invocation(adapter, query, {'owner_session': invocation.session_key})
    assert callback.profile == profile
    assert native._direct_authorized(callback, sdk, token, loop)
    allowed[0] = False
    assert not native._direct_authorized(invocation, sdk, token, loop)
    try:
        callback_invocation(adapter, query, {})
    except PermissionError:
        pass
    else:
        raise AssertionError('revoked callback admitted')
    allowed[0] = True
    adapter.set_owner_profile('secondary')
    assert adapter_profile(adapter) == 'secondary'
    assert not native._notice_route_current(invocation, sdk, token, loop)
    native.close()
    runner._executor.shutdown(wait=True)
    print(json.dumps({'profile': profile, 'source_profile': event.source.profile,
                      'adapter_owner': None, 'invocation_profile': invocation.profile,
                      'core_file': __import__('gateway.run', fromlist=['x']).__file__}))


asyncio.run(main())
'''


@pytest.mark.parametrize("profile, layout", [
    ("default", ""), ("reviewer", "profiles/reviewer"),
    ("custom", "arbitrary"), ("custom", "profiles/bad.name"),
    ("custom", "profiles/reviewer/subhome"),
])
def test_primary_telegram_command_and_callback_use_process_profile(tmp_path, profile, layout):
    host = os.environ.get("WISDOM_AGENT_DIR")
    if not host:
        pytest.skip("set WISDOM_AGENT_DIR for composed native host checks")
    project = Path(__file__).resolve().parents[1]
    home = tmp_path / ".hermes" / layout
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}")
    probe = tmp_path / "primary_profile.py"
    probe.write_text(PROBE)
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "HERMES_HOME": str(home),
           "PYTHONPATH": os.pathsep.join([str(project), host]), "PROBE_PROFILE": profile,
           "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run([os.environ.get("WISDOM_HOST_PYTHON", sys.executable), str(probe)],
                            cwd=tmp_path, env=env, capture_output=True, text=True,
                            timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f'"invocation_profile": "{profile}"' in result.stdout
