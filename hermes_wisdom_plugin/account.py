"""Host-bound adapter for the current Hermes Nous account."""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from collections.abc import Callable, Mapping
from contextvars import copy_context
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path

from .client import WisdomGatewayCredentials
from .entitlement import DEFAULT_SCOPE, EntitlementClaims
from .catalog_deadline import check as deadline_check
from .errors import WisdomAuthError, WisdomUnavailable
from .gateway_endpoint import host_config_loader, resolve_gateway_base_url

_UNAVAILABLE = "Collective Wisdom credentials are unavailable"
TEAM_DISABLED = "Your team does not have Collective Wisdom enabled."
_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_TEAM_NAME_TTL = 15 * 60.0
_TEAM_NAME_MISS_TTL = 60.0
_TEAM_NAME_LIMIT = 32


def _start_daemon(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="wisdom-team-name", daemon=True).start()


@dataclass(frozen=True, slots=True)
class _HostAccountSnapshot:  # pylint: disable=too-many-instance-attributes
    """Validated host state; the bearer is deliberately absent from its repr."""

    profile_name: str
    profile_home: str
    account_id: str
    organization_id: str
    scopes: tuple[str, ...]
    expires_at: float
    not_before: float
    base_url: str
    portal_base_url: str
    access_token: str = field(repr=False)
    session_key: str = ""


@dataclass(frozen=True, slots=True)
class _AccountBinding:
    """Non-secret ownership, login and service destinations."""

    profile_name: str
    profile_home: str
    account_id: str
    organization_id: str
    base_url: str
    portal_base_url: str
    session_key: str


class _TeamNameCache:
    """Share display metadata across requests, never adapters or credentials."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[_AccountBinding, tuple[str | None, float]] = {}
        self._pending: set[_AccountBinding] = set()

    def put(self, key: _AccountBinding, name: str | None, now: float) -> None:
        """Keep the most recent reads, retrying failed or unnamed reads sooner."""
        with self._lock:
            self._entries.pop(key, None)
            if len(self._entries) >= _TEAM_NAME_LIMIT:
                del self._entries[next(iter(self._entries))]
            ttl = _TEAM_NAME_TTL if name else _TEAM_NAME_MISS_TTL
            self._entries[key] = (name, now + ttl)

    def _fresh(self, key: _AccountBinding, now: float) -> tuple[str | None, float] | None:
        entry = self._entries.get(key)
        if entry is not None and entry[1] <= now:
            del self._entries[key]
            return None
        return entry

    def get(self, key: _AccountBinding, now: float) -> str | None:
        """Return only a fresh name."""
        with self._lock:
            entry = self._fresh(key, now)
            return entry[0] if entry else None

    def reserve(self, key: _AccountBinding, now: float) -> bool:
        """Admit one background lookup per binding, with a global ceiling."""
        with self._lock:
            if (key in self._pending or len(self._pending) >= _TEAM_NAME_LIMIT
                    or self._fresh(key, now) is not None):
                return False
            self._pending.add(key)
            return True

    def release(self, key: _AccountBinding) -> None:
        """Release the reservation on completion or failed start."""
        with self._lock:
            self._pending.discard(key)


# Desktop loads one backend module but creates a fresh adapter per request.
_TEAM_NAMES = _TeamNameCache()


SnapshotReader = Callable[[], _HostAccountSnapshot]


class _SignedOut(WisdomAuthError):
    """Positive absence of a Portal login, not a failed credential read."""

    def __init__(self):
        super().__init__(_UNAVAILABLE, code="signed_out")


class HermesAccountAdapter:
    """Bind one Hermes profile/account and recheck it before every use."""

    def __init__(
        self,
        snapshot: _HostAccountSnapshot,
        read_snapshot: SnapshotReader,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if (
            not isinstance(snapshot, _HostAccountSnapshot)
            or not callable(read_snapshot)
            or not callable(clock)
        ):
            raise TypeError("a validated host account snapshot and reader are required")
        self._binding = _AccountBinding(
            profile_name=snapshot.profile_name,
            profile_home=snapshot.profile_home,
            account_id=snapshot.account_id,
            organization_id=snapshot.organization_id,
            base_url=snapshot.base_url,
            portal_base_url=snapshot.portal_base_url,
            session_key=snapshot.session_key,
        )
        self._read_snapshot = read_snapshot
        self._clock = clock
        # Verified slugs keyed by the owning (profile, account, organisation); a
        # cached entry is served only after the current host snapshot is
        # revalidated against the binding, so an account switch fails closed.
        self._slug_cache: dict[tuple[str, str, str], str] = {}

    @classmethod
    def current(
        cls,
        *,
        _read_snapshot: SnapshotReader | None = None,
        _clock: Callable[[], float] = time.time,
    ) -> HermesAccountAdapter:
        """Bind the current Hermes account; the host can refresh an expired token."""

        reader = _read_snapshot or _read_current_host_account
        try:
            snapshot = reader()
            _require_current_snapshot(snapshot, _clock())
            return cls(snapshot, reader, clock=_clock)
        except (WisdomUnavailable, _SignedOut):
            raise  # an expired catalog deadline is not a sign-in problem
        except Exception:  # pylint: disable=broad-exception-caught
            raise WisdomAuthError(_UNAVAILABLE) from None

    @property
    def session_key(self) -> str:
        """Opaque login fence for temporary controls, never a device identifier."""
        return self._binding.session_key

    @property
    def profile_name(self) -> str:
        """Return the bound non-secret profile name."""

        return self._binding.profile_name

    @property
    def profile_home(self) -> str:
        """Return the bound profile home."""

        return self._binding.profile_home

    @property
    def account_id(self) -> str:
        """Return the bound JWT subject."""

        return self._binding.account_id

    @property
    def organization_id(self) -> str:
        """Return the bound organization identifier."""

        return self._binding.organization_id

    @property
    def base_url(self) -> str:
        """Return the bound Wisdom Gateway base URL."""

        return self._binding.base_url

    @property
    def portal_base_url(self) -> str:
        """Return the current Portal URL after rechecking the bound account."""

        try:
            return self._current_bound_snapshot().portal_base_url
        except Exception:  # pylint: disable=broad-exception-caught
            raise WisdomAuthError(_UNAVAILABLE) from None

    def _organisation(self) -> dict[str, object] | None:
        """Read the authenticated Portal organisation only when it is the bound one."""
        try:
            snapshot = self._current_bound_snapshot()
            if DEFAULT_SCOPE not in snapshot.scopes:
                return None
            account_module = import_module("hermes_cli.nous_account")
            fetch = account_module._fetch_nous_account_info  # pylint: disable=protected-access
            payload = fetch(snapshot.access_token, snapshot.portal_base_url)
            organisation = payload.get("organisation") if isinstance(payload, dict) else None
            self._current_bound_snapshot()
            if (not isinstance(organisation, dict)
                    or organisation.get("id") != snapshot.organization_id):
                return None
            return organisation
        except Exception:  # pylint: disable=broad-exception-caught
            return None

    def team_name(self) -> str | None:
        """Read the authenticated Portal name for this bound destination, never an ID fallback.

        A verified result (including "no usable name") is remembered for this
        exact binding so display-only readers can use :meth:`cached_team_name`
        without a Portal round trip.
        """
        organisation = self._organisation()
        name = organisation.get("name") if organisation is not None else None
        if (not isinstance(name, str) or not name.strip()
                or name.strip() == self._binding.organization_id
                or any(ord(char) < 32 or ord(char) == 127 for char in name)):
            name = None
        else:
            name = name.strip()[:200]
        key = self._read_key()
        if key is None:
            return None  # the login changed or lost read access during the Portal read
        _TEAM_NAMES.put(key, name, self._clock())
        return name

    def _read_key(self) -> _AccountBinding | None:
        """Exact current binding that still holds read scope, or None."""
        try:
            snapshot = self._current_bound_snapshot()
        except Exception:  # pylint: disable=broad-exception-caught
            return None
        if DEFAULT_SCOPE not in snapshot.scopes:
            return None
        return self._binding

    def cached_team_name(self) -> str | None:
        """Return a fresh verified name for the current binding without any network read.

        Display only. A switched profile, account, organisation or login, a lost
        read scope, or an expired entry returns None so callers fall back to a
        generic label rather than a previous team's name.
        """
        key = self._read_key()
        if key is None:
            return None
        return _TEAM_NAMES.get(key, self._clock())

    def refresh_team_name(self, start: Callable[[Callable[[], None]], None] | None = None) -> bool:
        """Schedule a background Portal read unless one is fresh or running."""
        key = self._read_key()
        if key is None or not _TEAM_NAMES.reserve(key, self._clock()):
            return False

        def work() -> None:
            try:
                self.team_name()
            except Exception:  # pylint: disable=broad-exception-caught
                pass
            finally:
                _TEAM_NAMES.release(key)

        try:
            # The host selects the request's profile through context-local state.
            context = copy_context()
            (start or _start_daemon)(lambda: context.run(work))
        except Exception:  # pylint: disable=broad-exception-caught
            _TEAM_NAMES.release(key)
            return False
        return True

    def organization_slug(self) -> str | None:
        """Read the bound organisation's Portal route slug; None selects the redirect route.

        The current host snapshot is revalidated before any cached value is
        returned, so a profile/account/organisation switch never serves the
        previous organisation's slug.
        """
        try:
            snapshot = self._current_bound_snapshot()
        except Exception:  # pylint: disable=broad-exception-caught
            return None
        key = (snapshot.profile_home, snapshot.account_id, snapshot.organization_id)
        cached = self._slug_cache.get(key)
        if cached is not None:
            return cached
        organisation = self._organisation()
        slug = organisation.get("slug") if organisation is not None else None
        if not isinstance(slug, str) or _SLUG.fullmatch(slug) is None:
            return None
        try:
            current = self._current_bound_snapshot()
        except Exception:  # pylint: disable=broad-exception-caught
            return None
        if (current.profile_home, current.account_id, current.organization_id) != key:
            return None
        self._slug_cache[key] = slug
        return slug

    def _current_bound_snapshot(self) -> _HostAccountSnapshot:
        snapshot = self._read_snapshot()
        _require_current_snapshot(snapshot, self._clock())
        expected = self._binding
        ownership = (
            snapshot.profile_name,
            snapshot.profile_home,
            snapshot.account_id,
            snapshot.organization_id,
        )
        expected_ownership = (
            expected.profile_name,
            expected.profile_home,
            expected.account_id,
            expected.organization_id,
        )
        destinations = (snapshot.base_url, snapshot.portal_base_url)
        expected_destinations = (expected.base_url, expected.portal_base_url)
        if (ownership != expected_ownership or destinations != expected_destinations
                or snapshot.session_key != expected.session_key):
            raise WisdomAuthError(_UNAVAILABLE, code='binding_changed')
        return snapshot

    def entitlement_claims(self) -> EntitlementClaims | None:
        """Return current credential-free claims, or deny on any host failure."""

        try:
            snapshot = self._current_bound_snapshot()
        except Exception:  # pylint: disable=broad-exception-caught
            return None
        return EntitlementClaims(
            org_id=snapshot.organization_id,
            scopes=list(snapshot.scopes),
            expires_at=snapshot.expires_at,
            not_before=snapshot.not_before,
        )

    def credentials(self, *, scope: str = DEFAULT_SCOPE) -> WisdomGatewayCredentials:
        """Return current request credentials when read and requested scopes remain granted."""

        try:
            snapshot = self._current_bound_snapshot()
            if DEFAULT_SCOPE not in snapshot.scopes:
                raise WisdomAuthError(TEAM_DISABLED, code="team_disabled")
            if not _nonblank(scope) or scope not in snapshot.scopes:
                raise WisdomAuthError(_UNAVAILABLE, code="missing_scope")
            return WisdomGatewayCredentials(
                base_url=snapshot.base_url,
                access_token=snapshot.access_token,
                organization_id=snapshot.organization_id,
            )
        except (WisdomUnavailable, WisdomAuthError):
            raise
        except Exception:  # pylint: disable=broad-exception-caught
            raise WisdomAuthError(_UNAVAILABLE) from None


def _pool_state(state):
    if not isinstance(state, Mapping):
        raise RuntimeError("Nous credential pool is unavailable")
    source = state.get("source")
    if state.get("logged_in") is False:
        if not state.get("access_token") and not state.get("has_refresh_token") and (
                source is None or str(source).startswith("pool:")):
            raise _SignedOut()
        raise RuntimeError("Nous pool login is inconsistent")
    if not isinstance(source, str) or not source.startswith("pool:"):
        raise RuntimeError("Nous credential pool is unavailable")
    return state


def _login(state, decode, is_guest):
    if not isinstance(state, Mapping):
        raise RuntimeError("Nous credentials are missing")
    if is_guest(state):
        raise _SignedOut()
    error = state.get("last_auth_error") or {}
    if error.get("relogin_required") or state.get("relogin_required"):
        raise RuntimeError("Nous login is unavailable")
    token = state.get("access_token")
    claims = decode(token)
    if not isinstance(claims, Mapping) or claims.get("token_use", "access") != "access":
        raise RuntimeError("Nous credentials are malformed")
    if (claims.get("account_tier") == "anonymous" or claims.get("nous_client") == "nas-anonymous"
            or claims.get("client_id") == "nas-anonymous"):
        raise _SignedOut()
    _check_identity(state, claims)
    return token, claims


def _check_identity(state, claims):
    for key, claim in (("user_id", "sub"), ("org_id", "org_id")):
        value = claims.get(claim)
        if (not _nonblank(value) or value != value.strip()
                or state.get(key) not in (None, "", value)):
            raise RuntimeError("Nous account binding is inconsistent")


def _read_current_host_account() -> _HostAccountSnapshot:  # pylint: disable=too-many-locals
    """Read Hermes state, letting the host refresh an expired shared login."""

    host_auth = import_module("hermes_cli.auth")
    get_provider_auth_state = host_auth.get_provider_auth_state
    resolve_portal_base_url = getattr(host_auth, "_nous_portal_base_url")
    decode_jwt_claims = getattr(
        import_module("hermes_cli.auth_constants"), "_decode_jwt_claims"
    )
    get_active_profile_name = import_module("hermes_cli.profiles").get_active_profile_name
    get_hermes_home = import_module("hermes_constants").get_hermes_home
    is_guest_state = import_module("hermes_cli.anon_auth").is_guest_state
    get_nous_auth_status_local = import_module(
        "hermes_cli.auth_nous"
    ).get_nous_auth_status_local
    load_host_config = host_config_loader(import_module("hermes_cli.config"))

    profile_name = get_active_profile_name()
    profile_home = _resolved_home(get_hermes_home())
    state = get_provider_auth_state("nous")
    from_pool = state is None
    if from_pool:
        state = _pool_state(get_nous_auth_status_local())
    token, claims = _login(state, decode_jwt_claims, is_guest_state)
    expiry = _finite_number(claims.get("exp"))
    portal_base_url = resolve_portal_base_url(dict(state))
    if (not from_pool and expiry is not None and expiry <= time.time()
            and _nonblank(state.get("refresh_token"))):
        original = (claims["sub"], claims["org_id"], claims.get("sid"), portal_base_url)
        deadline_check()  # the host refresh has its own network budget
        host_auth.resolve_nous_runtime_credentials()
        state = get_provider_auth_state("nous")
        token, claims = _login(state, decode_jwt_claims, is_guest_state)
        if original != (claims["sub"], claims["org_id"], claims.get("sid"),
                        resolve_portal_base_url(dict(state))):
            raise RuntimeError("Nous login changed during refresh")
    base_url = resolve_gateway_base_url(load_config=load_host_config)

    if profile_name != get_active_profile_name() or profile_home != _resolved_home(
        get_hermes_home()
    ):
        raise RuntimeError("Hermes profile changed during credential read")
    return _validated_snapshot(
        profile_name,
        profile_home,
        state,
        token,
        claims,
        base_url,
        portal_base_url,
        is_guest=is_guest_state(state),
    )


def _resolved_home(value: object) -> str:
    if not isinstance(value, (str, Path)):
        raise RuntimeError("Hermes profile home is unavailable")
    return str(Path(value).expanduser().resolve(strict=False))


def _validated_snapshot(  # pylint: disable=too-many-arguments,too-many-locals,too-many-positional-arguments
    profile_name: object,
    profile_home: object,
    state: Mapping[object, object],
    token: object,
    claims: object,
    base_url: object,
    portal_base_url: object,
    *,
    is_guest: bool = False,
    now: float | None = None,
) -> _HostAccountSnapshot:
    current_time = time.time() if now is None else now
    if not _nonblank(profile_name) or not _nonblank(profile_home):
        raise RuntimeError("Hermes profile binding is unavailable")
    if is_guest is True:
        raise RuntimeError("guest credentials are unavailable")
    if not _nonblank(token) or not isinstance(claims, Mapping):
        raise RuntimeError("Nous credentials are malformed")

    account_id = claims.get("sub")
    organization_id = claims.get("org_id")
    expires_at = _finite_number(claims.get("exp"))
    not_before = _finite_number(claims.get("nbf", 0))
    scopes = claims.get("wisdom_scopes", [])
    _check_identity(state, claims)
    timing_valid = bool(
        expires_at is not None
        and not_before is not None
        and expires_at > current_time >= not_before
    )
    scopes_valid = isinstance(scopes, list) and all(
        _nonblank(scope) and scope == scope.strip() for scope in scopes
    )
    if not timing_valid or not scopes_valid:
        raise RuntimeError("Nous credentials are invalid")

    if "sid" in claims and not _nonblank(claims["sid"]):
        raise RuntimeError("Nous login is invalid")
    if not _nonblank(base_url):
        raise RuntimeError("Nous Gateway route is unavailable")
    if not _nonblank(portal_base_url):
        raise RuntimeError("Nous Portal route is unavailable")

    return _HostAccountSnapshot(
        profile_name=profile_name,
        profile_home=profile_home,
        account_id=account_id,
        organization_id=organization_id,
        scopes=tuple(scopes),
        expires_at=expires_at,
        not_before=not_before,
        base_url=base_url,
        portal_base_url=portal_base_url,
        access_token=token,
        # Current Portal refresh preserves sid. Legacy projections without it
        # still support same-principal bearer rotation; never retain a token hash.
        session_key=hashlib.sha256(
            f"{portal_base_url}\0{claims.get('sid', '')}".encode()).hexdigest(),
    )


def _nonblank(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _require_current_snapshot(snapshot: object, now: object) -> None:
    if not isinstance(snapshot, _HostAccountSnapshot):
        raise RuntimeError("Hermes account snapshot is invalid")
    current_time = _finite_number(now)
    if (
        current_time is None
        or snapshot.expires_at <= current_time
        or snapshot.not_before > current_time
        or not all(isinstance(scope, str) for scope in snapshot.scopes)
    ):
        raise RuntimeError("Hermes account snapshot is not current")


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None
