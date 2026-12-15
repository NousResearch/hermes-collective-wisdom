"""Install suggestions from the org-recommended pool.

The Gateway lists each skill with the org recommended tier's mark (``recommendation``: the
recommended version, who set it, when). This module turns one discovery read into the pool the
background suggestion fork may pick from: recommended, active, not installed here (not removed by
the user, no local skill of the same name), not chosen "Never" and not yet judged at this version,
and not declared for another platform. It also writes the pool's lines for the fork's prompt and
holds the fork's install tool contract. Nothing here reads the network or the session.
"""

from __future__ import annotations

import platform
import shlex
from typing import Any, Callable, Mapping

from .compatibility import _normalized_os
from .top_skills import clean_text

INSTALL_TOOL = "wisdom_install_suggestion"
INSTALL_SETTING = "install_suggest"
INSTALL_DAILY_LIMIT_SETTING = "install_suggest_daily_limit"
INSTALL_STATE_KEY = "wisdom-install-suggest"
INSTALL_POOL_LIMIT = 8
# The Desktop transcript directive the install card is rendered from (beside ``wisdom-share``).
INSTALL_DESKTOP_DIRECTIVE = "wisdom-install"
# ``/wisdom suggestions dismiss|never|allow install:<slug>``: the kind is explicit because a team
# slug and a local skill name can collide.
INSTALL_PREFIX = "install:"
INSTALL_KIND = "install"
# The pool's freshness bound on the shared listing cache (``listing_cache``): one Gateway walk
# per quarter hour per owner binding at most, however many due turns there are. The Wisdom
# tab keeps its own, shorter bound on the same stored walk.
INSTALL_LISTING_TTL_SECONDS = 15 * 60.0
_NAME_LIMIT = 64
_REASON_LIMIT = 160
_DESCRIPTION_LIMIT = 160
# Only these local states mean "the team skill is not here": installed, removed on purpose,
# a local skill of the same name and an unreadable status all keep a skill out of the pool.
_ABSENT = frozenset({"not_installed"})


def installs_enabled(setting: Callable[[str, Any], Any]) -> bool:
    """Whether install suggestions are on (``install_suggest``: on unless explicitly ``false``,
    exactly as ``auto_suggest`` is read, now that the card ships). One predicate for the tool's
    registration at load and for every check, so the fork never names a tool the session does
    not advertise.
    """
    return setting(INSTALL_SETTING, True) is not False



def suggestion_tool_parameters() -> dict[str, Any]:
    """The one argument shape both suggestion tools take: a skill name and a short reason."""
    return {
        "type": "object", "additionalProperties": False, "required": ["skill"],
        "properties": {
            "skill": {"type": "string", "minLength": 1, "maxLength": _NAME_LIMIT},
            "reason": {"type": "string", "maxLength": _REASON_LIMIT},
        },
    }


INSTALL_TOOL_SCHEMA = {
    "name": INSTALL_TOOL,
    "description": (
        "Show the owner the Collective Wisdom card for a team skill Hermes suggested installing. "
        "Call it only in a Collective Wisdom background check, with the exact skill name from "
        "the list of recommended team skills and a one-line reason naming what in this session "
        "it would have helped with. It only displays a card: the owner chooses Install, Not now "
        "or Don't suggest this skill again on it. It never installs, downloads or changes anything."
    ),
    "parameters": suggestion_tool_parameters(),
}


def local_os() -> str:
    """This machine's OS in the package manifest's vocabulary."""
    return _normalized_os(platform.system())


def _platform_hint(spec: object, local: str) -> bool:
    """False only when the recorded manifest names platforms and none is this machine.

    A hint, not a gate: Hermes gates on the package SKILL.md declarations, read at install
    review (``compatibility.evaluate``). An undeclared or unreadable spec passes.
    """
    if not isinstance(spec, Mapping):
        return True
    platforms = spec.get("platforms")
    if not isinstance(platforms, list) or not platforms:
        return True
    return any(isinstance(item, str) and _normalized_os(item) == local for item in platforms)


def _positive(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _candidate(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """The pool entry for one listing row, or None when the row is not a candidate."""
    recommendation = row.get("recommendation")
    status = row.get("installation_status")
    skill_id, slug = row.get("id"), row.get("slug")
    if not isinstance(recommendation, Mapping) or not isinstance(status, Mapping):
        return None
    version = _positive(recommendation.get("version"))
    named = isinstance(skill_id, str) and skill_id and isinstance(slug, str) and slug
    if not named or version is None:
        return None
    if row.get("state") != "active" or status.get("state") not in _ABSENT:
        return None
    installs = row.get("install_count")
    return {
        "skill_id": skill_id, "slug": clean_text(slug, _NAME_LIMIT), "version": version,
        "description": clean_text(row.get("author_description"), _DESCRIPTION_LIMIT),
        "set_at": str(recommendation.get("set_at") or ""),
        "install_count": installs if isinstance(installs, int) and not isinstance(installs, bool)
        else 0,
    }


def install_candidates(
    rows: Any, *, suppressed: Callable[[str], bool], seen: Callable[[str, str], bool],
    local_os: str, limit: int = INSTALL_POOL_LIMIT,  # pylint: disable=redefined-outer-name
) -> list[dict[str, Any]]:
    """The pool from one discovery read: most recently recommended first, then most installed.

    ``suppressed(skill_id)`` is the owner's Never; ``seen(skill_id, version)`` says this
    recommended version was already judged or dismissed. Both are keyed by Gateway skill id,
    never by name, so a team slug can never collide with a local skill's suggestion memory.
    """
    found: list[dict[str, Any]] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, Mapping):
            continue
        item = _candidate(row)
        if (item is None or not _platform_hint(row.get("system_spec"), local_os)
                or suppressed(item["skill_id"]) or seen(item["skill_id"], str(item["version"]))):
            continue
        found.append(item)
    found.sort(key=lambda item: (item["set_at"], item["install_count"]), reverse=True)
    return found[:max(int(limit), 0)]


def install_recommended(detail: Any, skill_id: str, version: int) -> bool:
    """Whether one reread Gateway detail (``{"skill": {...recommendation}, "installation_status"}``)
    still says: this skill, active, recommended at exactly ``version``, not installed here.

    The recheck before a card is shown and again on Install: a recommendation withdrawn or
    moved to another version, an archived skill or an install made meanwhile all answer False.
    """
    if not isinstance(detail, Mapping):
        return False
    skill = detail.get("skill")
    if not isinstance(skill, Mapping) or skill.get("id") != skill_id:
        return False
    item = _candidate({**skill, "installation_status": detail.get("installation_status")})
    return item is not None and item["version"] == version


def install_lines(candidates: list[Mapping[str, Any]]) -> list[str]:
    """The prompt lines for the pool: slug, recommended version, clipped description. No ids."""
    return [
        f"- {clean_text(item.get('slug'), _NAME_LIMIT)} (v{int(item.get('version') or 0)}): "
        f"{clean_text(item.get('description'), _DESCRIPTION_LIMIT) or '(no description)'}"
        for item in candidates
    ]


# The card's words, shared by every surface --------------------------------------------------------

def install_reference(suggestion: Mapping[str, Any]) -> str:
    """The exact ``<skill id>@v<version>`` the install review opens for this suggestion."""
    return f"{clean_text(suggestion.get('skill_id'), 512)}@v{int(suggestion.get('version') or 0)}"


def install_card_title(suggestion: Mapping[str, Any]) -> str:
    """\"Your team recommends <slug>\": the recommender's name is not on the listing (Q1)."""
    return f"Your team recommends {clean_text(suggestion.get('skill'), _NAME_LIMIT)}"


def card_body(suggestion: Mapping[str, Any]) -> list[str]:
    """The description and Hermes's reason lines a text card shows, each when present."""
    lines = []
    if suggestion.get("description"):
        lines.append(clean_text(suggestion["description"]))
    if suggestion.get("reason"):
        lines.append(f"Hermes's reason: {clean_text(suggestion['reason'], _REASON_LIMIT)}")
    return lines


def install_local_card(suggestion: Mapping[str, Any], profile: str = "default") -> str:
    """The text form of the install card for the CLI, TUI and Desktop."""
    from .share_suggest import hermes_command  # pylint: disable=import-outside-toplevel

    slug = clean_text(suggestion.get("skill"), _NAME_LIMIT)
    quoted = shlex.quote(INSTALL_PREFIX + slug)
    lines = [f"Collective Wisdom: {install_card_title(suggestion)}. Install it?",
             *card_body(suggestion)]
    lines.extend((
        "", "Choose one:",
        f"  Install: run `{hermes_command(profile)} wisdom install "
        f"{shlex.quote(install_reference(suggestion))}` in your terminal (the review shows the "
        "files and findings before anything is installed)",
        f"  Not now: /wisdom suggestions dismiss {quoted}",
        f"  Don't suggest this skill again: /wisdom suggestions never {quoted}",
    ))
    return "\n".join(lines)


def install_chat_card_line(suggestion: Mapping[str, Any]) -> str:
    """The text core records for a native Slack/Telegram install card."""
    return f"{install_card_title(suggestion)}. Install it?"


def install_approval_prompt(slug: str) -> str:
    """The injected user turn on hosts without cards: ask for the card, never for an install."""
    return (
        f'Collective Wisdom: my team recommends the skill "{slug}" and it may fit what I am '
        f'doing. Call the {INSTALL_TOOL} tool with skill "{slug}" so I can choose. Don\'t install, '
        "download or change anything yourself. After the tool returns, reply with one short "
        "sentence."
    )


def install_desktop_directive(suggestion_id: str) -> str:
    """The transcript line the Desktop plugin renders as this install suggestion's card."""
    return f'::{INSTALL_DESKTOP_DIRECTIVE}{{id="{suggestion_id}"}}'


def split_install_target(skill: str) -> tuple[bool, str]:
    """``install:<slug>`` -> (True, slug); anything else -> (False, skill)."""
    if skill.casefold().startswith(INSTALL_PREFIX):
        return True, skill[len(INSTALL_PREFIX):]
    return False, skill
