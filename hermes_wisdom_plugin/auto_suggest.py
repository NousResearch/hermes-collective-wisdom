"""Suggest sharing one of the owner's own skills after Hermes learns it.

Hermes reviews its own skills while it works (``skills.creation_nudge_interval``
tool calls, ``auxiliary.background_review``). When one of the owner's local skills
is created or patched in a session, or is used and ranks among the owner's top
skills, a later attended turn of that session may ask the session's own agent
whether the skill is worth sharing, the same way Hermes runs its background review:

- ``ctx.fork_session`` (``llm.session_fork``) first: a bounded background copy of
  the session agent sees the candidates and may call ``wisdom_share_suggestion``
  once, for one of them. That call records the suggestion; delivery starts when the
  fork has ended.
- ``ctx.side_question`` (``llm.side_question``) when the fork is unavailable, or the host
  refused it or could not start it (then until restart): one
  JSON verdict about the first candidate.
- Otherwise off.

A suggestion is shown as a card for that one pending suggestion with three choices. On a
host with ``ctx.post_card`` and the ``conversation.cards`` grant the card is posted into the
conversation directly, with no model turn (``card_delivery``). Otherwise it starts a turn in
the owner's private chat that asks the model to call ``wisdom_share_suggestion``, and the tool
shows the card. Only this plugin's own fork may propose a skill; the live
agent can only show a card that is already pending and cannot answer it. Nothing
is shared until the owner confirms the normal share review.

Cadence follows core's ``post_llm_call`` ``review_signals`` when the host sends
them (the skill review is due and background review is on); older hosts fall
back to counting tool calls against ``skills.creation_nudge_interval``.

Off unless every condition holds: the host has one of the two methods and the
user granted its capability; self-learning is on; the plugin setting
``auto_suggest`` is not false; the turn is the owner's
CLI, TUI or Desktop session or a private Slack or Telegram chat. At most
``auto_suggest_daily_limit`` (default 1) suggestions are shown per profile per
day, a skill revision is asked about once, and a skill the owner chose
"Don't ask again for this skill" for is not suggested again until they allow it. Once
the plugin starts unloading, no suggestion turn starts.

Install suggestions (``install_suggest``, on unless ``false``, read as ``auto_suggest`` is): the
same fork also sees the organization's Recommended team skills that are not installed here and
may call ``wisdom_install_suggestion`` once for one of them. The pick is shown as its own card
(``_deliver_install``: Not now, Install, Don't suggest this skill again; Install turns the card
into the install review) after the recommended row is reread, and recorded in a separate log
(``INSTALL_STATE_KEY``). The side question has no install path. Durable memory for installs
holds only what was shown and what the owner decided (Not now, Never): an entry the fork did
not pick is judged for that session only (in memory), and the install daily limit is checked
on due turns only, before a fork is started for the pool.
"""
# pylint: disable=too-many-lines

from __future__ import annotations

import copy
import json
import logging
from concurrent.futures import Future
import re
import secrets
import shlex
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, NamedTuple, Sequence

from .card_delivery import REFUSED as CARD_REFUSED
from .card_delivery import CardPoster
from .connection import daily_limit
from .delivery_fence import DeliveryFence
from .install_suggest import (
    INSTALL_DAILY_LIMIT_SETTING, INSTALL_DESKTOP_DIRECTIVE, INSTALL_KIND, INSTALL_POOL_LIMIT,
    INSTALL_PREFIX, INSTALL_STATE_KEY, INSTALL_TOOL, card_body, install_approval_prompt,
    install_chat_card_line, install_desktop_directive, install_lines, install_local_card,
    installs_enabled, split_install_target, suggestion_tool_parameters,
)
from .errors import WisdomError
from .session_fork import REFUSED, ForkRunner
from .setup_lock import managed_operation_guard
from .share_suggest import _inject, hermes_command
from .top_command import private_route
from .top_skills import clean_text, is_messaging

logger = logging.getLogger(__name__)

CAPABILITY = "llm.side_question"
FORK_CAPABILITY = "llm.session_fork"
# The plugin's auxiliary task for the fork; it inherits core's background review routing.
FORK_TASK = "hermes_collective_wisdom_share_suggest"
FORK_MAX_ITERATIONS = 4
# One more iteration when the fork may also call the install tool (two calls plus a closing line).
FORK_MAX_ITERATIONS_WITH_INSTALLS = 5
FORK_TIMEOUT = 300.0
FORK_CANDIDATES = 3
HOOKS = ("post_llm_call", "post_tool_call", "on_skill_lifecycle")
TOOL = "wisdom_share_suggestion"
SETTING = "auto_suggest"
DAILY_LIMIT_SETTING = "auto_suggest_daily_limit"

PENDING_TTL_SECONDS = 30 * 60
SIDE_QUESTION_TIMEOUT = 20.0
CLOSE_DELIVERY_WAIT = 5.0  # Unload waits this long for an inject the host already started.
NATIVE_PLATFORMS = frozenset({"slack", "telegram"})
LOCAL_SURFACES = frozenset({"cli", "tui", "desktop"})
_CREATED = frozenset({"created", "patched", "edited"})
_OWN_PROVENANCE = frozenset({"local", "agent_created"})
_STATE_KEY = "wisdom-auto-suggest"
_MAX_SESSIONS = 64
_MAX_DECISIONS = 200
_MAX_PENDING = 20
_NAME_LIMIT = 64
_REASON_LIMIT = 160
# A card shown in the Desktop chat stays open as long as a native review card.
CARD_TTL_SECONDS = 24 * 60 * 60
DESKTOP_DIRECTIVE = "wisdom-share"
# The Desktop plugin declares it renders the directive for this profile, renewed every few
# minutes. It lives in plugin state, not memory: the Desktop REST backend and the agent plugin
# are separate module instances.
DESKTOP_CHECK_IN_KEY = "wisdom-desktop-card"
DESKTOP_CHECK_IN_TTL = 10 * 60

TOOL_SCHEMA = {
    "name": TOOL,
    "description": (
        "Show the owner the Collective Wisdom card for a skill Hermes suggested sharing. "
        "Call it only when a Collective Wisdom message asks you to, with that exact skill "
        "name (and, in a Collective Wisdom background check, a one-line reason). It only "
        "displays a card: the owner chooses Share, Not now or Don't ask again for this "
        "skill on it. It never shares, uploads or publishes anything."
    ),
    "parameters": suggestion_tool_parameters(),
}


def host_supports(ctx: Any) -> bool:
    """Whether this Hermes can fork the session agent or ask it a side question."""
    return callable(getattr(ctx, "has_capability", None)) and (
        callable(getattr(ctx, "fork_session", None))
        or callable(getattr(ctx, "side_question", None)))


def host_forks(ctx: Any) -> bool:
    """Whether this Hermes offers ``ctx.fork_session`` (plugin session forks)."""
    return callable(getattr(ctx, "fork_session", None)) and callable(
        getattr(ctx, "has_capability", None))


def review_due(signals: Any) -> bool:
    """Core's skill-review cadence from ``post_llm_call``'s ``review_signals``.

    Due only when background review is on, the skill nudge interval is positive and
    core decided the skill review is due on this turn (the same flag its own review uses).
    A missing key, a value of another type or an unreadable mapping means not due.
    """
    if not isinstance(signals, Mapping):
        return False
    try:
        interval = signals.get("skill_nudge_interval", 0)
        enabled = signals.get("background_review_enabled", False)
        due = signals.get("skill_review_due", False)
    except Exception:  # pylint: disable=broad-exception-caught
        return False
    return (enabled is True and due is True and isinstance(interval, int)
            and not isinstance(interval, bool) and interval > 0)


def _not_viable(controller: "AutoSuggest", name: str, action: str, facts: Any,
                suppressed: bool) -> str | None:
    """Why ``name`` is not offered for a suggestion, or None when it is."""
    if suppressed or not isinstance(facts, dict):
        return "never for this skill" if suppressed else "not the owner's shareable skill"
    checks = (
        (bool(facts.get("shared")), "already shared"),
        (action not in _CREATED and facts.get("top") is not True, "only used, not a top skill"),
        (not facts.get("description") and controller.setting(
            "qualification.allow_model_review", None) is False, "no description"),
        (controller.store.seen(name, str(facts.get("content_hash") or "")),
         "this revision was already asked about"),
    )
    return next((why for failed, why in checks if failed), None)


def _now_iso(clock: Callable[[], float]) -> str:
    return datetime.fromtimestamp(clock(), timezone.utc).isoformat(timespec="seconds")


def _day(clock: Callable[[], float]) -> str:
    return _day_of(clock())


def _day_of(stamp: float) -> str:
    return datetime.fromtimestamp(stamp).date().isoformat()


def _counted_day(suggestion: Mapping[str, Any]) -> str | None:
    """The day a suggestion was counted against the daily limit, or None when unknown.

    Rows written before ``reserved_day`` existed were counted on the day they were created:
    that writer reserved and created in one step. Reading ``created_at`` back refunds that day,
    never today's quota for a suggestion counted on another day.
    """
    day = suggestion.get("reserved_day")
    if isinstance(day, str) and day:
        return day
    created = suggestion.get("created_at")
    if isinstance(created, (int, float)) and not isinstance(created, bool):
        return _day_of(float(created))
    return None


def _name(value: object) -> str:
    return clean_text(value, _NAME_LIMIT)


def _own_skill(facts: Mapping[str, Any]) -> str | None:
    """The skill name of a lifecycle fact about the owner's own local skill."""
    name = facts.get("skill_name")
    if not isinstance(name, str) or not name or ":" in name:
        return None  # Team installs are named "<org>:<skill>".
    return name if str(facts.get("provenance") or "") in _OWN_PROVENANCE else None


def _log_started(mode: str | None, candidates: Mapping[str, Any], installs_on: bool) -> None:
    pool = ", with the recommended pool" if installs_on and mode == "fork" else ""
    logger.info("Collective Wisdom suggestion check started (%s, %d skill(s)%s)",
                mode, len(candidates), pool)


class SuggestionStore:  # pylint: disable=too-many-public-methods
    """Durable choices and decisions in this profile's plugin state.

    ``key`` names the state entry: share suggestions (the default) are keyed by skill name and
    content hash; install suggestions (``INSTALL_STATE_KEY``) by Gateway skill id and recommended
    version. Each key has its own cross-process lock, so the two logs never mix or block each other.
    """

    def __init__(self, state: Any, root: Path, *, clock: Callable[[], float] = time.time,
                 key: str = _STATE_KEY):
        if state is None or not callable(getattr(state, "get", None)):
            raise TypeError("host PluginState is required")
        self.state = state
        self.root = Path(root)
        self.clock = clock
        self.key = key
        self._lock_name = "\0" + key

    def _load(self) -> dict[str, Any]:
        value = self.state.get(self.key)
        if not isinstance(value, dict) or value.get("version") != 1:
            value = {}
        return {
            "version": 1,
            "suppressed": dict(value.get("suppressed") or {}),
            "seen": dict(value.get("seen") or {}),
            "day": dict(value.get("day") or {}),
            "pending": dict(value.get("pending") or {}),
            "decisions": list(value.get("decisions") or [])[-_MAX_DECISIONS:],
        }

    @contextmanager
    def change(self) -> Iterator[dict[str, Any]]:
        """One serialized read-modify-write, shared with other processes of this profile."""
        with managed_operation_guard(self.root, self._lock_name, wait=True):
            value = self._load()
            yield value
            self.state.set(self.key, value)

    def snapshot(self) -> dict[str, Any]:
        """A detached copy of the stored state."""
        return copy.deepcopy(self._load())

    def _log(self, value: dict[str, Any], event: str, skill: str, **detail: Any) -> None:
        value["decisions"] = [*value["decisions"], {
            "at": _now_iso(self.clock), "event": event, "skill": skill,
            **{key: item for key, item in detail.items() if item is not None},
        }][-_MAX_DECISIONS:]

    def record(self, event: str, skill: str, **detail: Any) -> None:
        """Append one timestamped decision."""
        with self.change() as value:
            self._log(value, event, skill, **detail)

    # Suppression ("Never for this skill") and revisions already asked about.
    def suppressed(self, skill: str) -> bool:
        """Whether the owner chose Never for this skill."""
        return skill in self._load()["suppressed"]

    def allows(self, item, *, reserved=False):
        """Recheck explicit stops and any delivery claim in one read. Asked isn't dismissed."""
        data = self._load()
        if reserved and (item['expires_at'] <= self.clock()
                         or data['pending'].get(item['id']) != item):
            return False
        if self.key == INSTALL_STATE_KEY:
            key, revision = item['skill_id'], str(item['version'])
        else:
            key, revision = item.get('name') or item['skill'], item['content_hash']
        seen = data['seen'].get(key, {}).get(revision, {})
        return key not in data['suppressed'] and seen.get('outcome') != 'dismissed'

    def set_suppressed(self, skill: str, suppressed: bool, *, source: str,
                       label: str | None = None) -> bool:
        """Record or undo Never; return whether anything changed.

        ``label`` names the skill in the log when ``skill`` is a key the owner never sees (the
        install store is keyed by Gateway skill id; the log then carries the slug and the id).
        """
        with self.change() as value:
            changed = (skill in value["suppressed"]) != suppressed
            if suppressed:
                value["suppressed"].setdefault(skill, _now_iso(self.clock))
            else:
                value["suppressed"].pop(skill, None)
            self._log(value, "choice", label or skill, choice="never" if suppressed else "allow",
                      source=source, skill_id=skill if label else None)
            return changed

    def seen(self, skill: str, content_hash: str) -> bool:
        """Whether this exact revision was already asked about or dismissed."""
        return content_hash in (self._load()["seen"].get(skill) or {})

    def mark_seen(self, skill: str, content_hash: str, outcome: str) -> None:
        """Remember that this exact revision was asked about or dismissed."""
        with self.change() as value:
            revisions = dict(value["seen"].get(skill) or {})
            if revisions.get(content_hash, {}).get('outcome') == 'dismissed':
                return
            revisions[content_hash] = {"at": _now_iso(self.clock), "outcome": outcome}
            value["seen"][skill] = dict(list(revisions.items())[-20:])

    def forget_seen(self, skill: str, content_hash: str) -> None:
        """Undo an ``asked`` mark when no suggestion reached the owner."""
        with self.change() as value:
            revisions = dict(value["seen"].get(skill) or {})
            if (revisions.get(content_hash) or {}).get("outcome") == "asked":
                revisions.pop(content_hash)
            value["seen"][skill] = revisions

    def dismiss(self, skill: str, content_hash: str, *, source: str,
                label: str | None = None) -> None:
        """Don't share (or install): never suggest this exact revision (or version) again."""
        with self.change() as value:
            revisions = dict(value["seen"].get(skill) or {})
            revisions[content_hash] = {"at": _now_iso(self.clock), "outcome": "dismissed"}
            value["seen"][skill] = dict(list(revisions.items())[-20:])
            for row in value["pending"].values():
                if (row.get('skill_id', row.get('skill')) == skill
                        and str(row.get('version', row.get('content_hash'))) == content_hash
                        and row.get('state') in {
                            'pending', 'presented', 'preparing', 'connecting'}):
                    row["state"] = "dismissed"
            self._log(value, "choice", label or skill, choice="dismiss", source=source,
                      skill_id=skill if label else None, version=content_hash if label else None)

    # The daily limit and the no-retry-today fence after a failed delivery.
    def day_open(self, limit: int) -> bool:
        """Whether another suggestion may be shown today."""
        day = self._load()["day"]
        if day.get("date") != _day(self.clock):
            return limit > 0
        return not day.get("blocked") and int(day.get("shown") or 0) < limit

    def reserve_today(self, limit: int) -> str | None:
        """Atomically count one suggestion against today's limit; the day it was counted on, or
        ``None`` when the limit is reached. Give it back with ``unreserve`` on that same day."""
        with self.change() as value:
            today = _day(self.clock)
            day = value["day"] if value["day"].get("date") == today else {"date": today}
            if day.get("blocked") or int(day.get("shown") or 0) >= limit:
                return None
            value["day"] = {**day, "shown": int(day.get("shown") or 0) + 1}
            return today

    def block_today(self) -> None:
        """No more attempts today (delivery was denied or unavailable)."""
        with self.change() as value:
            today = _day(self.clock)
            day = value["day"] if value["day"].get("date") == today else {"date": today}
            value["day"] = {**day, "blocked": True}

    def unreserve(self, suggestion_id: str, day: str | None) -> None:
        """Undo a delivery that never started: drop its pending row and its count on ``day``
        (``None`` when the counted day is unknown: the row goes, no day is refunded)."""
        with self.change() as value:
            value["pending"].pop(suggestion_id, None)
            counted = value["day"]
            if day and counted.get("date") == day and int(counted.get("shown") or 0) > 0:
                value["day"] = {**counted, "shown": int(counted["shown"]) - 1}

    # Pending suggestions waiting for the model's tool call.
    def add_pending(self, suggestion: dict[str, Any]) -> None:
        """Store one suggestion for exactly one later tool call."""
        with self.change() as value:
            pending = {key: row for key, row in value["pending"].items()
                       if row.get("expires_at", 0) > self.clock()}
            pending[suggestion["id"]] = copy.deepcopy(suggestion)
            value["pending"] = dict(list(pending.items())[-_MAX_PENDING:])

    def set_pending_state(self, suggestion_id: str, state: str) -> None:
        """Move one pending suggestion to a final state."""
        with self.change() as value:
            row = value["pending"].get(suggestion_id)
            if isinstance(row, dict):
                row["state"] = state

    def claim_pending(self, skill: str, *, session_id: str, session_key: str) -> dict | None:
        """Take the one live suggestion for ``skill`` in this conversation, once."""
        with self.change() as value:
            for row in value["pending"].values():
                route = row.get("route") or {}
                same_conversation = (
                    bool(session_id) and row.get("session_id") == session_id
                    or bool(session_key) and route.get("session_key") == session_key
                )
                if (row.get("skill") == skill and row.get("state") == "pending"
                        and row.get("expires_at", 0) > self.clock() and same_conversation):
                    row["state"] = "presented"
                    return copy.deepcopy(row)
        return None

    def keep_open(self, suggestion_id: str, until: float) -> None:
        """Keep a shown card answerable until ``until`` (a Desktop chat card)."""
        with self.change() as value:
            row = value["pending"].get(suggestion_id)
            if isinstance(row, dict):
                row["expires_at"] = until

    def get(self, suggestion_id: str) -> dict[str, Any] | None:
        """One suggestion by id."""
        row = self._load()["pending"].get(suggestion_id)
        return copy.deepcopy(row) if isinstance(row, dict) else None

    def transition(self, suggestion_id: str, expected: str, state: str,
                   *, expected_row=None, **fields: Any) -> dict[str, Any] | None:
        """Move one suggestion from ``expected`` to ``state`` atomically; None when it was not
        in ``expected`` (already answered, or answered elsewhere)."""
        with self.change() as value:
            row = value["pending"].get(suggestion_id)
            if (not isinstance(row, dict) or row.get("state") != expected
                    or (expected_row is not None and row != expected_row)):
                return None
            row.update(fields, state=state)
            return copy.deepcopy(row)

    # The Desktop plugin's declaration that it renders the chat card for this profile.
    def desktop_check_in(self, *, ttl: float = DESKTOP_CHECK_IN_TTL) -> None:
        """Record that the Desktop card renderer is present, for ``ttl`` seconds."""
        self.state.set(DESKTOP_CHECK_IN_KEY, {"until": self.clock() + ttl})

    def desktop_card_ready(self) -> bool:
        """Whether the Desktop plugin declared, recently enough, that it renders the card."""
        value = self.state.get(DESKTOP_CHECK_IN_KEY)
        until = value.get("until") if isinstance(value, dict) else None
        return (isinstance(until, (int, float)) and not isinstance(until, bool)
                and until > self.clock())

    def latest(self, skill: str) -> dict[str, Any] | None:
        """The newest pending or shown suggestion for ``skill``."""
        rows = [row for row in self._load()["pending"].values()
                if row.get("skill") == skill and row.get("state") in {
                    "pending", "presented", "preparing", "connecting"}]
        return copy.deepcopy(max(rows, key=lambda row: row.get("created_at", 0))) if rows else None


def _why(candidate: Mapping[str, Any]) -> str:
    return {"created": "was just created", "patched": "was just improved",
            "edited": "was just improved"}.get(str(candidate.get("action")),
                                               "is one of my most used")


# How the owner's share card explains a suggestion: the lesson, not generic usefulness.
SHARE_REASON = ("the concrete lesson or method it captures and what it saves them working out "
                "from scratch, in plain words, not the skill name or general praise")


def verdict_prompt(candidate: Mapping[str, Any]) -> str:
    """A short structured question about one skill, from its local facts only."""
    return "\n".join((
        "Collective Wisdom check, answer with JSON only. One of my own Hermes skills "
        f"{_why(candidate)} in this session. Would teammates in my organization benefit if I "
        "shared it through Collective Wisdom? Answer no if it looks personal, specific to this "
        "machine or project, unfinished, or likely to contain secrets.",
        f"Skill: {_name(candidate.get('name'))}",
        f"Description: {clean_text(candidate.get('description')) or '(none)'}",
        f"Usage: {int(candidate.get('uses') or 0)} uses, {int(candidate.get('edits') or 0)} edits",
        f"If you answer true, write the reason for a teammate: {SHARE_REASON}.",
        'Reply with exactly: {"share": true or false, "reason": "<one short line>"}',
    ))


def fork_prompt(candidates: Sequence[Mapping[str, Any]],
                installs: Sequence[Mapping[str, Any]] | None = None) -> str:
    """The background fork's task: judge these skills, suggest at most one through each tool.

    ``candidates`` are the owner's own skills (share). ``installs`` is the org-recommended pool
    (``install_suggest.install_candidates``); empty or None keeps the share-only prompt byte for
    byte. Either section may be absent, never both (callers check).
    """
    lines = [
        "Collective Wisdom background check. This is not a message to reply to, and nothing "
        "here asks you to change files or run commands.",
    ]
    if candidates:
        lines.append("These are my own Hermes skills from this session:")
        lines.extend(
            f"- {_name(item.get('name'))}: {_why(item)}. "
            f"{clean_text(item.get('description')) or '(no description)'} "
            f"({int(item.get('uses') or 0)} uses, {int(item.get('edits') or 0)} edits)"
            for item in candidates
        )
    if installs:
        lines.append("These team skills are recommended by my organization and not installed "
                     "here:")
        lines.extend(install_lines(list(installs)))
    if candidates:
        lines.extend((
            "Using what you saw in this session, decide whether one of them would clearly help "
            "teammates in my organization if I shared it through Collective Wisdom. Skip any that "
            "look personal, specific to this machine or project, unfinished, or likely to contain "
            "secrets.",
            f"If one clearly qualifies, call {TOOL} once with its exact name as skill and a "
            f"one-line reason written for a teammate: {SHARE_REASON}. "
            "Call it at most once and for at most one skill; if none qualifies, "
            "call no tool. The tool only shows me a card to choose from; it never shares anything.",
        ))
    if installs:
        lines.extend((
            "Using what you saw in this session, decide whether one of the recommended team "
            "skills would clearly have helped the work in this session, or the work I am doing "
            "now. Judge from its name and description only.",
            f"If one clearly qualifies, call {INSTALL_TOOL} once with its exact name as skill and "
            "a one-line reason naming what in this session it would have helped with. Call it at "
            "most once and for at most one skill; if none qualifies, call no tool. The tool only "
            "shows me a card to choose from; it never installs anything.",
        ))
    lines.append("Finish with one short line.")
    return "\n".join(lines)


_JSON_OBJECT = re.compile(r"\{.*?\}", re.DOTALL)


def parse_verdict(answer: object) -> tuple[bool, str]:
    """Yes only for a JSON object whose ``share`` is the boolean true; anything else is no."""
    if not isinstance(answer, str) or not answer.strip():
        return False, ""
    for match in _JSON_OBJECT.finditer(answer):
        try:
            value = json.loads(match.group(0))
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict) and "share" in value:
            reason = value.get("reason")
            return value["share"] is True, clean_text(reason if isinstance(reason, str) else "",
                                                      _REASON_LIMIT)
    return False, ""


def approval_prompt(skill: str) -> str:
    """The injected user turn: ask for the card, never for a share."""
    return (
        f'Collective Wisdom: my skill "{skill}" may be worth sharing with my team. Call the '
        f'{TOOL} tool with skill "{skill}" so I can choose. Don\'t share, upload or publish '
        "anything yourself. After the tool returns, reply with one short sentence."
    )


def local_card(suggestion: Mapping[str, Any], profile: str = "default") -> str:
    """The text form of the card for the CLI, TUI and Desktop."""
    skill = _name(suggestion.get("skill"))
    quoted = shlex.quote(skill)
    lines = [f"Collective Wisdom: share {skill} with your team?", *card_body(suggestion)]
    lines.extend((
        "", "Choose one:",
        f"  Share: run `{hermes_command(profile)} wisdom share {quoted}` in your terminal",
        f"  Not now: /wisdom suggestions dismiss {quoted}",
        f"  Don't ask again for this skill: /wisdom suggestions never {quoted}",
    ))
    return "\n".join(lines)


def chat_card_line(suggestion: Mapping[str, Any]) -> str:
    """The text core records for a native Slack/Telegram card (shown to people, not the model)."""
    return (f"Hermes thinks {_name(suggestion.get('skill'))} could help your team. "
            "Share it with your team?")


def desktop_directive(suggestion_id: str) -> str:
    """The transcript line the Desktop plugin renders as this suggestion's card."""
    return f'::{DESKTOP_DIRECTIVE}{{id="{suggestion_id}"}}'


def self_learning_interval(load_config: Callable[[], Mapping[str, Any] | None]) -> int:
    """Core's skill-review interval, or 0 when self-learning is off or unreadable."""
    try:
        config = load_config() or {}
        skills = config.get("skills") or {}
        raw = skills.get("creation_nudge_interval", 10) if isinstance(skills, Mapping) else 10
        interval = 10 if isinstance(raw, bool) else int(raw)
        auxiliary = config.get("auxiliary") or {}
        review = auxiliary.get("background_review") if isinstance(auxiliary, Mapping) else None
        enabled = not isinstance(review, Mapping) or review.get("enabled", True) is not False
    except Exception:  # pylint: disable=broad-exception-caught
        return 0  # Unknown settings: stay off rather than guess self-learning is on.
    return interval if enabled and interval > 0 else 0


class InstallPool(NamedTuple):
    """Keep the listing and its cheap, live read-authority probe together."""
    read: Callable[[], list[dict[str, Any]]]
    binding: Callable[[], dict[str, Any]]

    def __call__(self):
        return self.read()


class AutoSuggest:  # pylint: disable=too-many-instance-attributes
    """Count, choose, ask and deliver; every dependency is injected."""

    def __init__(  # pylint: disable=too-many-arguments,too-many-locals
        self, *, store: SuggestionStore, side_question: Callable[..., Any] | None,
        has_capability: Callable[[str], bool], inject: Callable[..., Any] | None,
        setting: Callable[[str, Any], Any], self_learning: Callable[[], int],
        candidate: Callable[[str], dict[str, Any] | None],
        session: Callable[[], Mapping[str, str]],
        native_available: Callable[[str], bool],
        present: Callable[[dict[str, Any], str, dict[str, Any]], dict[str, Any]],
        profile: str = "default", profile_current: Callable[[], bool] = lambda: True,
        start: Callable[[Callable[[], None]], None] | None = None,
        clock: Callable[[], float] = time.time,
        fork_session: Callable[..., Any] | None = None, fork_task: str | None = None,
        plugin_id: str = "collective-wisdom", cards: CardPoster | None = None,
        install_pool: InstallPool | None = None,
        share_binding: Callable[[], dict[str, Any]] | None = None,
        install_store: SuggestionStore | None = None,
        install_current: Callable[..., bool] | None = None,
        present_install: Callable[[dict[str, Any], str, dict[str, Any]], dict[str, Any]] | None
        = None,
    ) -> None:
        self.store = store
        # Install suggestions: the org-recommended pool (``install_suggest``), their own log,
        # and the reread of one recommended row (still recommended at that version, still
        # not installed) before anything is kept or shown.
        self.install_pool = install_pool
        self.share_binding = share_binding
        self.install_current = install_current
        self.present_install = present_install  # The native install card (Slack/Telegram).
        self.install_store = install_store or SuggestionStore(
            store.state, store.root, clock=clock, key=INSTALL_STATE_KEY)
        self.side_question = side_question
        self.fork_session = fork_session
        self._forks = ForkRunner()
        self.fork_task = fork_task
        self.fork_origin = f"plugin_fork:{plugin_id}"
        self.has_capability = has_capability
        self.inject = inject
        self.cards = cards
        self.setting = setting
        self.self_learning = self_learning
        self.candidate = candidate
        self.session = session
        self.native_available = native_available
        self.present = present
        self.profile = profile
        self.profile_current = profile_current
        self.start = start or _thread
        self.clock = clock
        self._lock = threading.Lock()
        self._fence = DeliveryFence()  # No inject starts once close() has begun.
        self._sessions: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._offer: dict[str, Any] | None = None  # The running fork's candidates.
        self._busy = False
        self._closed = False
        # The host refused a fork (an older or differently configured core): ask by side
        # question from then on in this process. A restart tries the fork again.
        self._fork_refused = False

    def close(self) -> None:
        """Forget in-memory counters and cancel this plugin's forks; later hooks do nothing.

        No inject starts once close() has begun; it waits up to ``CLOSE_DELIVERY_WAIT`` seconds
        for one the host was already running (see DeliveryFence).
        """
        self._fence.shut()
        with self._lock:
            self._closed = True
            self._sessions.clear()
            self._offer = None
        cancelled = self._forks.cancel_all()
        if cancelled:
            logger.info("Collective Wisdom: cancelled %d suggestion fork(s) on unload", cancelled)
        if not self._fence.drain(CLOSE_DELIVERY_WAIT):
            logger.warning("Collective Wisdom: unloaded while the host was still injecting a "
                           "suggestion it received before unload")

    def available(self) -> bool:
        """Tool reachability for the host."""
        return not self._closed

    def mode(self) -> str | None:
        """How to ask: ``fork`` first, then ``side_question``, each only when granted.

        After the host refused a fork, the side question is used until the process restarts.
        """
        if (self.fork_session is not None and not self._fork_refused
                and self.has_capability(FORK_CAPABILITY)):
            return "fork"
        if self.side_question is not None and self.has_capability(CAPABILITY):
            return "side_question"
        return None

    def _session_state(self, session_id: str) -> dict[str, Any]:
        # ``judged``: the recommended (skill id, version) pairs a finished fork of this session
        # did not pick. In memory only: "no fit" is about this session's work, not the skill,
        # so another session of this profile is asked again (durable memory holds only what
        # was shown and what the owner decided).
        state = self._sessions.pop(session_id, None) or {"tools": 0, "candidates": {},
                                                          "judged": set()}
        self._sessions[session_id] = state
        while len(self._sessions) > _MAX_SESSIONS:
            self._sessions.popitem(last=False)
        return state

    # Hooks -------------------------------------------------------------------------------
    def on_skill_lifecycle(self, **facts: Any) -> None:
        """Remember the owner's own skills created, patched or used in a session."""
        action = str(facts.get("action") or "")
        name = _own_skill(facts)
        session_id = str(facts.get("session_id") or "")
        if (action not in _CREATED | {"loaded"} or name is None or not session_id
                or self._closed or not self.profile_current()):
            return
        with self._lock:
            candidates = self._session_state(session_id)["candidates"]
            if candidates.get(name) not in _CREATED:
                candidates[name] = action

    def on_tool_call(self, **facts: Any) -> None:
        """Count tool calls per session since the last suggestion check."""
        session_id = str(facts.get("session_id") or "")
        if not session_id or self._closed:
            return
        with self._lock:
            state = self._sessions.get(session_id)
            if state is not None:
                state["tools"] += 1

    def on_llm_call(self, **facts: Any) -> None:
        """Fire point: an attended turn that carries a side-question token."""
        token = facts.get("side_question_token")
        session_id = str(facts.get("session_id") or "")
        if (not isinstance(token, str) or not token or not session_id or self._closed
                or not self.profile_current()):
            return
        installs_wired = self._installs_on()  # Setting and wiring only: no state read yet.
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None and installs_wired:
                state = self._session_state(session_id)  # The pool alone can start a check.
            if state is None or (not state["candidates"] and not installs_wired) or self._busy:
                return
        if self.setting(SETTING, True) is False or not self._cadence_due(facts, state):
            return
        # Due: the install day (plugin state) is read now, after the cadence gate and before
        # any fork. A closed day means the pool is neither read nor judged, and the pool alone
        # cannot start a check.
        installs_on = installs_wired and self._install_day_open()
        with self._lock:
            if self._busy or (not state["candidates"] and not installs_on):
                return
            state["tools"] = 0
            candidates = dict(state["candidates"])
            self._busy = True
        try:
            route = self._route(facts)
            planned = self._plan_check(route, candidates, installs_on)
            if planned is None:
                self._release()
                return
            mode, candidates = planned
            _log_started(mode, candidates, installs_on)
            if mode == "fork":
                installs = installs_on
                self.start(lambda: self._fork_check(token, session_id, route, candidates,
                                                    installs=installs))
            else:
                self.start(lambda: self._check(token, session_id, route, candidates))
        except Exception:  # pylint: disable=broad-exception-caught
            self._release()
            logger.warning("Collective Wisdom suggestion check could not start", exc_info=True)

    def _plan_check(self, route: dict[str, Any] | None, candidates: dict[str, str],
                    installs_on: bool) -> tuple[str | None, dict[str, str]] | None:
        """The mode and the share candidates of a due check, or None (logged) when it does
        not start. Share candidates past the share day are held back, unseen: the fork
        judges the pool alone."""
        mode = None if route is None else self.mode()
        share_open = bool(candidates) and self.store.day_open(self._daily_limit())
        skip = self._skip_reason(route, mode, share_open, bool(candidates), installs_on)
        if skip is not None:
            logger.info("Collective Wisdom suggestion check skipped: %s", skip)
            return None
        if not share_open:
            candidates = {}  # Share has had its day; the fork judges the pool alone.
        return mode, candidates

    def _installs_on(self) -> bool:
        """Whether this check may also judge the org-recommended pool: the install tool was
        registered (the host wired a pool) and the setting is on now (``installs_enabled``;
        turning it off at runtime stops the pool reads, the registered tool only refuses)."""
        return self.install_pool is not None and installs_enabled(self.setting)

    def _install_day_open(self) -> bool:
        """Whether the install day is still open (a plugin state read): checked on due turns
        only, before any fork starts."""
        return self.install_store.day_open(self._daily_limit(INSTALL_DAILY_LIMIT_SETTING))

    @staticmethod
    def _skip_reason(route: dict[str, Any] | None, mode: str | None, share_open: bool,
                     candidates: bool, installs_on: bool) -> str | None:
        """Why a due check does not start, or None. Installs need the fork."""
        if route is None:
            return "not the owner's private chat or local session"
        if mode is None:
            return "no granted way to ask"
        if share_open or (installs_on and mode == "fork"):
            return None
        return "daily limit reached" if candidates else "install suggestions need the session fork"

    def _cadence_due(self, facts: Mapping[str, Any], state: dict[str, Any]) -> bool:
        """Core's review cadence when the host sends it; else this plugin's tool-call count.

        Signals the host sent but this plugin cannot read mean not due, never the counter.
        """
        signals = facts.get("review_signals")
        if signals is not None:
            return review_due(signals)
        interval = self.self_learning()
        with self._lock:
            return 0 < interval <= state["tools"]

    def _release(self) -> None:
        with self._lock:
            self._busy = False

    def _daily_limit(self, key: str = DAILY_LIMIT_SETTING) -> int:
        """The share (default) or install daily limit; an unreadable value is the default."""
        return daily_limit(self.setting, key)

    def _route(self, facts: Mapping[str, Any]) -> dict[str, Any] | None:
        """Where a suggestion may appear: the owner's local session or a private DM."""
        platform = str(facts.get("platform") or "").strip().casefold()
        surface = {key: str(value or "") for key, value in self.session().items()}
        if platform in NATIVE_PLATFORMS:
            if surface.get("platform", "").casefold() != platform:
                return None
            route = private_route(None, False, surface)
            if (route is None or not surface.get("user_id") or not surface.get("session_key")
                    or not self.native_available(platform)):
                return None
            return {**route, "platform": platform, **{key: surface.get(key, "") for key in (
                "chat_type", "chat_id", "user_id", "thread_id", "scope_id", "session_key")}}
        if platform in LOCAL_SURFACES and not is_messaging(surface):
            return {"kind": "local", "native": False, "platform": platform,
                    "session_key": surface.get("session_key", "")}
        return None

    # Background check --------------------------------------------------------------------
    def _check(self, token: str, session_id: str, route: dict[str, Any],
               candidates: dict[str, str]) -> None:
        try:
            self._ask(token, session_id, route, candidates)
        except Exception:  # pylint: disable=broad-exception-caught
            logger.warning("Collective Wisdom suggestion check failed", exc_info=True)
        finally:
            self._release()

    def _side_question_ready(self) -> bool:
        return self.side_question is not None and bool(self.has_capability(CAPABILITY))

    def _ask(self, token: str, session_id: str, route: dict[str, Any],
             candidates: dict[str, str], *, keep_on_silence: bool = False) -> None:
        """One side-question verdict about the first viable candidate; deliver when yes.

        ``keep_on_silence``: no answer leaves the skill pending for a later due turn instead
        of counting as "no" (used after a refused fork, which may have spent the token).
        """
        chosen = self._choose(session_id, candidates)
        if chosen is None:
            return
        name, content_hash = chosen["name"], chosen["content_hash"]
        self.store.record("candidate", name, action=chosen["action"],
                          content_hash=content_hash, session_id=session_id)
        self.store.mark_seen(name, content_hash, "asked")
        self.store.record("asked", name, content_hash=content_hash)
        try:
            ask = self.side_question
            prompt = verdict_prompt(chosen) if self._share_input(chosen) else None
            if not prompt or not self._share_input(chosen):
                self.store.forget_seen(name, content_hash)
                return
            answer = ask(token, prompt, timeout=SIDE_QUESTION_TIMEOUT) if ask is not None else None
        except Exception:  # pylint: disable=broad-exception-caught
            answer = None
        if answer is None and keep_on_silence:
            self.store.forget_seen(name, content_hash)
            self.store.record("not_asked", name, why="no_answer")
            with self._lock:
                if not self._closed:
                    pending = self._session_state(session_id)["candidates"]
                    if pending.get(name) not in _CREATED:
                        pending[name] = chosen["action"]
            return
        share, reason = parse_verdict(answer)
        self.store.record("verdict", name, share=share, reason=reason or None)
        if share:
            self._deliver(chosen, reason, session_id, route)

    def _choose(self, session_id: str, candidates: dict[str, str]) -> dict[str, Any] | None:
        """The first viable candidate, created or patched skills before used ones."""
        for found in self._viable(session_id, candidates, limit=1):
            return found
        return None

    def _viable(self, session_id: str, candidates: dict[str, str], *,
                limit: int) -> list[dict[str, Any]]:
        """Up to ``limit`` viable candidates, created or patched skills before used ones."""
        found: list[dict[str, Any]] = []
        ordered = sorted(candidates.items(), key=lambda item: item[1] not in _CREATED)
        for name, action in ordered:
            if len(found) >= limit:
                break
            suppressed = self.store.suppressed(name)
            facts = None if suppressed else self.candidate(name)
            why = _not_viable(self, name, action, facts, suppressed)
            viable = why is None
            if why is not None:
                logger.info("Collective Wisdom: %s not offered (%s, %s)", name, action, why)
            with self._lock:
                state = self._sessions.get(session_id)
                if state is not None and state["candidates"].get(name) == action:
                    state["candidates"].pop(name)  # Evaluated; a new fact re-adds it.
            if viable:
                assert isinstance(facts, dict)
                found.append({**facts, "name": name, "action": action})
        return found

    # Background fork -----------------------------------------------------------------------
    def _fork_check(self, token: str, session_id: str, route: dict[str, Any],
                    candidates: dict[str, str], *, installs: bool = False) -> None:
        """Fork the session agent over the viable candidates and the org-recommended pool; it may
        suggest one skill to share and one team skill to install (``installs``: the pool is
        read and judged on this check)."""
        offer: dict[str, Any] | None = None
        try:
            offered = self._viable(session_id, candidates, limit=FORK_CANDIDATES)
            pool = self._install_candidates(session_id) if installs else []
            if not offered and not pool:
                return
            offer = self._open_offer(session_id, route, offered, pool)
            outcome = self._run_fork(token, offer)
            self._settle(offer, outcome)
            self._deliver_picks(offer, session_id, route)
            if outcome == REFUSED and self._side_question_ready() and not self._closed:
                self._fork_refused = True
                logger.info("Collective Wisdom: the host refused the suggestion fork; "
                            "using the side question until restart")
                with self._lock:
                    offer["closed"] = True
                    if self._offer is offer:
                        self._offer = None
                if offer["skills"]:  # The side question has no install path.
                    self._ask(token, session_id, route, {
                        name: item["action"] for name, item in offer["skills"].items()},
                        keep_on_silence=True)
        except Exception:  # pylint: disable=broad-exception-caught
            logger.warning("Collective Wisdom suggestion fork failed", exc_info=True)
        finally:
            with self._lock:
                if offer is not None:
                    offer["closed"] = True
                if self._offer is offer:
                    self._offer = None
            self._release()

    def _open_offer(self, session_id: str, route: dict[str, Any], offered: list[dict[str, Any]],
                    installs: list[dict[str, Any]]) -> dict[str, Any]:
        """Log what the fork is asked about and open the offer its tool calls bind to."""
        for item in offered:
            self.store.record("candidate", item["name"], action=item["action"],
                              content_hash=item["content_hash"], session_id=session_id)
            self.store.record("asked", item["name"], content_hash=item["content_hash"],
                              via="fork")
        for item in installs:
            self.install_store.record("candidate", item["slug"], skill_id=item["skill_id"],
                                      version=item["version"], session_id=session_id)
            self.install_store.record("asked", item["slug"], skill_id=item["skill_id"],
                                      version=item["version"], via="fork")
        return {"session_id": session_id, "route": route, "suggested": None,
                "closed": False, "skills": {item["name"]: item for item in offered},
                "installs": {item["slug"]: item for item in installs},
                "install_suggested": None,
                "expires_at": self.clock() + PENDING_TTL_SECONDS}

    def _deliver_picks(self, offer: dict[str, Any], session_id: str,
                       route: dict[str, Any]) -> None:
        """After the fork ended: show the share pick, then the install pick."""
        with self._lock:
            suggested = offer["suggested"]
            install_suggested = offer["install_suggested"]
        if suggested is not None:
            self._deliver(offer["skills"][suggested], str(offer.get("reason") or ""),
                          session_id, route)
        if install_suggested is not None:
            self._deliver_install(offer["installs"][install_suggested],
                                  str(offer.get("install_reason") or ""), session_id, route)

    def _install_candidates(self, session_id: str) -> list[dict[str, Any]]:
        """The org-recommended pool for this check: the host's ranked list less what this
        session already judged, then the first ``INSTALL_POOL_LIMIT`` (so a skill ranked past
        the cap is offered once the ones ahead of it were judged), or nothing when off or
        unreadable."""
        if not self._installs_on() or self.install_pool is None or not self._install_day_open():
            return []
        try:
            pool = self.install_pool()
        except Exception:  # pylint: disable=broad-exception-caught
            logger.info("Collective Wisdom: the recommended pool could not be read; "
                        "no install suggestion this check", exc_info=True)
            return []
        with self._lock:
            state = self._sessions.get(session_id)
            judged = set(state["judged"]) if state is not None else set()
        return [dict(item) for item in pool if isinstance(item, Mapping)
                and isinstance(item.get("skill_id"), str) and isinstance(item.get("slug"), str)
                and (item["skill_id"], str(item.get("version"))) not in judged
                ][:INSTALL_POOL_LIMIT]

    def _share_input(self, item, *, reserved=False):
        if self._closed or not self.profile_current():
            return False
        try:
            current = (self.share_binding() == item.get('owner') if self.share_binding
                       else self._candidate_current(item))
            return (current and self._daily_limit() > 0
                    and self.store.allows(item, reserved=reserved))
        except Exception:  # pylint: disable=broad-exception-caught
            return False

    def _team_input(self, rows):
        """All candidates in one walk share a login. Never repeat the listing here."""
        if self._closed or not rows or self.install_pool is None or not self.profile_current():
            return False
        try:
            owner = self.install_pool.binding()
            return bool(owner and all(item.get('owner') == owner for item in rows)
                        and self._daily_limit(INSTALL_DAILY_LIMIT_SETTING) > 0)
        except Exception:  # pylint: disable=broad-exception-caught
            return False

    def _trim_offer(self, offer):
        offer['skills'] = {name: item for name, item in offer['skills'].items()
                           if self._share_input(item)}
        if not self._team_input(offer['installs'].values()):
            offer['installs'] = {}
        else:
            offer['installs'] = {slug: item for slug, item in offer['installs'].items()
                                 if self.install_store.allows(item)}
        # A local dismissal can land while the team binding is being refreshed.
        offer['skills'] = {name: item for name, item in offer['skills'].items()
                           if self.store.allows(item)}
        return len(offer['skills']) + len(offer['installs'])

    def _run_fork(self, token: str, offer: dict[str, Any]) -> str:
        """Run the fork with only this plugin's tool(s); its outcome (``refused`` when none ran).

        The install tool is named, and the prompt carries the pool, only when there is a pool:
        an empty pool keeps the share fork byte for byte.
        """
        # Narrow the tool allowlist and prompt together. Rebuild only on removal.
        count = self._trim_offer(offer)
        while count:
            installs = list(offer['installs'].values())
            prompt = fork_prompt(list(offer['skills'].values()), installs or None)
            remaining = self._trim_offer(offer)
            if remaining == count:
                break
            count = remaining
        else:
            return 'stale'
        with self._lock:
            self._offer = offer  # The host may call the tool synchronously.
        tools = (TOOL, INSTALL_TOOL) if installs else (TOOL,)
        return self._forks.run(
            self.fork_session, token, prompt,
            wait=FORK_TIMEOUT + 30.0, tools=tools,
            max_iterations=FORK_MAX_ITERATIONS_WITH_INSTALLS if installs else FORK_MAX_ITERATIONS,
            task=self.fork_task, timeout=FORK_TIMEOUT,
        )["outcome"]

    def _install_still_recommended(self, chosen: Mapping[str, Any]) -> bool:
        """Reread the recommended row: recommended at this exact version and not installed.

        No reread wired, or a failing one, means not current: nothing is kept or shown from a
        pool entry the Gateway cannot confirm.
        """
        if self.install_current is None or not self.profile_current():
            return False
        try:
            captured = (chosen['owner'],) if chosen.get('owner') else ()
            return self.install_current(
                str(chosen["skill_id"]), int(chosen["version"]), *captured) is True
        except Exception:  # pylint: disable=broad-exception-caught
            logger.info("Collective Wisdom: the recommended row could not be reread",
                        exc_info=True)
            return False

    def _drop_pick(self, chosen: Mapping[str, Any], session_id: str) -> None:
        """A pick the reread dropped: logged, and judged for this session (in memory) so the
        session does not fork and reread it again on every due turn. Nothing durable."""
        skill_id, version = chosen["skill_id"], int(chosen["version"])
        self.install_store.record("not_shown", chosen["slug"], skill_id=skill_id,
                                  version=version, why="not_recommended")
        with self._lock:
            if not self._closed:
                self._session_state(session_id)["judged"].add((skill_id, str(version)))

    def _deliver_install(self, chosen: dict[str, Any], reason: str, session_id: str,
                         route: dict[str, Any]) -> bool:
        """Show the fork's one install suggestion as a card, the way ``_deliver`` shows a share.

        The recommended row is reread first (a recommendation withdrawn or moved, or an install
        made meanwhile, drops the pick and judges it for this session), then the install day is
        reserved, then the card is posted (Desktop directive or text), sent natively
        (Slack/Telegram) or asked for with one injected turn. Only a shown card marks
        ``(skill_id, version)`` asked.
        """
        slug, skill_id, version = chosen["slug"], chosen["skill_id"], int(chosen["version"])
        if self._closed:
            return False
        if not self._install_still_recommended(chosen):
            self._drop_pick(chosen, session_id)
            return False
        reserved_day = self.install_store.reserve_today(
            self._daily_limit(INSTALL_DAILY_LIMIT_SETTING))
        if reserved_day is None:
            self.install_store.record("not_shown", slug, skill_id=skill_id, version=version,
                                      why="daily_limit")
            return False
        by_card = self._cards_ready(route)
        suggestion = {
            "id": secrets.token_urlsafe(12), "kind": INSTALL_KIND, "skill": slug,
            "skill_id": skill_id, "version": version, "reason": reason,
            "description": clean_text(chosen.get("description")),
            "session_id": session_id, "route": route,
            **({"owner": chosen["owner"]} if chosen.get("owner") is not None else {}),
            "state": "pending", "created_at": self.clock(), "reserved_day": reserved_day,
            "expires_at": self.clock() + PENDING_TTL_SECONDS,
        }
        if by_card:
            suggestion.update(state="presented", expires_at=self.clock() + (
                CARD_TTL_SECONDS if route.get("platform") == "desktop" else PENDING_TTL_SECONDS))
        self.install_store.add_pending(suggestion)
        if not self._delivery_current(suggestion) or not self._fence.enter():
            self.install_store.unreserve(suggestion["id"], reserved_day)
            self.install_store.record("not_shown", slug, why="unloaded")
            return False
        try:
            outcome = self._show_install(suggestion, route, by_card=by_card)
        finally:
            self._fence.leave()
        if outcome in {"delivering", "injected", "posted", "uncertain"}:
            if outcome == "injected":
                self.install_store.record("injected", slug, surface=route.get("platform"))
            elif outcome != "delivering":  # Posted: shown, so remembered.
                self.install_store.mark_seen(skill_id, str(version), "asked")
                self.install_store.record("shown", slug, skill_id=skill_id, version=version,
                                          surface=route.get("platform") or "local", via="card",
                                          uncertain=True if outcome == "uncertain" else None)
            return True
        self._not_delivered(self.install_store, suggestion, outcome)
        return False

    def _show_install(self, suggestion: dict[str, Any], route: dict[str, Any], *,
                      by_card: bool) -> str | None:
        """``_show`` for an install row: the card's words differ, the seams are the same."""
        outcome = CARD_REFUSED
        if by_card:
            assert self.cards is not None
            session_key = str(route["session_key"])
            if route.get("kind") != "messaging":
                desktop = route.get("platform") == "desktop"
                outcome = self.cards.post(
                    suggestion["id"], install_local_card(suggestion, self.profile),
                    session_key=session_key,
                    directive={"name": INSTALL_DESKTOP_DIRECTIVE,
                               "attrs": {"id": suggestion["id"]}} if desktop else None)
            else:
                outcome = self._present_install(suggestion, route)
        if outcome != CARD_REFUSED:
            return outcome
        if by_card and not self._fallback(self.install_store, suggestion):
            return 'stale'
        try:
            accepted = callable(self.inject) and _inject(
                self.inject, install_approval_prompt(suggestion["skill"]), route)
        except Exception:  # pylint: disable=broad-exception-caught
            accepted = False
        return "injected" if accepted else None

    def _present_install(self, suggestion: dict[str, Any], route: dict[str, Any]) -> str:
        """Queue the native install card; ``card_unavailable`` when no adapter can show it."""
        try:
            delivery = (self.present_install(route, suggestion["session_id"], suggestion)
                        if self.present_install is not None else None)
        except Exception:  # pylint: disable=broad-exception-caught
            delivery = None
        if not isinstance(delivery, dict) or delivery.get("state") != "queued":
            return "card_unavailable"
        self._watch_native(suggestion, delivery, by_card=True)
        return "delivering"

    def _settle(self, offer: dict[str, Any], outcome: str) -> None:
        """A finished fork judged every offered skill; an interrupted one judged none."""
        with self._lock:
            offer["closed"] = True
            suggested = offer["suggested"]
            install_suggested = offer.get("install_suggested")
        for name, item in offer["skills"].items():
            if name == suggested:
                continue
            if outcome == "ok":
                self.store.mark_seen(name, item["content_hash"], "asked")
                self.store.record("verdict", name, share=False, via="fork")
                continue
            self.store.record("not_asked", name, why=outcome)
            with self._lock:  # Ask again on a later due turn of this session.
                if not self._closed:
                    pending = self._session_state(offer["session_id"])["candidates"]
                    if pending.get(name) not in _CREATED:
                        pending[name] = item["action"]
        # Unpicked pool entries are judged for this session only (in memory); the pool is
        # re-read on every check, so an unjudged entry simply stays a candidate.
        for slug, item in (offer.get("installs") or {}).items():
            if slug == install_suggested:
                continue
            if outcome != "ok":
                self.install_store.record("not_asked", slug, why=outcome)
                continue
            self.install_store.record("verdict", slug, install=False, via="fork")
            with self._lock:
                if not self._closed:
                    self._session_state(offer["session_id"])["judged"].add(
                        (item["skill_id"], str(item["version"])))

    def _candidate_current(self, chosen: dict[str, Any]) -> bool:
        """Revalidate account and exact bytes after the model returns, before rendering."""
        if chosen.get("owner") is None:
            return True
        name = chosen.get('name') or chosen['skill']
        current = self.candidate(name) if self.profile_current() else None
        return (current is not None and current.get("owner") == chosen["owner"]
                and current.get("content_hash") == chosen["content_hash"])

    def _deliver(self, chosen: dict[str, Any], reason: str, session_id: str,
                 route: dict[str, Any]) -> bool:
        name, content_hash = chosen["name"], chosen["content_hash"]
        if self._closed or not self._candidate_current(chosen):
            return self._unloaded(name, content_hash)
        reserved_day = self.store.reserve_today(self._daily_limit())
        if reserved_day is None:
            self.store.forget_seen(name, content_hash)
            self.store.record("not_shown", name, why="daily_limit")
            return False
        by_card = self._cards_ready(route)
        suggestion = {
            "id": secrets.token_urlsafe(12), "skill": name,
            "description": clean_text(chosen.get("description")), "reason": reason,
            # Display-only usage evidence for the card; the model-visible text card omits it.
            "action": str(chosen.get("action") or ""), "uses": int(chosen.get("uses") or 0),
            "content_hash": content_hash, "session_id": session_id, "route": route,
            **({"owner": chosen["owner"]} if chosen.get("owner") is not None else {}),
            "state": "pending", "created_at": self.clock(), "reserved_day": reserved_day,
            "expires_at": self.clock() + PENDING_TTL_SECONDS,
        }
        if by_card:  # Answerable from the moment core may show it.
            suggestion.update(state="presented", expires_at=self.clock() + (
                CARD_TTL_SECONDS if route.get("platform") == "desktop" else PENDING_TTL_SECONDS))
        self.store.add_pending(suggestion)
        if not self._delivery_current(suggestion) or not self._fence.enter():
            self.store.unreserve(suggestion["id"], reserved_day)
            return self._unloaded(name, content_hash)
        try:
            outcome = self._show(suggestion, route, by_card=by_card)
        finally:
            self._fence.leave()
        if outcome in {"delivering", "injected"}:
            if outcome == "injected":
                self.store.record("injected", name, surface=route.get("platform"))
            return True  # A queued native send owns its final bookkeeping.
        if outcome in {"posted", "uncertain"}:
            self.store.record("shown", name, surface=route.get("platform") or "local",
                              via="card", uncertain=True if outcome == "uncertain" else None)
            return True
        self.store.forget_seen(name, content_hash)
        self._not_delivered(self.store, suggestion, outcome)
        return False

    @staticmethod
    def _not_delivered(store, row, outcome):
        """Refund a stopped offer. Only a transport failure blocks retries today."""
        if outcome == 'stale':
            store.unreserve(row['id'], _counted_day(row))
        else:
            store.set_pending_state(row['id'], 'undelivered')
            store.block_today()
        store.record('not_shown', row['skill'], why=outcome or 'injection_unavailable')

    def _cards_ready(self, route: Mapping[str, Any]) -> bool:
        """Whether this suggestion is posted as a card (no model turn) instead of a turn."""
        return (self.cards is not None and bool(route.get("session_key"))
                and self.cards.ready())

    def _delivery_current(self, row):
        if row.get('kind') == INSTALL_KIND:
            return self._team_input([row]) and self.install_store.allows(row, reserved=True)
        return self._share_input(row, reserved=True)

    def _fallback(self, store, row):
        """A refused card can become an injected turn only on the same live reservation."""
        until = min(row['expires_at'], self.clock() + PENDING_TTL_SECONDS)
        pending = store.transition(row['id'], 'presented', 'pending', expected_row=row,
                                   expires_at=until)
        return pending is not None and self._delivery_current(pending)

    def _show(self, suggestion: dict[str, Any], route: dict[str, Any], *,
              by_card: bool) -> str | None:
        """``posted``/``uncertain`` (a card, no model turn), ``injected`` (the older hosts'
        turn), ``card_unavailable`` or None (nothing reached the owner)."""
        outcome = self._post(suggestion, route) if by_card else CARD_REFUSED
        if outcome != CARD_REFUSED:
            return outcome
        if by_card and not self._fallback(self.store, suggestion):
            return 'stale'
        try:
            accepted = callable(self.inject) and _inject(
                self.inject, approval_prompt(suggestion["skill"]), route)
        except Exception:  # pylint: disable=broad-exception-caught
            accepted = False
        return "injected" if accepted else None

    def _post(self, suggestion: dict[str, Any], route: dict[str, Any]) -> str:
        """Show the card with no model turn: ``posted``, ``uncertain``, ``refused`` (core wrote
        nothing, so the turn may still be used) or ``card_unavailable`` (no native card)."""
        assert self.cards is not None
        session_key = str(route["session_key"])
        if route.get("kind") != "messaging":
            desktop = route.get("platform") == "desktop"
            return self.cards.post(
                suggestion["id"], local_card(suggestion, self.profile), session_key=session_key,
                directive={"name": DESKTOP_DIRECTIVE, "attrs": {"id": suggestion["id"]}}
                if desktop else None)
        # Slack/Telegram: core records a history line only after the native send succeeds.
        try:
            delivery = self.present(route, suggestion["session_id"], suggestion)
        except Exception:  # pylint: disable=broad-exception-caught
            delivery = None
        if not isinstance(delivery, dict) or delivery.get("state") != "queued":
            # No injection fallback: the tool would call this same unavailable presenter.
            return "card_unavailable"
        self._watch_native(suggestion, delivery, by_card=True)
        return "delivering"

    def _row_store(self, suggestion: Mapping[str, Any]) -> SuggestionStore:
        """The store a suggestion row lives in: install rows in the install store."""
        return self.install_store if suggestion.get("kind") == INSTALL_KIND else self.store

    def _watch_native(self, suggestion: dict[str, Any], delivery: dict[str, Any], *,
                      by_card: bool) -> None:
        """A queued send holds its reservation, but is not yet a shown card."""
        self._row_store(suggestion).set_pending_state(suggestion["id"], "delivering")
        completion = delivery.get("completion")
        if isinstance(completion, Future):
            completion.add_done_callback(
                lambda result: self._native_delivered(suggestion, result.result(), by_card=by_card))

    def _native_delivered(self, suggestion: dict[str, Any], outcome: str, *, by_card: bool) -> None:
        """Settle once from the supervised send. An unknown result never permits a retry."""
        identity, name = suggestion["id"], suggestion["skill"]
        install = suggestion.get("kind") == INSTALL_KIND
        store = self._row_store(suggestion)
        if outcome == "uncertain":
            return
        state = "presented" if outcome == "delivered" else "undelivered"
        if store.transition(identity, "delivering", state) is None:
            return
        if outcome != "delivered":  # Rows from before ``reserved_day``: see ``_counted_day``.
            store.unreserve(identity, _counted_day(suggestion))
            if not install:
                store.forget_seen(name, suggestion["content_hash"])
            store.block_today()
            store.record("not_shown", name, why="card_unavailable")
            return
        route = suggestion["route"]
        if install:  # Shown: this recommended version is remembered.
            store.mark_seen(str(suggestion["skill_id"]), str(suggestion["version"]), "asked")
        store.record("shown", name, surface=route.get("platform"), via="card" if by_card else None)
        if by_card and self._fence.enter():
            try:
                assert self.cards is not None
                line = install_chat_card_line(suggestion) if install else chat_card_line(suggestion)
                if self.cards.post(identity, line,
                                   session_key=str(route["session_key"])) == CARD_REFUSED:
                    logger.info("Collective Wisdom: the suggestion card was sent but not recorded "
                                "in the session history")
            finally:
                self._fence.leave()

    def _unloaded(self, name: str, content_hash: str) -> bool:
        """No turn after unload; the revision is asked about again after a reload."""
        self.store.forget_seen(name, content_hash)
        self.store.record("not_shown", name, why="unloaded")
        return False

    # Model tool ----------------------------------------------------------------------------
    def _check_pending(self, row, store):
        """The injected model turn may arrive after an owner, skill or policy change."""
        try:
            install = row.get('kind') == INSTALL_KIND
            key = row['skill_id'] if install else row['skill']
            limit = INSTALL_DAILY_LIMIT_SETTING if install else DAILY_LIMIT_SETTING
            if row.get('owner') and self._daily_limit(limit) and not store.suppressed(key):
                current = (self._install_still_recommended(row) if install
                           else self._candidate_current({**row, 'name': key}))
                if current and self._daily_limit(limit) and store.allows(row, reserved=True):
                    return
        except Exception:  # pylint: disable=broad-exception-caught
            pass
        store.unreserve(row['id'], _counted_day(row))
        if row.get('kind') != INSTALL_KIND:
            store.forget_seen(row['skill'], row['content_hash'])
        store.block_today()
        store.record('not_shown', row['skill'], why='stale')
        raise PermissionError('This suggestion is no longer current.')

    def tool(self, args: dict[str, Any], **kwargs: Any) -> str:
        """In this plugin's fork, suggest one offered skill; live, show its pending card."""
        skill = _name(args.get("skill"))
        origin = kwargs.get("turn_origin")
        if origin is not None:
            raw = args.get("reason")
            reason = clean_text(raw, _REASON_LIMIT) if isinstance(raw, str) else ""
            return self._suggest(skill, reason, str(origin), str(kwargs.get("session_id") or ""))
        suggestion: dict[str, Any] | None = None
        if skill and not self._closed:
            suggestion = self.store.claim_pending(
                skill, session_id=str(kwargs.get("session_id") or ""),
                session_key=str(self.session().get("session_key") or ""),
            )
        if not isinstance(suggestion, dict):
            raise PermissionError(
                "No Collective Wisdom suggestion is waiting for that skill in this conversation."
            )
        self._check_pending(suggestion, self.store)
        route = suggestion["route"]
        if route.get("kind") == "messaging":
            delivery = self.present(route, suggestion["session_id"], suggestion)
            if not isinstance(delivery, dict) or delivery.get("state") != "queued":
                self.store.set_pending_state(suggestion["id"], "undelivered")
                self.store.record("not_shown", skill, why="card_unavailable")
                raise PermissionError("The Collective Wisdom card could not be shown here.")
            self._watch_native(suggestion, delivery, by_card=False)
            return json.dumps({
                "status": "queued", "executed": False,
                "instruction": ("The Collective Wisdom card appears after your reply. Tell the "
                                "user in one short sentence; do not share anything yourself."),
            }, sort_keys=True)
        self.store.record("shown", skill, surface=route.get("platform") or "local")
        if route.get("platform") == "desktop" and self.store.desktop_card_ready():
            self.store.keep_open(suggestion["id"], self.clock() + CARD_TTL_SECONDS)
            return json.dumps({
                "status": "shown", "executed": False,
                "card": desktop_directive(suggestion["id"]),
                "instruction": ("Put the card line exactly as written alone on its own line of "
                                "your reply, and add one short sentence. Do not share anything "
                                "yourself; the user chooses on the card."),
            }, sort_keys=True)
        return json.dumps({
            "status": "shown", "executed": False, "card": local_card(suggestion, self.profile),
            "instruction": ("Show the user the card text exactly as written. Do not run any of "
                            "its commands; the user chooses."),
        }, sort_keys=True)

    def _offered(self, offer: dict[str, Any] | None, skill: str,
                 session_id: str) -> dict[str, Any] | None:
        """The facts of ``skill`` when the running fork may still suggest it; call locked."""
        if offer is None or self._closed or offer["closed"] or offer["suggested"] is not None:
            return None
        if offer["expires_at"] <= self.clock() or session_id not in {"", offer["session_id"]}:
            return None
        return offer["skills"].get(skill)

    def _suggest(self, skill: str, reason: str, origin: str, session_id: str) -> str:
        """The fork's one suggestion: record it; _fork_check delivers it after the fork."""
        if origin != self.fork_origin:
            raise PermissionError(
                "Only Collective Wisdom's own background check can suggest a skill.")
        with self._lock:
            offer = self._offer
            item = self._offered(offer, skill, session_id)
            if offer is None or item is None:
                raise PermissionError(
                    "Collective Wisdom can suggest only one of the skills it asked about, once.")
            offer["suggested"] = skill
            offer["reason"] = reason
        self.store.mark_seen(skill, item["content_hash"], "asked")
        self.store.record("verdict", skill, share=True, reason=reason or None, via="fork")
        # Delivery waits until the fork has ended (see _fork_check): a turn started from inside
        # the fork would inherit its context and cancel the fork that started it.
        return json.dumps({
            "status": "suggested", "executed": False,
            "instruction": "Done. Don't call this tool again; finish with one short line.",
        }, sort_keys=True)

    # Install suggestions (the org-recommended pool) ---------------------------------------------
    def install_tool(self, args: dict[str, Any], **kwargs: Any) -> str:
        """In this plugin's fork, suggest one team skill from the pool it was shown; live, show
        its pending card (the injected-turn hosts), never propose one."""
        skill = _name(args.get("skill"))
        origin = kwargs.get("turn_origin")
        if origin is None:
            return self._show_pending_install(skill, str(kwargs.get("session_id") or ""))
        if str(origin) != self.fork_origin:
            raise PermissionError(
                "Only Collective Wisdom's own background check can suggest a team skill.")
        raw = args.get("reason")
        reason = clean_text(raw, _REASON_LIMIT) if isinstance(raw, str) else ""
        session_id = str(kwargs.get("session_id") or "")
        with self._lock:
            offer = self._offer
            item = self._offered_install(offer, skill, session_id)
            if offer is None or item is None:
                raise PermissionError("Collective Wisdom can suggest only one of the recommended "
                                      "team skills it listed, once.")
            offer["install_suggested"] = skill
            offer["install_reason"] = reason
        # Not marked judged here: only a shown card is remembered (see _deliver_picks).
        self.install_store.record("verdict", skill, install=True, reason=reason or None,
                                  via="fork", skill_id=item["skill_id"], version=item["version"])
        return json.dumps({
            "status": "suggested", "executed": False,
            "instruction": "Done. Don't call this tool again; finish with one short line.",
        }, sort_keys=True)

    def _show_pending_install(self, skill: str, session_id: str) -> str:
        """The live model shows one pending install card for ``skill`` in this conversation."""
        suggestion: dict[str, Any] | None = None
        if skill and not self._closed:
            suggestion = self.install_store.claim_pending(
                skill, session_id=session_id,
                session_key=str(self.session().get("session_key") or ""))
        if not isinstance(suggestion, dict):
            raise PermissionError(
                "No Collective Wisdom install suggestion is waiting for that skill in this "
                "conversation.")
        self._check_pending(suggestion, self.install_store)
        route = suggestion["route"]
        if route.get("kind") == "messaging":
            delivery = self._present_install(suggestion, route)
            if delivery != "delivering":
                self.install_store.set_pending_state(suggestion["id"], "undelivered")
                self.install_store.record("not_shown", skill, why="card_unavailable")
                raise PermissionError("The Collective Wisdom card could not be shown here.")
            return json.dumps({
                "status": "queued", "executed": False,
                "instruction": ("The Collective Wisdom card appears after your reply. Tell the "
                                "user in one short sentence; do not install anything yourself."),
            }, sort_keys=True)
        self.install_store.mark_seen(str(suggestion["skill_id"]), str(suggestion["version"]),
                                     "asked")
        self.install_store.record("shown", skill, surface=route.get("platform") or "local")
        if route.get("platform") == "desktop" and self.store.desktop_card_ready():
            self.install_store.keep_open(suggestion["id"], self.clock() + CARD_TTL_SECONDS)
            return json.dumps({
                "status": "shown", "executed": False,
                "card": install_desktop_directive(suggestion["id"]),
                "instruction": ("Put the card line exactly as written alone on its own line of "
                                "your reply, and add one short sentence. Do not install anything "
                                "yourself; the user chooses on the card."),
            }, sort_keys=True)
        return json.dumps({
            "status": "shown", "executed": False,
            "card": install_local_card(suggestion, self.profile),
            "instruction": ("Show the user the card text exactly as written. Do not run any of "
                            "its commands; the user chooses."),
        }, sort_keys=True)

    def _offered_install(self, offer: dict[str, Any] | None, slug: str,
                         session_id: str) -> dict[str, Any] | None:
        """The pool entry for ``slug`` while the running fork may still pick it; call locked."""
        if (offer is None or self._closed or offer["closed"]
                or offer.get("install_suggested") is not None):
            return None
        if offer["expires_at"] <= self.clock() or session_id not in {"", offer["session_id"]}:
            return None
        return (offer.get("installs") or {}).get(slug)


def _thread(work: Callable[[], None]) -> None:
    """Ask off the turn thread: a side question blocks up to its timeout, a fork until done."""
    threading.Thread(target=work, name="wisdom-auto-suggest", daemon=True).start()


def suggestions_text(store: SuggestionStore, profile: str = "default",
                     plugin_id: str = "collective-wisdom",
                     install_store: SuggestionStore | None = None) -> str:
    """What Hermes suggested and decided, and how to undo Never (share, then installs)."""
    value = store.snapshot()
    command = hermes_command(profile)
    lines = ["Collective Wisdom: automatic share suggestions", ""]
    never = sorted(value["suppressed"])
    lines.append("Never suggested: " + (", ".join(never) if never else "none"))
    if never:
        lines.append("To allow one again: /wisdom suggestions allow <skill>")
    lines.extend(("", "Recent decisions:"))
    recent = [row for row in value["decisions"] if row.get("event") != "candidate"][-10:]
    lines.extend(f"  {row.get('at', '')[:16].replace('T', ' ')}  {row.get('skill')}  "
                 + _decision_label(row) for row in reversed(recent))
    if not recent:
        lines.append("  none yet")
    if install_store is not None:
        installs = install_store.snapshot()
        lines.extend(("", "Team skills Hermes suggested installing:"))
        named = {row.get("skill_id"): str(row.get("skill")) for row in installs["decisions"]
                 if row.get("event") == "choice" and row.get("skill_id")}
        never_install = sorted(named.get(skill_id, skill_id) for skill_id in installs["suppressed"])
        lines.append("Never suggested: " + (", ".join(never_install) if never_install
                                            else "none"))
        if never_install:
            lines.append("To allow one again: /wisdom suggestions allow install:<skill>")
        recent = [row for row in installs["decisions"]
                  if row.get("event") not in {"candidate", "asked"}][-10:]
        lines.extend(f"  {row.get('at', '')[:16].replace('T', ' ')}  {row.get('skill')}  "
                     + _install_decision_label(row) for row in reversed(recent))
        if not recent:
            lines.append("  none yet")
    lines.extend(("", "To turn suggestions off: "
                  f"{command} config set plugins.entries.{plugin_id}.settings.{SETTING} false"))
    return "\n".join(lines)


def _install_decision_label(row: Mapping[str, Any]) -> str:
    event = str(row.get("event") or "")
    if event == "verdict":
        return "Hermes said " + ("install" if row.get("install") else "no fit")
    if event == "choice":
        return {"install": "you chose Install", "dismiss": "you chose Not now",
                "never": "you chose Don't suggest this skill again",
                "allow": "you allowed suggestions again"}.get(str(row.get("choice")), event)
    return {"shown": "card shown", "injected": "suggested in chat", "installed": "installed",
            "not_installed": "not installed (" + str(row.get("why") or "unavailable") + ")",
            "not_shown": "not shown (" + str(row.get("why") or "unavailable") + ")",
            "not_asked": "check stopped (" + str(row.get("why") or "unavailable") + ")"}.get(
                event, event)


def _decision_label(row: Mapping[str, Any]) -> str:
    event = str(row.get("event") or "")
    if event == "verdict":
        return "Hermes said " + ("share" if row.get("share") else "don't share")
    if event == "choice":
        return {"share": "you chose Share", "dismiss": "you chose Not now",
                "never": "you chose Don't ask again for this skill",
                "allow": "you allowed suggestions again"}.get(str(row.get("choice")), event)
    return {"asked": "asked Hermes", "injected": "suggested in chat", "shown": "card shown",
            "not_shown": "not shown (" + str(row.get("why") or "unavailable") + ")",
            "not_asked": "check stopped (" + str(row.get("why") or "unavailable") + ")"}.get(
                event, event)


SUGGESTIONS_USAGE = (
    "Usage: /wisdom suggestions [list | dismiss <skill> | never <skill> | allow <skill>]; "
    "a team skill Hermes suggested installing is named install:<skill>"
)


def run_suggestions(  # pylint: disable=too-many-return-statements,too-many-arguments
    action: str, skill: str, store: SuggestionStore, *,
    current_hash: Callable[[str], str | None], profile: str = "default",
    plugin_id: str = "collective-wisdom", source: str,
    install_store: SuggestionStore | None = None,
    install_skill_id: Callable[[str], str | None] | None = None,
) -> str:
    """Read the log, or record Don't share / Never / allow for one skill.

    ``install:<slug>`` names a team skill Hermes suggested installing: its choices are written to
    the install store by Gateway skill id (``install_skill_id`` resolves a slug that has no
    suggestion row).
    """
    if action in {"", "list"}:
        return (suggestions_text(store, profile, plugin_id, install_store) if not skill
                else SUGGESTIONS_USAGE)
    install, skill = split_install_target(skill.strip())
    name = _name(skill)
    if action not in {"dismiss", "never", "allow"} or not name:
        return SUGGESTIONS_USAGE
    if install:
        if install_store is None:
            return SUGGESTIONS_USAGE
        return _run_install_suggestion(action, name, install_store, install_skill_id, source)
    if action == "never":
        store.set_suppressed(name, True, source=source)
        return (f"Hermes won't suggest sharing {name} again. "
                f"To undo: /wisdom suggestions allow {shlex.quote(name)}")
    if action == "allow":
        changed = store.set_suppressed(name, False, source=source)
        return (f"Hermes may suggest sharing {name} again." if changed
                else f"{name} wasn't blocked from suggestions.")
    latest = store.latest(name)
    content_hash = (latest or {}).get("content_hash") or current_hash(name)
    if not content_hash:
        return f"Couldn't find your local skill {name}. Nothing was changed."
    store.dismiss(name, str(content_hash), source=source)
    return f"Not shared. Hermes won't suggest this version of {name} again."


def _run_install_suggestion(action: str, slug: str, store: SuggestionStore,
                            resolve: Callable[[str], str | None] | None, source: str) -> str:
    """Not now / Never / allow for a team skill, keyed by its Gateway skill id."""
    latest = store.latest(slug)
    skill_id = str((latest or {}).get("skill_id") or "")
    if not skill_id and resolve is not None:
        try:
            skill_id = str(resolve(slug) or "")
        except Exception:  # pylint: disable=broad-exception-caught
            skill_id = ""
    if not skill_id:
        return f"Couldn't find a team skill {slug} in your organization. Nothing was changed."
    if action == "never":
        store.set_suppressed(skill_id, True, source=source, label=slug)
        for row in [latest] if latest else []:
            store.transition(str(row["id"]), "presented", "never")
        return (f"Hermes won't suggest installing {slug} again. "
                f"To undo: /wisdom suggestions allow {shlex.quote(INSTALL_PREFIX + slug)}")
    if action == "allow":
        changed = store.set_suppressed(skill_id, False, source=source, label=slug)
        return (f"Hermes may suggest installing {slug} again." if changed
                else f"{slug} wasn't blocked from install suggestions.")
    if latest is None:
        return f"No install suggestion for {slug} is open. Nothing was changed."
    store.dismiss(skill_id, str(latest.get("version")), source=source, label=slug)
    store.transition(str(latest["id"]), "presented", "dismissed")
    return f"Not installed. Hermes won't suggest this version of {slug} again."


SUGGESTIONS_COMMAND = "suggestions"
SUGGESTIONS_ACTIONS = ("list", "dismiss", "never", "allow")


def suggestions_refusal() -> str:
    """Refuse the suggestions log outside the owner's own sessions, naming no skill."""
    return ("Your Collective Wisdom suggestions are private. Open /wisdom suggestions in a "
            "private chat with Hermes; nothing was shown here.")


def suggestion_store(service: Any) -> SuggestionStore:
    """This profile's suggestion store, from an InvocationService."""
    return SuggestionStore(getattr(service, "_state"), Path(getattr(service, "root")))


def _service_hash(service: Any) -> Callable[[str], str | None]:
    def current(name: str) -> str | None:
        facts = service.share_candidate(name)
        return str(facts["content_hash"]) if isinstance(facts, dict) else None
    return current


def _service_install_skill_id(service: Any) -> Callable[[str], str | None]:
    def resolve(slug: str) -> str | None:
        detail = service.resolve_skill(slug)
        skill = detail.get("skill") if isinstance(detail, dict) else None
        identity = skill.get("id") if isinstance(skill, dict) else None
        return str(identity) if isinstance(identity, str) and identity else None
    return resolve


class _TeamLog(SuggestionStore):
    """Project only this login's team names. Never filter the backing store on write."""

    def __init__(self, service, binding):
        super().__init__(getattr(service, '_state'), service.root, key=INSTALL_STATE_KEY)
        self.binding = binding

    def latest(self, skill):
        row = super().latest(skill)
        return row if row and row.get('owner') == self.binding else None

    def snapshot(self):
        data = super().snapshot()
        visible = {(row['skill_id'], row['skill']) for row in data['pending'].values()
                   if row.get('owner') == self.binding}
        data['decisions'] = [row for row in data['decisions']
                             if (row.get('skill_id'), row.get('skill')) in visible]
        data['suppressed'] = {key: data['suppressed'][key] for key, _ in visible
                              if key in data['suppressed']}
        return data


def _service_run(service: Any, action: str, skill: str, source: str) -> str:
    profile = getattr(service, "profile", ("default", None))[0]
    try:
        binding = service.binding() if hasattr(service, 'binding') else None
    except WisdomError:
        binding = None
    result = run_suggestions(
        action, skill, suggestion_store(service), current_hash=_service_hash(service),
        profile=profile, plugin_id=getattr(service, "plugin_id", "collective-wisdom"),
        source=source,
        install_store=_TeamLog(service, binding) if binding else None,
        install_skill_id=_service_install_skill_id(service),
    )
    if binding and service.binding() != binding:
        raise PermissionError('The Nous account changed.')
    return result


def slash_suggestions(args: list[str], service: Any) -> str:
    """``/wisdom suggestions [action] [skill]`` in the owner's private session."""
    if len(args) > 2 or (args and args[0].casefold() not in SUGGESTIONS_ACTIONS):
        return SUGGESTIONS_USAGE
    action = args[0].casefold() if args else "list"
    return _service_run(service, action, args[1] if len(args) == 2 else "", "slash")


def run_suggestions_cli(args: Any, service: Any) -> int:
    """``hermes wisdom suggestions [action] [skill]``."""
    action = str(getattr(args, "suggestions_action", "") or "list")
    skill = str(getattr(args, "skill", "") or "")
    text = _service_run(service, action, skill, "cli")
    print(text)
    return 2 if text == SUGGESTIONS_USAGE else 0
