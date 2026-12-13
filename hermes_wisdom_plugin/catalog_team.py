"""Who is looking at the team catalog, and which team it is.

Both come from the signed-in account: its scopes say what the viewer may do, and the Portal names
the team. Neither authorizes anything; the Gateway decides every read and every change.
"""
# JSON wire validation deliberately rejects coercion.
# pylint: disable=unidiomatic-typecheck
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from importlib import import_module

from .catalog_deadline import remaining
from .errors import WisdomAuthError, WisdomError

# How the viewer is named wherever a person is named: Hermes words it for them.
VIEWER = "You"
_NAME_TTL_S = 3600.0
_NAME_RETRY_S = 120.0
# The host's Portal account read allows itself 8 seconds; it runs only when the request has more.
_PORTAL_READ_S = 8.5


@dataclass(frozen=True)
class Viewer:
    """The signed-in account and what its scopes allow; the default is a signed-out member."""

    account: str | None = None
    admin: bool = False  # holds wisdom:admin, which the Portal and the Gateway require of an admin
    publishes: bool = False  # holds wisdom:publish, which an author's own changes require


def viewer(service, owner):
    """Who is looking, from the bound account's scopes; no request is sent."""
    publishes = service.may_publish()
    account = getattr(service, "account", None)
    admin = False
    if account is not None:
        try:
            account.credentials(scope="wisdom:admin")
            admin = True
        except WisdomAuthError:
            pass
    return Viewer(owner.get("account_id"), admin, publishes)


def _display_name(value, organization_id):
    """A team name as displayable text of 1 to 80 characters, else None.

    An organization id standing in for a name, and a name holding control characters, are no name.
    """
    if type(value) is not str or not value.strip() or value.strip() == organization_id:
        return None
    if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value):
        return None
    try:
        value.encode("utf-8")
    except UnicodeError:
        return None
    return value.strip()[:80].strip()


def _host_known(organization_id):
    """The name in the host's own account snapshot when it is for this organization; no request."""
    try:
        account = import_module("hermes_cli.nous_account").cached_nous_portal_account_info()
        if account is None or account.logged_in is not True or account.org_id != organization_id:
            return None
        return _display_name(account.org_name, organization_id)
    except Exception:  # pylint: disable=broad-exception-caught
        # Older hosts and unavailable account chrome simply know no name.
        return None


class TeamName:  # pylint: disable=too-few-public-methods
    """The signed-in team's display name, read from the Portal at most once an hour.

    The host's account snapshot answers without a request when it holds this team. Otherwise one
    Portal read names it, and only while the request has time left for that read. A name is
    decoration: a slow or refusing Portal leaves it None, to be asked again a little later.
    """

    def __init__(self):
        self._known = None
        self._lock = threading.Lock()

    def read(self, service, owner):
        """The display name of ``owner``'s organization, or None while it is unknown."""
        key = (owner.get("account_id"), owner.get("organization_id"))
        now = time.monotonic()
        with self._lock:
            known = self._known
        if known is not None and known[0] == key and known[1] > now:
            return known[2]
        name = _host_known(key[1])
        if name is None:
            resolve = getattr(service, "native_team_name", None)
            if not callable(resolve) or remaining(60) < _PORTAL_READ_S:
                return None
            try:
                name = _display_name(resolve(), key[1])
            except WisdomError:  # the catalog request still rechecks its owner
                name = None
        with self._lock:
            self._known = (key, now + (_NAME_TTL_S if name else _NAME_RETRY_S), name)
        return name
