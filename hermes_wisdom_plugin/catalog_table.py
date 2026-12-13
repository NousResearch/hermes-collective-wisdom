"""Shared cell values for catalog listings rendered as tables (/wisdom browse)."""

from __future__ import annotations

import unicodedata

DESCRIPTION_LIMIT = 80
PAGE_SIZE = 5
COLUMNS = ("Skill", "Version", "Installed", "Description")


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


def team_usage(row: dict) -> int | None:
    """Team usage for "most used": how many teammates used the skill in the last 30 days.

    Gateway counts the other members (never the reader) and reports ``members_30d`` as null below
    its privacy minimum, which stays null here. A Gateway that predates member counts sends no
    ``members_30d``; its install count stands in. Both count people, never self-reported
    invocations, so one member can't top the ranking.
    """
    value = row["members_30d"] if "members_30d" in row else row.get("install_count")
    counted = isinstance(value, int) and not isinstance(value, bool)
    return value if counted and 0 <= value <= 9007199254740991 else None


def team_installs(row: dict) -> int | None:
    """How many installed the skill, whatever ``team_usage`` counts, for "most installed".

    Gateway always sends it, so a list can rank by installs where every member count is below
    the privacy minimum. A Hermes that predates the field drops it.
    """
    value = row.get("install_count")
    counted = isinstance(value, int) and not isinstance(value, bool)
    return value if counted and 0 <= value <= 9007199254740991 else None


def team_usage_unit(row: dict) -> str | None:
    """What ``team_usage`` counted for this row: ``members`` (distinct teammates), ``installs``
    (installations, so one person on three agents counts three), or None with no count."""
    if team_usage(row) is None:
        return None
    return "members" if "members_30d" in row else "installs"


def team_order(rows: list[dict]) -> list[dict]:
    """The team catalog's browse order: skills the team recommends first, then the rest, each by
    team usage (most first, uncounted last); the newest publication breaks ties."""
    def rank(row: dict) -> tuple[bool, int]:
        usage = team_usage(row)
        unrecommended = recommended_version(row.get("recommendation")) is None
        return unrecommended, -(-1 if usage is None else usage)
    return sorted(newest_first(rows), key=rank)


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


# The team's Recommended mark, worded and placed as the Portal does: beside a skill's name in
# listings whenever the team recommends any version of it; on a skill's detail only when it shows
# the recommended version, with ``recommended_line`` under the title otherwise.
RECOMMENDED_MARK = " · Recommended"


def recommended_version(recommendation: object) -> int | None:
    """The version a Gateway ``recommendation`` (on a listing row or skill detail) names."""
    return _positive(recommendation.get("version")) if isinstance(recommendation, dict) else None


def recommended_line(recommendation: object, shown: object) -> str:
    """The Portal's line under a skill's title when it shows a version the team doesn't recommend;
    empty when the team recommends none or recommends ``shown``."""
    recommended = recommended_version(recommendation)
    version = _positive(shown)
    if recommended is None or recommended == version:
        return ""
    if version is None:
        return f"Recommended version: V{recommended}."
    if version > recommended:
        return f"Recommended version: V{recommended}. V{version} is newer."
    return f"Recommended version: V{recommended}. You're viewing V{version}."


def recommended_heading(title: str, recommendation: object, shown: object) -> list[str]:
    """A skill detail's title line, marked Recommended when it shows the recommended version,
    else followed by the ``recommended_line`` naming that version."""
    version = _positive(shown)
    if version is not None and recommended_version(recommendation) == version:
        return [title + RECOMMENDED_MARK]
    line = recommended_line(recommendation, shown)
    return [title, line] if line else [title]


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
