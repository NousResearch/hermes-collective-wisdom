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


RECOMMENDED_MARK = " · Recommended"


def recommended_version(recommendation: object) -> int | None:
    """The version a Gateway ``recommendation`` (on a listing row or skill detail) names."""
    return _positive(recommendation.get("version")) if isinstance(recommendation, dict) else None


def recommended_line(recommendation: object, shown: object) -> str:
    """Explain when the team recommends another version."""
    recommended = recommended_version(recommendation)
    version = _positive(shown)
    if recommended is None or recommended == version:
        return ""
    label = f"Recommended version: V{recommended}."
    if version is None:
        return label
    if version > recommended:
        return f"{label} V{version} is newer."
    return f"{label} You're viewing V{version}."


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
