"""A shared team skill's lifecycle for the catalog: whether it is live, who may change that, and
the change itself.

What a viewer is offered follows the Portal's Manage menu rules; the Gateway stays the authority
on every read and transition.
The Gateway calls the discovery client has no method for are sent through that client's own
bounded transport and credentials.
"""
# JSON wire validation deliberately rejects coercion and bool-as-int.
# pylint: disable=unidiomatic-typecheck,protected-access
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from .catalog_deadline import check as deadline_check
from .catalog_status import CatalogInstallationStatus
from .client import MAX_CONTENT_RESPONSE_BYTES, SkillList, VersionContent
from .errors import WisdomAuthError, WisdomConflict, WisdomError, WisdomValidationError

ACTIONS = ("unpublish", "takedown", "restore", "publish")
# Publish asks for no reason, yet the Gateway records one for every transition.
PUBLISH_REASON = "Published again from Hermes Desktop"
_STATUS = {"active": "active", "archived": "unpublished", "taken_down": "taken_down"}
_ROUTE = {"unpublish": "unpublish", "takedown": "takedown", "restore": "restore",
          "publish": "restore"}
_RESULT = {"unpublish": "archived", "takedown": "taken_down", "restore": "active",
           "publish": "active"}
_PAGE = "100"  # the Gateway's page maximum
_SEARCHED = ("slug", "author_description", "created_by_user_id", "created_by_display_name",
             "author_name", "author")
_MAX_PAGES = 100
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MAX_INT = 9007199254740991


class PermissionDenied(Exception):
    """This viewer may not make the requested change to the skill."""


class SkillChanged(Exception):
    """The skill is no longer in the state the requested change starts from."""


def milliseconds(value):
    """A Gateway ISO 8601 instant as integer milliseconds since the epoch, else None."""
    if type(value) is not str:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    result = (moment - _EPOCH) // timedelta(milliseconds=1)
    return result if 0 <= result <= _MAX_INT else None


def plain(value, limit, *, lines=False):
    """Backend text as plain display text of 1 to ``limit`` characters, else None.

    Control characters become spaces (``lines`` keeps line breaks and tabs) and longer text is
    cut, so one unusual value never invalidates the whole answer.
    """
    if type(value) is not str:
        return None
    kept = "\n\t" if lines else ""
    text = "".join(
        " " if (ord(char) < 32 or 127 <= ord(char) < 160) and char not in kept else char
        for char in value
    ).strip()[:limit].strip()
    try:
        text.encode("utf-8")
    except UnicodeError:
        return None
    return text or None


def manage_actions(state, retired_by, mine, who):
    """What the Portal's Manage menu offers this viewer for a skill in ``state``.

    An admin may unpublish and take down a live skill, publish an unpublished one, and restore
    or unpublish a taken-down one. An author may unpublish their own live skill and publish it
    again when they were the one who unpublished it. Everyone else is offered nothing. The
    Portal's Restore of an unpublished skill is ``publish`` here.
    """
    back = "publish" if state == "archived" else "restore"
    if who.admin:
        offered = {"unpublish": state != "archived", "takedown": state == "active",
                   back: state != "active"}
    elif mine and who.publishes:
        offered = {"unpublish": state == "active",
                   back: state == "archived" and retired_by == "author"}
    else:
        offered = {}
    return [action for action in ACTIONS if offered.get(action)]


def _retired_by(skill):
    """Who made the skill not live, as the Gateway reports it; None for a live skill."""
    value = skill.get("retired_by")
    retired = skill.get("state", "active") != "active"
    return value if retired and value in ("author", "admin") else None


def _mine(skill, who):
    return bool(who.account) and skill.get("created_by_user_id") == who.account


def entry_fields(row, who):
    """An entry's lifecycle facts from a Gateway listing row or skill detail.

    The reason and time describe why the skill is not live, so a live skill carries neither.
    """
    state = row.get("state", "active")
    if state not in _STATUS:
        raise WisdomValidationError("unknown team skill state")
    live = state == "active"
    retired_by, mine = _retired_by(row), _mine(row, who)
    return {
        "status": _STATUS[state], "status_by": retired_by,
        "status_reason": None if live else plain(row.get("status_reason"), 1024, lines=True),
        "status_changed_at_ms": None if live else milliseconds(row.get("status_changed_at")),
        "mine": mine, "manage": manage_actions(state, retired_by, mine, who),
    }


def listed_version(row, version):
    """What a listing row knows about ``version``: its date and requirements when it is the
    latest version, because a row describes that one only."""
    if version is None or version != row.get("latest_version"):
        return {"version": version}
    return {"version": version, "published_at": row.get("latest_published_at"),
            "system_spec": row.get("system_spec")}


def detail_row(detail):
    """A listing-shaped row from a skill detail and its latest version. A detail holds no usage
    count, so only a listing row carries one."""
    latest = (detail.get("latest_version_detail") or {}).get("version") or {}
    return {**detail["skill"], "installation_status": detail.get("installation_status"),
            "latest_version": latest.get("version"),
            "latest_published_at": latest.get("published_at"),
            "author_description": latest.get("author_description"),
            "system_spec": latest.get("system_spec")}


def _walk(client, listing):
    """Every page of one Gateway skill listing (bounded pages, no repeated cursor)."""
    rows, cursor, seen = [], None, set()
    for _page in range(_MAX_PAGES):
        deadline_check()
        params = {**listing, "limit": _PAGE}
        if cursor is not None:
            params["cursor"] = cursor
        page = client._request("skills", model=SkillList, params=params)
        rows.extend(item.model_dump(mode="json") for item in page.skills)
        cursor = page.next_cursor
        if not cursor:
            return rows
        if cursor in seen:
            raise WisdomValidationError("Gateway returned a repeated Team Skills listing cursor")
        seen.add(cursor)
    raise WisdomValidationError("Team Skills listing exceeded the page limit")


def _installed(service, owner, rows):
    """Add each row's local installation status, as discovery does for the live listing."""
    status = CatalogInstallationStatus(service.installed, owner, service.profile[1]).for_skill
    return [{**row, "installation_status":
             status(row.get("id"), row.get("slug"), row.get("latest_version"))} for row in rows]


def inactive_skills(service, owner, who, query=""):
    """The skills that are not live and that this viewer may see, latest change first.

    A member sees their own unpublished skills; an admin sees every unpublished and taken-down
    skill. The Gateway decides: a listing it refuses this viewer adds nothing.
    """
    listings = ([{"state": "archived"}, {"state": "taken_down"}] if who.admin
                else [{"state": "archived", "mine": "true"}])
    rows = []
    for listing in listings:
        try:
            rows.extend(_walk(service.client, listing))
        except WisdomAuthError as exc:
            if exc.status != 403:
                raise
    needle = query.strip().casefold()
    if needle:  # the same local match discovery applies to the live listing
        rows = [row for row in rows
                if any(needle in str(row.get(field) or "").casefold() for field in _SEARCHED)]
    rows.sort(key=lambda row: str(row.get("status_changed_at") or ""), reverse=True)
    return _installed(service, owner, rows)


def listed_skill(service, owner, who, skill, state):
    """The skill's own listing row in ``state`` (only a listing row carries the usage count).

    None when the Gateway's first page of slug matches does not hold it or cannot be read.
    """
    listing = {"state": state, "q": skill["slug"], "limit": _PAGE}
    if state != "active" and not who.admin:
        listing["mine"] = "true"
    try:
        page = service.client._request("skills", model=SkillList, params=listing)
    except WisdomError:
        return None
    rows = [row for row in (item.model_dump(mode="json") for item in page.skills)
            if row.get("id") == skill["id"] and row.get("state") == state]
    return _installed(service, owner, rows)[0] if rows else None


def _permitted(action, skill, who):
    """The Gateway's permission rule, which it applies before any state conflict."""
    if who.admin:
        return True
    if action == "takedown" or not (_mine(skill, who) and who.publishes):
        return False
    state = skill.get("state")
    return state == "active" or (state == "archived" and skill.get("retired_by") == "author")


def transition(client, skill, action, reason, who):
    """Make one lifecycle change and return the skill's new Gateway state.

    The viewer must be offered ``action`` for the state just read, and the Gateway applies it
    only at that lifecycle generation. A refusal is ``PermissionDenied``; a skill that is no
    longer in the expected state is ``SkillChanged``. Nothing is written in either case.
    """
    state = skill.get("state")
    if state not in _STATUS:
        raise WisdomValidationError("unknown team skill state")
    if action not in manage_actions(state, _retired_by(skill), _mine(skill, who), who):
        raise SkillChanged() if _permitted(action, skill, who) else PermissionDenied()
    generation = skill.get("takedown_generation")
    if type(generation) is not int or generation < 0:
        raise WisdomValidationError("Team skill lifecycle generation is unavailable")
    try:
        client._request(
            f"skills/{quote(skill['id'], safe='')}/{_ROUTE[action]}", model=None, method="POST",
            json_body={"reason": PUBLISH_REASON if action == "publish" else reason,
                       "takedown_generation": generation},
        )
    except WisdomConflict as exc:
        raise SkillChanged() from exc
    except WisdomAuthError as exc:
        if exc.status == 403:
            raise PermissionDenied() from exc
        raise
    return _RESULT[action]


def raw_content(client, skill_id, version):
    """The exact files of a version of a skill that is not live, hash-verified.

    The install route serves live skills only. The Gateway's read-only copy route also serves
    an unpublished skill to its readers and a taken-down one to an admin.
    """
    response = client._request(
        f"skills/{quote(skill_id, safe='')}/versions/{version}/raw", model=VersionContent,
        response_limit=MAX_CONTENT_RESPONSE_BYTES, package_io=True,
    )
    return client._decode_version_content(response)
