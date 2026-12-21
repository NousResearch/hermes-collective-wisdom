"""Opt-in daily load counts of team-installed skills, for the team's usage view.

Off unless the owner sets the plugin setting ``usage_reporting`` to true; nothing
is registered otherwise. The hook only counts a load in memory. Matching, durable
counting and the upload run on a background thread, never on the turn's path.
Only skills installed through Collective Wisdom are reported, by their canonical
published id and installed content hash: never a local skill's name, path,
contents or usage. Gateway keeps one row per user, skill and UTC day, and a
resent row replaces the earlier count, so retries cannot double count.
"""
from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from .errors import WisdomNotFound
from .qualification import _host_skill_resolver
from .setup_lock import managed_operation_guard

SETTING = "usage_reporting"
UPLOAD_INTERVAL = 600.0
_STATE_KEY = "wisdom-usage-reports"
_LOCK = "\0wisdom-usage-reports"
_WINDOW_DAYS = 364  # Gateway accepts today and the preceding 364 UTC days.
_BATCH = 500
_MAX_COUNT = 1_000_000
logger = logging.getLogger(__name__)


def _day(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).date().isoformat()


def _loaded_directory(name: str) -> Path | None:
    """Respect Hermes's search precedence and refusal of ambiguous skills."""
    try:
        from tools.skills_tool import (  # pylint: disable=import-outside-toplevel
            locate_skill, skill_lookup_path_error, skill_search_dirs,
        )
    except ImportError:
        return _host_skill_resolver(name)  # Hosts predating public skill lookup.
    if skill_lookup_path_error(name):
        return None
    roots, _ = skill_search_dirs()
    error, directory, _ = locate_skill(name, None, roots)
    return directory if error is None else None


def _start(work: Callable[[], None]) -> None:
    """Run off the turn's thread, in the turn's context (profile scope included)."""
    context = contextvars.copy_context()
    threading.Thread(target=context.run, args=(work,), name="wisdom-usage-report",
                     daemon=True).start()


def _refused(exc: Exception) -> bool:
    """Gateway refused these rows for good: an unpublished reference or a malformed row."""
    return isinstance(exc, WisdomNotFound) or getattr(exc, "status", None) == 400


class UsageStore:  # pylint: disable=too-few-public-methods
    """Per-day counts and what was last sent, for one owner, in plugin state."""

    def __init__(self, state: Any, root: Path) -> None:
        self.state = state
        self.root = Path(root)

    @contextmanager
    def change(self, owner: dict[str, str]) -> Iterator[dict[str, Any]]:
        """One serialized read-modify-write; another owner's counts are discarded."""
        with managed_operation_guard(self.root, _LOCK, wait=True):
            value = self.state.get(_STATE_KEY)
            if (not isinstance(value, dict) or value.get("version") != 1
                    or value.get("owner") != owner or not isinstance(value.get("days"), dict)):
                value = {"version": 1, "owner": owner, "days": {}}
            yield value
            self.state.set(_STATE_KEY, value)


def _prune(value: dict[str, Any], today: str) -> None:
    """Keep today, and earlier days in the window with counts not yet sent."""
    oldest = (date.fromisoformat(today) - timedelta(days=_WINDOW_DAYS)).isoformat()
    for day in list(value["days"]):
        rows = value["days"][day]
        if not oldest <= day <= today or (
                day < today and all(row["count"] == row["sent"] for row in rows.values())):
            del value["days"][day]


def _add(value: dict[str, Any], counted: Counter[tuple[str, str, str]]) -> None:
    for (skill_id, day, content_hash), count in counted.items():
        row = value["days"].setdefault(day, {}).setdefault(skill_id, {"count": 0, "sent": 0})
        row["count"] += count
        row["content_hash"] = content_hash


def _settle(value: dict[str, Any], settled: list[dict[str, Any]]) -> None:
    for row in settled:
        stored = value["days"].get(row["day"], {}).get(row["skill_key"])
        if stored is not None:
            stored["sent"] = max(stored["sent"], row["count"])


def _unsent(value: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"skill_key": skill_id, "day": day, "count": min(row["count"], _MAX_COUNT),
             "content_hash": row["content_hash"]}
            for day, rows in sorted(value["days"].items())
            for skill_id, row in sorted(rows.items()) if row["count"] != row["sent"]]


class UsageReporter:  # pylint: disable=too-many-instance-attributes
    """Count loads of team-installed skills and upsert them to Gateway, best effort."""

    def __init__(  # pylint: disable=too-many-arguments
        self, runtime: Any, setting: Callable[[str, Any], Any], *,
        clock: Callable[[], float] = time.time, interval: float = UPLOAD_INTERVAL,
        resolver: Callable[[str], Path | None] = _loaded_directory,
        start: Callable[[Callable[[], None]], None] = _start,
    ) -> None:
        self.runtime = runtime
        self.setting = setting
        self.clock = clock
        self.interval = interval
        self.resolver = resolver
        self.start = start
        self.store = UsageStore(runtime.state, runtime.root)
        self._loads: Counter[tuple[str, str]] = Counter()
        self._lock = threading.Lock()
        self._running = False
        self._closed = False
        self._uploaded_at: float | None = None

    def enabled(self) -> bool:
        """The owner's current opt-in; any failure to read it is a no."""
        try:
            return self.setting(SETTING, False) is True and not self._closed
        except Exception:  # pylint: disable=broad-exception-caught
            return False

    def on_skill_lifecycle(self, **facts: Any) -> None:
        """Count one successful load in memory; no file, state or network work here."""
        name = facts.get("skill_name")
        if facts.get("action") != "loaded" or not isinstance(name, str) or not name:
            return
        if not self.enabled():
            return
        with self._lock:
            if self._closed:
                return
            self._loads[(name, _day(self.clock()))] += 1
            if self._running:
                return
            self._running = True
        self.start(self._drain)

    def close(self) -> None:
        """Stop counting; loads not yet recorded are dropped."""
        with self._lock:
            self._closed = True
            self._loads.clear()

    def _drain(self) -> None:
        """Record and report until no loads wait; a failure only skips this attempt."""
        while True:
            with self._lock:
                loads, self._loads = self._loads, Counter()
                if not loads or self._closed:
                    self._running = False
                    return
            try:
                if self.enabled():
                    self.flush(loads)
            except Exception:  # pylint: disable=broad-exception-caught
                logger.debug("Collective Wisdom usage report skipped", exc_info=True)

    def flush(self, loads: Counter[tuple[str, str]]) -> None:
        """Durably count team-skill loads, then upload unsent days when one is due."""
        service = self.runtime._service()  # pylint: disable=protected-access
        try:
            owner = service.native_owner()
            counted = self._team_loads(service.installed.installations(owner), loads)
            if not self.enabled():
                return
            today = _day(self.clock())
            with self.store.change(owner) as value:
                _add(value, counted)
                _prune(value, today)
                due = self._uploaded_at is None or self.clock() - self._uploaded_at >= self.interval
                rows = _unsent(value) if due else []
            if not rows:
                return
            self._uploaded_at = self.clock()
            settled = self._upload(service, rows)
            with self.store.change(owner) as value:
                _settle(value, settled)
                _prune(value, today)
        finally:
            self.runtime._close_service(service)  # pylint: disable=protected-access

    def _team_loads(
        self, installations: list[dict[str, Any]], loads: Counter[tuple[str, str]],
    ) -> Counter[tuple[str, str, str]]:
        """Keep loads Hermes resolved to an active Wisdom install; drop every other name."""
        targets = {}
        for row in installations:
            if (row.get("state") != "active"
                    or (row.get("target_provenance") or {}).get("kind") == "publisher_source"):
                continue  # An author's own published source is a local skill.
            try:
                targets[Path(row["target_path"]).resolve()] = row
            except (KeyError, TypeError, OSError):
                continue
        resolved: dict[str, Path | None] = {}
        counted: Counter[tuple[str, str, str]] = Counter()
        for (name, day), count in loads.items():
            if name not in resolved:
                found = self.resolver(name)
                resolved[name] = Path(found).resolve() if found is not None else None
            row = targets.get(resolved[name]) if resolved[name] is not None else None
            if row is not None:
                counted[(row["skill_id"], day, row["content_hash"])] += count
        return counted

    def _upload(self, service: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Rows Gateway accepted or refused for good; the rest wait for a later attempt."""
        settled: list[dict[str, Any]] = []
        for start in range(0, len(rows), _BATCH):
            if not self.enabled():
                break
            batch = rows[start:start + _BATCH]
            try:
                service.record_team_usage(batch, may_apply=self.enabled)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                if not _refused(exc):
                    break
                # One unpublished or taken-down skill refuses its whole batch.
                settled.extend(self._per_skill(service, batch))
                continue
            settled.extend(batch)
        return settled

    def _per_skill(self, service: Any, batch: list[dict[str, Any]]) -> list[dict[str, Any]]:
        settled: list[dict[str, Any]] = []
        by_skill: dict[str, list[dict[str, Any]]] = {}
        for row in batch:
            by_skill.setdefault(row["skill_key"], []).append(row)
        for rows in by_skill.values():
            if not self.enabled():
                break
            try:
                service.record_team_usage(rows, may_apply=self.enabled)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                if not _refused(exc):
                    break
            settled.extend(rows)
        return settled
