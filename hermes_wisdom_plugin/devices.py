"""Local device continuity across Portal account changes.

The v1 identity is authoritative. Park it only on a deliberate action by a
new owner; never revive a superseded enrollment_history row or infer a device
from a draft or an installed skill. Preserve existing disclosure evidence verbatim.
"""
from __future__ import annotations

import copy
import re
import uuid

from .errors import WisdomAuthError, WisdomConflict

_FIELDS = {"profile_name", "profile_home", "account_id", "organization_id", "base_url"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{15,127}")


def _validate(record):
    owner = record.get("owner") if isinstance(record, dict) else None
    if (not isinstance(owner, dict) or set(owner) != _FIELDS
            or not all(isinstance(item, str) and item.strip() for item in owner.values())):
        raise WisdomConflict("Missing Collective Wisdom device owner")
    key = record.get("installation_id")
    if not isinstance(key, str) or not _ID.fullmatch(key):
        raise WisdomConflict("Invalid Collective Wisdom device identifier")


def lookup(value, owner, portal):
    """Select exactly one current device for this durable binding, or none."""
    current = value.get("identity")
    others = value.get("other_devices", [])
    if not isinstance(others, list) or (current is None and others):
        raise WisdomConflict("Invalid Collective Wisdom device index")
    found = None
    identifiers = set()
    for record in ([current] if current is not None else []) + others:
        _validate(record)
        key = record["installation_id"]
        if key in identifiers or (record["owner"] == owner and found is not None):
            raise WisdomConflict("Ambiguous Collective Wisdom device")
        identifiers.add(key)
        if record["owner"] == owner:
            if record.get("portal_base_url", portal) != portal:
                raise WisdomAuthError("Collective Wisdom Portal changed")
            found = record
    if found is not None and found.get("state") not in ("reserved", "registering", "active"):
        raise WisdomConflict("Collective Wisdom device is unavailable")
    return copy.deepcopy(found)


def _check_absence(value, installed, owner):
    """Do not manufacture replacement authority for orphaned private records."""
    rows = installed.installations() + [op["payload"] for op in installed.pending_operations()]
    for domain in ("drafts", "publications", "setup_operations"):
        rows.extend(value[domain].values())
    for row in rows:
        prior = row.get("owner")
        if (value.get("identity") is None or not isinstance(prior, dict)
                or all(prior.get(k) == v for k, v in owner.items())):
            raise WisdomConflict("Collective Wisdom records have no current device")


def reserve(state, installed, owner, *, portal, register, accepted_at=None):  # pylint: disable=too-many-arguments
    """Called under the device effect lock. Persist intent before the first POST."""
    snapshot = state.read()
    previous = lookup(snapshot, owner, portal)
    if previous is None:
        _check_absence(snapshot, installed, owner)
    record = previous or {"owner": owner, "installation_id": "hwi_" + uuid.uuid4().hex,
                          "state": "reserved", "conflict_rotated": False}
    if portal:
        record["portal_base_url"] = portal
    if accepted_at and not record.get("disclosure_accepted_at"):
        record.update(disclosure_version=1, disclosure_accepted_at=accepted_at)
    if register and record["state"] != "active":
        record.update(state="registering", attempt_id=uuid.uuid4().hex)
    if record == snapshot["identity"]:
        return record
    with state.change() as value:
        if (value["identity"] != snapshot["identity"]
                or value.get("other_devices") != snapshot.get("other_devices")):
            raise WisdomConflict("Collective Wisdom device changed")
        current = value["identity"]
        if current and current["owner"] != owner:
            value["other_devices"] = [item for item in value.get("other_devices", [])
                                      if item["owner"] != owner] + [current]
            value["notices"] = state.empty_notices()
        value["identity"] = record
    return record
