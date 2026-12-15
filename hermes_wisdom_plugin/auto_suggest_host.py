"""Wire automatic share suggestions to the Hermes host and this plugin's runtime.

Kept apart from ``auto_suggest`` so the controller never imports the runtime
(which imports the command layer that reads the suggestion store).
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path
from typing import Any, Callable, Mapping

from .access import offer_owner
from .auto_suggest import AutoSuggest, InstallPool, SuggestionStore, self_learning_interval
from .card_delivery import CardPoster
from .errors import WisdomError
from .gateway_endpoint import host_config_loader
from .install_suggest import (
    INSTALL_LISTING_TTL_SECONDS, INSTALL_STATE_KEY, install_candidates, install_recommended,
    local_os,
)
from . import runtime as _runtime
from .top_skills import _home_override, _profile_home, session_surface


def host_session() -> dict[str, str]:
    """The host-bound session facts of the calling turn (empty outside a session)."""
    facts = dict(session_surface())
    try:
        context = _runtime.current_session_context()
        facts.update({key: value for key, value in context.items() if value})
    except Exception:  # pylint: disable=broad-exception-caught
        pass
    return facts


def _core_config(home: Path) -> Mapping[str, Any]:
    """Hermes's own config of this plugin's profile (read-only).

    Raises when it cannot be read for this profile, which turns suggestions off.
    """
    loader = host_config_loader(import_module("hermes_cli.config"))
    override = _home_override()
    if loader is None or override is None:
        raise LookupError("Hermes config is unavailable for this profile")
    with _profile_home(home, override):
        return loader() or {}


def _method(ctx: Any, name: str) -> Callable[..., Any] | None:
    value = getattr(ctx, name, None)
    return value if callable(value) else None


def _offer_binding(runtime, read):
    """Use a fresh account reader without walking the catalog or ranking skills."""
    service = runtime._service()  # pylint: disable=protected-access
    try:
        return read(service)
    finally:
        runtime._close_service(service)  # pylint: disable=protected-access


def _install_pool(runtime: Any, install_store: SuggestionStore) -> InstallPool:
    """The org-recommended, not-installed pool from one owner-checked listing read.

    The Gateway rows come through the shared listing cache with this reader's quarter-hour
    bound (``INSTALL_LISTING_TTL_SECONDS``); the local installation status is read every
    time. Empty without current read authority and on any Wisdom or
    network failure: a missing pool is never an error for the turn.
    """
    def install_pool() -> list[dict[str, Any]]:
        service = runtime._service()  # pylint: disable=protected-access
        try:
            owner = service.binding()
            rows = service.search_skills(listing_ttl=INSTALL_LISTING_TTL_SECONDS)
            if service.binding() != owner:
                return []
            # The owner rides on each entry so the card can refuse another account later. The
            # whole filtered list comes out: the controller caps it after removing what the
            # session already judged, so a skill ranked past the cap is reached on a later turn.
            return [{**item, "owner": owner} for item in install_candidates(
                rows, suppressed=install_store.suppressed, seen=install_store.seen,
                local_os=local_os(), limit=len(rows) if isinstance(rows, list) else 0)]
        except WisdomError:
            return []
        finally:
            runtime._close_service(service)  # pylint: disable=protected-access

    return InstallPool(install_pool, lambda: _offer_binding(runtime, lambda svc: svc.binding()))


def _install_current(runtime: Any) -> Callable[..., bool]:
    """Reread one recommended row by Gateway skill id, owner-checked on both sides: still
    active, recommended at exactly ``version``, and ``not_installed`` here."""
    def install_current(skill_id: str, version: int, expected=None) -> bool:
        service = runtime._service()  # pylint: disable=protected-access
        try:
            owner = service.binding()
            if expected is not None and owner != expected:
                return False
            detail = service.skill_detail(skill_id)
            if service.binding() != owner:
                return False
            return install_recommended(detail, skill_id, version)
        except WisdomError:
            return False
        finally:
            runtime._close_service(service)  # pylint: disable=protected-access
    return install_current


def build(ctx: Any, runtime: Any, profile: tuple[str, Path],  # pylint: disable=too-many-arguments
          setting: Callable[[str, Any], Any], *, fork_task: str | None = None,
          installs: bool = False) -> AutoSuggest:
    """Wire the controller to this plugin's host context and runtime.

    ``ctx.fork_session``, ``ctx.side_question`` and ``ctx.post_card`` are detected here, at
    register time; which one runs is decided per turn by the capability the user granted.
    ``installs`` says the install tool is registered (``__init__``): only then is the pool
    wired, so the fork never names a tool the session does not advertise.
    """
    store = SuggestionStore(ctx.state, runtime.root)

    def candidate(name: str) -> dict[str, Any] | None:
        surface = host_session()
        if surface.get("source") == "desktop" and (
                not surface.get("session_key") or not store.desktop_card_ready()):
            return None
        service = runtime._service()  # pylint: disable=protected-access
        try:
            owner = offer_owner(service)
            found = service.share_candidate(name)
            if offer_owner(service) != owner:
                return None
            return {**found, "owner": owner} if found is not None else None
        finally:
            runtime._close_service(service)  # pylint: disable=protected-access

    install_store = SuggestionStore(ctx.state, runtime.root, key=INSTALL_STATE_KEY)
    return AutoSuggest(
        store=store, install_store=install_store,
        install_pool=_install_pool(runtime, install_store) if installs and fork_task is not None
        else None,
        install_current=_install_current(runtime),
        side_question=_method(ctx, "side_question"), has_capability=ctx.has_capability,
        fork_session=_method(ctx, "fork_session"), fork_task=fork_task,
        plugin_id=str(getattr(runtime, "plugin_id", "") or "collective-wisdom"),
        inject=getattr(ctx, "inject_message", None), setting=setting,
        cards=CardPoster(_method(ctx, "post_card"), ctx.has_capability),
        self_learning=lambda: self_learning_interval(lambda: _core_config(profile[1])),
        candidate=candidate, session=host_session,
        share_binding=lambda: _offer_binding(runtime, offer_owner),
        native_available=runtime.native.auto_suggest_available,
        present=runtime.native.present_auto_suggest,
        present_install=getattr(runtime.native, "present_install_suggest", None),
        profile=profile[0], profile_current=lambda: _runtime.current_profile() == profile,
    )
