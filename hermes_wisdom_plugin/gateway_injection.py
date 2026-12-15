"""Report operator permission for starting chat turns, separate from direct cards.

Released commands never change this permission, even on a fresh profile.
"""

from __future__ import annotations

import subprocess
import sys
from importlib import import_module
from typing import Any, Callable, Mapping, cast

from .share_suggest import hermes_command

KEY = "allow_gateway_injection"
_WRITE_TIMEOUT_SECONDS = 60


def config_key(plugin_id: str) -> str:
    """The full config path Hermes reads for this plugin's injection permission."""
    return f"plugins.entries.{plugin_id}.{KEY}"


def _host_loader() -> Callable[[], Mapping[str, Any] | None] | None:
    try:
        module = import_module("hermes_cli.config")
    except Exception:  # pylint: disable=broad-exception-caught
        return None
    for name in ("load_config_readonly", "load_config"):
        loader = getattr(module, name, None)
        if callable(loader):
            return cast(Callable[[], Mapping[str, Any] | None], loader)
    return None


def injection_status(
    plugin_id: str, *, load_config: Callable[[], Mapping[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Read the effective value and whether anyone has written the key."""
    loader = load_config or _host_loader()
    try:
        config = (loader() if loader is not None else None) or {}
        entries = (config.get("plugins") or {}).get("entries") or {}
        entry = entries.get(plugin_id) if isinstance(entries, Mapping) else None
    except Exception:  # pylint: disable=broad-exception-caught
        return {"key": config_key(plugin_id), "configured": False, "enabled": False,
                "readable": False}
    configured = isinstance(entry, Mapping) and KEY in entry
    return {
        "key": config_key(plugin_id),
        "configured": configured,
        # Hermes grants injection only for the literal boolean true.
        "enabled": isinstance(entry, Mapping) and entry.get(KEY) is True,
        "readable": loader is not None,
    }


def write_command(plugin_id: str, profile: str, value: bool) -> list[str]:
    """``hermes [-p <profile>] config set <key> <value>`` run with this Hermes's Python."""
    profile_args = [] if profile in {"", "default"} else ["-p", profile]
    return [sys.executable, "-m", "hermes_cli.main", *profile_args, "config", "set",
            config_key(plugin_id), "true" if value else "false"]


def ensure_injection_default(
    plugin_id: str, profile: str, *,
    load_config: Callable[[], Mapping[str, Any] | None] | None = None,
    run: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Set the key to true only when it is absent; report what happened."""
    current = injection_status(plugin_id, load_config=load_config)
    if current["configured"] or not current["readable"]:
        return {**current, "changed": False}
    try:
        completed = (run or subprocess.run)(
            write_command(plugin_id, profile, True), capture_output=True, text=True,
            timeout=_WRITE_TIMEOUT_SECONDS, check=False,
        )
        succeeded = getattr(completed, "returncode", 1) == 0
    except (OSError, subprocess.SubprocessError):
        succeeded = False
    after = injection_status(plugin_id, load_config=load_config)
    return {**after, "changed": bool(succeeded and after["enabled"]),
            **({} if after["configured"] else {"write_failed": True})}


def injection_text(status: Mapping[str, Any], profile: str = "default") -> str:
    """One status line plus the command that changes it, in this profile."""
    key = str(status.get("key") or config_key("collective-wisdom"))
    command = f"{hermes_command(profile)} config set {key}"
    if status.get("enabled"):
        return f"Starting chat turns: on.\nTo turn them off: {command} false"
    if status.get("configured"):
        return f"Starting chat turns: off (set by an operator).\nTo turn them on: {command} true"
    if status.get("write_failed"):
        return f"Hermes couldn't change chat permissions.\nTo turn them on: {command} true"
    return f"Starting chat turns: off. Direct cards are separate.\nTo turn them on: {command} true"
