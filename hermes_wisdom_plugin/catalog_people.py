"""Display-only people facts for Desktop catalog rows.

The Gateway listing names a skill's creator only by user ID. The catalog list never
waits for a name: ``mark_viewer`` only says which rows are the viewer's own. Desktop
then asks for the names of the creators it is showing in a separate, optional read
(``resolve_names``), so a slow or unavailable Portal never holds the list and a name
read never walks the Gateway.

The Portal resolves an exact published version to its publisher's display name
(``publisher_names``): at most eight references per call and a small number of calls
a minute per user. A names read asks once per distinct, not-yet-known creator, for a
bounded number of batches, and caches the answers per account binding in this process.

A name is presentation only. It is never derived from an ID, never attributed to a
creator unless the Portal says that same person published the version, and never
authorizes anything. Lookup failures leave rows unnamed and pause further lookups
briefly so a rate-limited Portal is not asked again on every keystroke. An answer is
fenced against an owner change before it is remembered, so one organization's names
are never cached under another's binding.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable
import hashlib
import re
import threading
import time
from typing import Any

BATCH_SIZE = 8  # The Portal's per-call reference maximum.
MAX_BATCHES_PER_READ = 2
# Distinct creators one names read accepts; creators beyond the Portal budget are
# answered from the cache now and asked on a later read.
MAX_REFERENCES = 48
NAME_TTL_SECONDS = 600.0
RETRY_AFTER_SECONDS = 30.0
# (connect, read) seconds: a slow Portal must not hold the catalog for its full budget.
LOOKUP_TIMEOUT = (3, 4)
_MAX_BINDINGS = 16
_REFERENCE = re.compile(r"([A-Za-z0-9_-]{1,128})@([1-9][0-9]{0,15})@([!-~]{1,128})")
_MAX_VERSION = 9007199254740991

Lookup = Callable[[list[dict[str, Any]]], dict[tuple[str, int], dict[str, Any]]]


class PeopleNames:
    """Thread-safe ``binding -> user id -> display name`` memory with expiry."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._names: dict[Hashable, dict[str, tuple[float, str | None]]] = {}
        self._tried: dict[Hashable, dict[tuple[str, int], float]] = {}
        self._paused_until: dict[Hashable, float] = {}

    def known(self, binding: Hashable) -> dict[str, str | None]:
        """Fresh names for ``binding``; ``None`` means the person has no display name."""
        now = self._clock()
        with self._lock:
            names = self._names.get(binding, {})
            return {user: name for user, (at, name) in names.items()
                    if now - at <= NAME_TTL_SECONDS}

    def tried(self, binding: Hashable) -> set[tuple[str, int]]:
        """References already asked about recently, whatever the answer was."""
        now = self._clock()
        with self._lock:
            return {key for key, at in self._tried.get(binding, {}).items()
                    if now - at <= NAME_TTL_SECONDS}

    def paused(self, binding: Hashable) -> bool:
        """Whether a recent failure asks this binding to wait before looking up again."""
        with self._lock:
            return self._clock() < self._paused_until.get(binding, 0.0)

    def pause(self, binding: Hashable) -> None:
        """Hold further lookups for this binding after a failed or empty answer."""
        with self._lock:
            self._evict(binding)
            self._paused_until[binding] = self._clock() + RETRY_AFTER_SECONDS

    def learn(self, binding: Hashable, names: dict[str, str | None],
              tried: list[tuple[str, int]]) -> None:
        """Remember answered names and the references that were asked about."""
        now = self._clock()
        with self._lock:
            self._evict(binding)
            stored = self._names.setdefault(binding, {})
            for user, name in names.items():
                stored[user] = (now, name)
            asked = self._tried.setdefault(binding, {})
            for key in tried:
                asked[key] = now

    def _evict(self, binding: Hashable) -> None:
        bindings = set(self._names) | set(self._tried) | set(self._paused_until)
        if binding in bindings or len(bindings) < _MAX_BINDINGS:
            return
        for store in (self._names, self._tried, self._paused_until):
            store.clear()


SHARED_NAMES = PeopleNames()


def parse_references(values: list[str]) -> list[tuple[str, int, str]]:
    """``skill_id@version@creator`` request values; malformed ones are ignored.

    The creator is the Gateway's ``created_by_user_id`` from the row being shown. It
    only selects whose name to ask for: a name is still attributed to it only when the
    Portal says that user published the exact version.
    """
    parsed: list[tuple[str, int, str]] = []
    for value in values[:MAX_REFERENCES]:
        match = _REFERENCE.fullmatch(value) if isinstance(value, str) else None
        if match and int(match.group(2)) <= _MAX_VERSION:
            parsed.append((match.group(1), int(match.group(2)), match.group(3)))
    return parsed


def scope_token(binding: Hashable) -> str:
    """An opaque tag of the account binding, so Desktop never applies names across one."""
    return hashlib.sha256(repr(binding).encode()).hexdigest()[:24]


def _creator(row: dict[str, Any]) -> str | None:
    creator = row.get("created_by_user_id")
    return creator if isinstance(creator, str) and creator else None


def _one_per_creator(references, viewer) -> dict[str, tuple[str, int]]:
    chosen: dict[str, tuple[str, int]] = {}
    for skill_id, version, creator in references:
        if creator != viewer and creator not in chosen:
            chosen[creator] = (skill_id, version)
    return chosen


def _ask(lookup: Lookup, batch: list[tuple[str, int]]) -> dict[str, str | None]:
    try:
        resolved = lookup([{"skill_id": skill_id, "version": version}
                           for skill_id, version in batch])
    except Exception:  # pylint: disable=broad-exception-caught
        # Names are optional presentation; the caller fences ownership separately.
        return {}
    learned: dict[str, str | None] = {}
    for key in batch:
        answer = resolved.get(key) if isinstance(resolved, dict) else None
        publisher = answer.get("published_by_user_id") if isinstance(answer, dict) else None
        if isinstance(publisher, str) and publisher:
            name = answer.get("publisher_display_name")
            learned[publisher] = name.strip() or None if isinstance(name, str) else None
    return learned


def mark_viewer(rows: list[dict[str, Any]], *, viewer: str | None) -> list[dict[str, Any]]:
    """Copies of ``rows`` saying whether the viewer created each; sends nothing.

    Any incoming ``created_by_display_name`` is dropped: names reach Desktop only
    through ``resolve_names``.
    """
    marked = []
    for row in rows:
        result = {key: value for key, value in row.items() if key != "created_by_display_name"}
        creator = _creator(row)
        result["created_by_viewer"] = creator is not None and creator == viewer
        marked.append(result)
    return marked


def resolve_names(  # pylint: disable=too-many-arguments
    references: list[tuple[str, int, str]], *, viewer: str | None, lookup: Lookup,
    binding: Hashable, names: PeopleNames | None = None,
    fence: Callable[[], None] = lambda: None,
) -> list[dict[str, str]]:
    """Known display names of the creators in ``references``, asking the Portal for
    at most ``MAX_BATCHES_PER_READ`` batches of not-yet-asked ones.

    ``fence`` runs after every Portal answer and before anything is remembered; when
    it raises (the owner changed), the answer is discarded and the error propagates.
    """
    memory = names or SHARED_NAMES
    known = memory.known(binding)
    chosen = _one_per_creator(references, viewer)
    if not memory.paused(binding):
        tried = memory.tried(binding)
        pending = [key for creator, key in chosen.items()
                   if creator not in known and key not in tried]
        for start in range(0, min(len(pending), BATCH_SIZE * MAX_BATCHES_PER_READ), BATCH_SIZE):
            batch = pending[start:start + BATCH_SIZE]
            learned = _ask(lookup, batch)
            fence()
            if not learned:
                memory.pause(binding)
                break
            memory.learn(binding, learned, batch)
            known.update(learned)
    return [{"created_by_user_id": creator, "display_name": str(known[creator])[:200]}
            for creator in chosen if known.get(creator)]


def _published(item: object) -> bool:
    return (isinstance(item, dict) and isinstance(item.get("version"), int)
            and not isinstance(item.get("version"), bool) and item["version"] > 0
            and item.get("state") in (None, "published"))


def detail_row(detail: object) -> tuple[dict[str, Any], int | None] | None:
    """The detail's skill with publication dates, and its latest published version.

    The version is returned separately for the author lookup: the projected skill
    keeps the Gateway's own fields so install references are unchanged.
    """
    skill = detail.get("skill") if isinstance(detail, dict) else None
    if not isinstance(skill, dict):
        return None
    versions = detail.get("versions") if isinstance(detail.get("versions"), list) else []
    published = sorted((item for item in versions if _published(item)),
                       key=lambda item: item["version"])
    result = dict(skill)
    if not published:
        return result, None
    dates = [item.get("published_at") for item in published]
    if isinstance(dates[0], str) and dates[0]:
        result.setdefault("first_published_at", dates[0])
    if isinstance(dates[-1], str) and dates[-1]:
        result.setdefault("latest_published_at", dates[-1])
    return result, published[-1]["version"]
