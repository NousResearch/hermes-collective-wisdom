"""What the catalog's detail view shows about one team skill, worded as the Portal words it:
requirements, security checks, version history and activity.

Every fact comes from a Gateway response and every name from the Portal. Nothing is filled in
when they are silent.
"""
# JSON wire validation deliberately rejects coercion and bool-as-int.
# pylint: disable=unidiomatic-typecheck
from __future__ import annotations

from .catalog_lifecycle import milliseconds, plain
from .catalog_team import VIEWER

# The Portal's passing sentence for each Gateway security check.
_PASSING = {
    "private_keys": "No detected credentials or private keys",
    "live_credentials": "No detected credentials or private keys",
    "organization_policy": "No organization policy violations",
    "personal_information": "No personal information detected",
    "secret_like_assignments": "No secret-like assignments detected",
}
# Any other result is a check that found something: it reads as failed, blocking or not.
_CHECK_STATUS = {"pass": "passed", "unavailable": "unknown"}
_CHANGE = {"archived": "unpublished", "taken_down": "taken_down", "active": "restored"}
_ROLES = ("author", "admin")


def requirements(spec):
    """The parts of the Portal's one-line requirements summary, from a version's ``system_spec``:
    the minimum Hermes version, then ``Sandbox only`` for a skill that declares the sandbox."""
    if type(spec) is not dict:
        return []
    hermes, runtime = spec.get("hermes"), spec.get("runtime")
    minimum = hermes.get("minimum_version") if type(hermes) is dict else None
    lines = [f"Hermes {minimum}+" if type(minimum) is str and minimum else "Any Hermes version"]
    if type(runtime) is dict and runtime.get("sandbox") is True:
        lines.append("Sandbox only")
    return [line for line in lines if line == plain(line, 64)]


def security_checks(check):
    """One row per Gateway security check; checks that pass with the same sentence share a row.

    A passing check reads as the Portal's sentence for it, any other as the Gateway's own
    label. As in the Portal, a check whose result could not be read is ``unknown`` and every
    other check that did not pass is ``failed``, with the Gateway's finding lines as its detail.
    """
    checks = check.get("checks") if type(check) is dict else None
    rows = []
    for item in checks if type(checks) is list else []:
        key = plain(item.get("key"), 192) if type(item) is dict else None
        if key is None:
            continue
        result = item.get("status")
        status = _CHECK_STATUS.get(result, "failed") if type(result) is str else "unknown"
        passed = status == "passed"
        label = plain((_PASSING.get(key) if passed else None) or item.get("label"), 128)
        if label is None or (passed and any(
                row["status"] == "passed" and row["label"] == label for row in rows)):
            continue
        found = item.get("details") if status == "failed" else None
        lines = [line for line in found if type(line) is str] if type(found) is list else []
        rows.append({"id": key, "label": label, "status": status,
                     "detail": plain(" ".join(lines), 1024)})
    return rows[:32]


def published(rows):
    """A skill detail's published versions, newest first."""
    return sorted(
        (row for row in rows or []
         if type(row) is dict and type(row.get("version")) is int and row["version"] > 0
         and row.get("state") in (None, "published")),
        key=lambda row: row["version"], reverse=True,
    )


def versions(rows, names):
    """Version history, newest first: number, date, the author's description when it has one,
    and who published it when ``names`` (version to display name) knows."""
    return [{"version": str(row["version"]),
             "published_at_ms": milliseconds(row.get("published_at")),
             "summary": plain(row.get("author_description"), 1024, lines=True),
             "author": plain(names.get(row["version"]), 256)} for row in published(rows)[:200]]


def _status_change(skill, people, account):
    """The latest status change. The Gateway tells only an admin who made it, and records the
    actor's role only for a change that retired the skill, so a restore carries no role."""
    at_ms = milliseconds(skill.get("status_changed_at"))
    kind = _CHANGE.get(skill.get("state"))
    if at_ms is None or kind is None:
        return None
    actor, retired_by = skill.get("status_actor_user_id"), skill.get("retired_by")
    return {"kind": kind, "at_ms": at_ms,
            "actor": VIEWER if actor and actor == account else people.get(actor),
            "actor_role": retired_by if kind != "restored" and retired_by in _ROLES else None,
            "reason": plain(skill.get("status_reason"), 1024, lines=True)}


def activity(skill, rows, names, account):
    """What the Gateway tells this viewer happened to the skill, newest first.

    That is its latest status change and its latest publication; there is no further history.
    ``account`` is the viewer's account id, ``names`` maps a version to its publisher's name.
    """
    history = published(rows)
    names = {version: plain(name, 256) for version, name in names.items()}
    people = {row["published_by_user_id"]: names[row["version"]] for row in reversed(history)
              if row.get("published_by_user_id")
              and names.get(row["version"]) not in (None, VIEWER)}
    events = [_status_change(skill, people, account)]
    if history:
        latest = history[0]
        publisher = latest.get("published_by_user_id")
        by_author = bool(publisher) and publisher == skill.get("created_by_user_id")
        events.append({"kind": "published", "at_ms": milliseconds(latest.get("published_at")),
                       "actor": names.get(latest["version"]),
                       "actor_role": "author" if by_author else None, "reason": None})
    return sorted((event for event in events if event is not None),
                  key=lambda event: event["at_ms"] or 0, reverse=True)
