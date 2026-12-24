"""Shared cell values for catalog listings rendered as tables (/wisdom browse)."""

from __future__ import annotations

import contextvars
import re
import threading
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any, Callable

DESCRIPTION_LIMIT = 80
TITLE_LIMIT = 60
AUTHOR_LIMIT = 40
PAGE_SIZE = 5
COLUMNS = ("Skill", "Author", "Updated", "Version", "Installed", "Description")
# The Portal resolves at most eight exact versions per publisher read.
AUTHOR_BATCH = 8
# The plugin-owned key a resolved author name is stored under; a Gateway value is dropped.
AUTHOR_KEY = "wisdom_author_name"
# Wall-clock wait for every author read of one view; past it the view shows no names.
AUTHOR_BUDGET_SECONDS = 3.0
_MINUTE, _HOUR, _DAY = 60, 3600, 86400


def flatten(value: object) -> str:
    """One line: every line break, control and format character becomes a space.

    Covers ``\\n``, ``\\r``, U+0085, U+2028 and U+2029 (``str.split`` whitespace)
    and every Unicode ``C*`` category, so a value never adds a physical row.
    """
    return " ".join(
        "".join(
            " " if unicodedata.category(character).startswith("C") else character
            for character in str(value or "")
        ).split()
    )


def one_line(value: object, limit: int = DESCRIPTION_LIMIT) -> str:
    """Collapse whitespace and controls to one line, trimmed with an ellipsis."""
    text = flatten(value)
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def newest_first(rows: list[dict]) -> list[dict]:
    """Most recently published first; undated rows keep their order after the dated ones."""
    def published(row: dict) -> str:
        return str(row.get("latest_published_at") or row.get("first_published_at") or "")
    return sorted(rows, key=published, reverse=True)


def readable_title(row: dict[str, Any]) -> str:
    """The display title: the editorial name, else the slug in words (the Portal's title).

    ``code-review`` reads ``Code Review``. Empty when the row names no skill.
    """
    name = row.get("editorial_name")
    if isinstance(name, str) and flatten(name):
        return one_line(name, TITLE_LIMIT)
    slug = row.get("slug")
    if not isinstance(slug, str):
        return ""
    words = [word[:1].upper() + word[1:] for word in re.split(r"[\s_-]+", flatten(slug)) if word]
    return one_line(" ".join(words), TITLE_LIMIT)


def _timestamp(value: object) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.timestamp() if parsed.tzinfo is not None else None


def published_at(row: dict[str, Any]) -> object:
    """When the listed version was published: the listing's latest, else the version's own."""
    return row.get("latest_published_at") or row.get("published_at")


def updated_cell(value: object, now: float | None = None) -> str:
    """How long ago a skill was last published, as the Portal's Updated column reads.

    ``-`` when the time is missing or not an offset-aware ISO timestamp; a calendar
    date (UTC) once it is four weeks old.
    """
    at = _timestamp(value)
    if at is None:
        return "-"
    elapsed = max(0.0, (time.time() if now is None else now) - at)
    for limit, unit, one, many in _AGES:
        if elapsed < limit:
            count = int(elapsed // unit) if unit else 0
            return (one if count <= 1 else many).format(count)
    date = datetime.fromtimestamp(at, timezone.utc)
    return f"{date:%b} {date.day}, {date.year}"


# (below this many seconds, counted in this unit, singular, plural) as the Portal words it.
_AGES = (
    (_MINUTE, 0, "Just now", "Just now"),
    (_HOUR, _MINUTE, "1 min ago", "{} min ago"),
    (_DAY, _HOUR, "1 hour ago", "{} hours ago"),
    (2 * _DAY, 0, "Yesterday", "Yesterday"),
    (7 * _DAY, _DAY, "{} days ago", "{} days ago"),
    (28 * _DAY, 7 * _DAY, "1 week ago", "{} weeks ago"),
)


def author_cell(row: dict[str, Any]) -> str:
    """The resolved author's display name, ``-`` when the Portal did not name one."""
    return one_line(row.get(AUTHOR_KEY), AUTHOR_LIMIT) or "-"


_REFERENCE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _author_reference(row: dict[str, Any]) -> tuple[str, int] | None:
    """The exact latest version a row lists, when the Portal could resolve its publisher."""
    skill_id = row.get("id") or row.get("skill_id")
    version = _positive(row.get("latest_version", row.get("version")))
    creator = row.get("created_by_user_id")
    if not isinstance(skill_id, str) or not _REFERENCE_ID.fullmatch(skill_id):
        return None
    if version is None or not isinstance(creator, str) or not creator:
        return None
    return skill_id, version


def _discovery_publishers(service: Any) -> Any:
    """The Portal publisher read under the caller's read access, owner-fenced.

    Uses only the discovery owner and read credentials, so browsing never needs a
    registered device or install access. A refused or failed read names nobody;
    an account change during the read fails closed.
    """
    owner = getattr(service, "discovery_owner", None)
    account = getattr(service, "account", None)
    client = getattr(service, "client", None)
    if not callable(owner) or account is None or client is None:
        return None
    from .errors import WisdomAuthError  # pylint: disable=import-outside-toplevel
    from .publisher_names import publisher_names  # pylint: disable=import-outside-toplevel

    def resolve(references: list[dict[str, Any]]) -> dict[Any, Any]:
        before = owner()
        try:
            names = publisher_names(account, references, session=getattr(client, "session", None))
        except WisdomAuthError:
            names = {}
        if owner() != before:
            raise WisdomAuthError("Collective Wisdom discovery owner changed")
        return names

    return resolve


def _lookup_names(resolve: Callable[..., Any], keys: list[tuple[str, int]]) -> dict[Any, Any]:
    """Read batches of eight until one fails or names nobody; an owner change propagates."""
    from .errors import WisdomAuthError  # pylint: disable=import-outside-toplevel

    names: dict[Any, Any] = {}
    for start in range(0, len(keys), AUTHOR_BATCH):
        chunk = keys[start:start + AUTHOR_BATCH]
        try:
            batch = resolve([{"skill_id": skill, "version": version} for skill, version in chunk])
        except WisdomAuthError:
            raise
        except Exception:  # pylint: disable=broad-exception-caught
            break
        if not isinstance(batch, dict) or not batch:
            break
        names.update(batch)
    return names


def _within_budget(lookup: Callable[[], dict[Any, Any]]) -> dict[Any, Any]:
    """Run the optional lookup, waiting at most ``AUTHOR_BUDGET_SECONDS`` for it.

    Names are a courtesy, so a stalled Portal never holds up the listing or its
    controls: past the budget the lookup is abandoned and every name stays unset,
    so a late answer can never be shown. A failure within the budget propagates.
    """
    outcome: dict[str, Any] = {}

    def run() -> None:
        try:
            outcome["names"] = lookup()
        except BaseException as exc:  # pylint: disable=broad-exception-caught
            outcome["error"] = exc

    context = contextvars.copy_context()
    worker = threading.Thread(target=context.run, args=(run,), daemon=True,
                              name="wisdom-author-lookup")
    worker.start()
    worker.join(AUTHOR_BUDGET_SECONDS)
    if worker.is_alive():
        return {}
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("names") or {}


def with_authors(
    service: Any, rows: list[dict[str, Any]], *, batches: int = 1,
) -> list[dict[str, Any]]:
    """Copies of ``rows`` carrying each creator's display name where the Portal resolves it.

    Best effort and bounded: at most ``batches`` Portal reads of eight exact versions,
    all within ``AUTHOR_BUDGET_SECONDS``.
    A name is kept only when the Portal's publisher of the listed version is the
    skill's creator, so an update published by someone else never re-attributes a
    skill. An account change still fails closed; any other failure leaves names unset.
    ``catalog_publishers`` on ``service`` replaces the Portal read (tests, other hosts).
    """
    result = [{key: value for key, value in row.items() if key != AUTHOR_KEY} for row in rows]
    resolve = getattr(service, "catalog_publishers", None)
    if not callable(resolve):
        resolve = _discovery_publishers(service)
    keys = list(dict.fromkeys(
        reference for row in result if (reference := _author_reference(row)) is not None
    ))[:max(0, batches) * AUTHOR_BATCH]
    if not callable(resolve) or not keys:
        return result
    names = _within_budget(lambda: _lookup_names(resolve, keys))
    for row in result:
        resolved = names.get(_author_reference(row))
        name = resolved.get("publisher_display_name") if isinstance(resolved, dict) else None
        if (isinstance(name, str) and flatten(name)
                and resolved.get("published_by_user_id") == row.get("created_by_user_id")):
            row[AUTHOR_KEY] = flatten(name)[:200]
    return result


def page_bounds(total: int, page: object) -> tuple[int, int]:
    """The requested page clamped into range, and the page count (at least one)."""
    count = max(1, -(-total // PAGE_SIZE))
    current = page if isinstance(page, int) and not isinstance(page, bool) else 0
    return min(max(current, 0), count - 1), count


def version_cell(value: object) -> str:
    """``v<N>`` for a positive published version, ``-`` when unknown."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return f"v{value}"
    return "-"


def _positive(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


_SIMPLE_CELLS = {"unmanaged_local": "Local copy", "removed": "Removed"}


def installed_cell(status: object) -> str:
    """Short, never-empty Installed column value from the advisory local status."""
    data = status if isinstance(status, dict) else {}
    state = data.get("state")
    if state == "installed":
        installed = _positive(data.get("installed_version"))
        latest = _positive(data.get("latest_version"))
        if installed is not None and latest is not None and latest > installed:
            return f"v{installed} (update to v{latest})"
        return "Yes"
    if state == "not_installed":
        return "No"
    if state in _SIMPLE_CELLS:
        return _SIMPLE_CELLS[state]
    text = data.get("text")
    if state is None and isinstance(text, str) and text.strip():
        return one_line(text, 40)
    return "Unknown"
