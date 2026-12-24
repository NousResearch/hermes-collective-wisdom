"""Counts of what this profile already recorded locally, for ``status --json``.

Read only: it takes detached copies of existing plugin state, writes nothing, sends nothing and
collects nothing new. It names no skill, session, account or operation. Every stored record is
counted in exactly one group, so the groups of a section add up to its ``window.records``
(``shown_uncertain`` is a subset of ``shown``). A section that cannot be read is reported as
unknown instead of being guessed.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Mapping

DECISIONS_LIMIT = 200  # ``auto_suggest._MAX_DECISIONS``: older suggestion records are dropped.
_UNKNOWN = {"state": "unknown", "reason": "unreadable"}
_CHECKS = ("candidate", "asked", "not_asked", "verdict")
_RESULT_KEYS = {"install": "installed", "update": "updated", "uninstall": "uninstalled"}


def _window(rows: list[Mapping[str, Any]], limit: int | None) -> dict[str, Any]:
    stamps = sorted(str(row["at"]) for row in rows if isinstance(row.get("at"), str))
    return {
        "records": len(rows), "limit": limit,
        "complete": limit is None or len(rows) < limit,
        "first_at": stamps[0] if stamps else None, "last_at": stamps[-1] if stamps else None,
    }


def _why(rows: list[Mapping[str, Any]]) -> dict[str, int]:
    return dict(sorted(Counter(str(row.get("why") or "unknown") for row in rows).items()))


def _suggestions(value: Any, *, install: bool) -> dict[str, Any]:
    """One suggestion log: delivery, the owner's choices and, for installs, the outcome."""
    if value is None or isinstance(value, dict) and value.get("version") != 1:
        rows: Any = []  # Never written yet, or a layout the store itself would start over.
    else:
        rows = value.get("decisions", []) if isinstance(value, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return dict(_UNKNOWN)
    rows = rows[-DECISIONS_LIMIT:]
    by_event: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        by_event.setdefault(str(row.get("event") or ""), []).append(row)
    shown = by_event.pop("shown", [])
    choices = Counter(str(row.get("choice") or "unknown") for row in by_event.pop("choice", []))
    result = {
        "window": _window(rows, DECISIONS_LIMIT),
        "delivery": {
            "shown": len(shown),
            "shown_uncertain": sum(1 for row in shown if row.get("uncertain") is True),
            "chat_turns_started": len(by_event.pop("injected", [])),
            "not_shown": _why(by_event.pop("not_shown", [])),
        },
        "choices": dict(sorted(choices.items())),
        "outcomes": None,  # A share's result lives with its publication, not in this log.
        "checks": {event: len(by_event.pop(event, [])) for event in _CHECKS},
    }
    if install:
        result["outcomes"] = {"installed": len(by_event.pop("installed", [])),
                              "not_installed": _why(by_event.pop("not_installed", []))}
    result["other_events"] = sum(len(items) for items in by_event.values())
    return result


def _operation_state(row: Mapping[str, Any]) -> str:
    if row.get("status") == "pending":
        return "pending"
    outcome = row.get("result")
    done = outcome.get(_RESULT_KEYS[str(row["kind"])]) if isinstance(outcome, dict) else None
    if row.get("status") == "done" and done is True:
        return "succeeded"
    if row.get("status") == "done" and isinstance(outcome, dict) and outcome.get("rejected"):
        return "refused"
    return "other"


def _operations(value: Any) -> dict[str, Any]:
    """The install, update and uninstall journal. It is never pruned, so it has no limit."""
    rows = {} if value is None else (value.get("operations") if isinstance(value, dict) else None)
    if not isinstance(rows, dict) or not all(isinstance(row, dict) for row in rows.values()):
        return dict(_UNKNOWN)
    result: dict[str, Any] = {
        "window": _window([{"at": row.get("created_at")} for row in rows.values()], None),
    }
    for kind in _RESULT_KEYS:
        result[kind] = {"pending": 0, "succeeded": 0, "refused": 0, "other": 0}
    other = 0
    for row in rows.values():
        if row.get("kind") in _RESULT_KEYS:
            result[row["kind"]][_operation_state(row)] += 1
        else:
            other += 1
    result["other_kinds"] = other
    return result


def summarize(share: Any, install: Any, installed: Any) -> dict[str, Any]:
    """Counts for this profile from detached copies of its three local stores."""
    return {
        "scope": "this_profile", "sent": False,
        "share_suggestions": _suggestions(share, install=False),
        "install_suggestions": _suggestions(install, install=True),
        "operations": _operations(installed),
    }
