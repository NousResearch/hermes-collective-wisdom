"""Team Skills listings, version history and management. The server authorizes each action."""
# JSON wire validation deliberately rejects coercion and bool-as-int.
# pylint: disable=unidiomatic-typecheck
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

from .catalog_deadline import check as deadline_check
from .catalog_status import CatalogInstallationStatus
from .client import InactiveState
from .discovery import DISCOVERY_PAGE_SIZE, walk_skill_pages
from .errors import WisdomAuthError, WisdomError

# How the viewer is named wherever a person is named; the page words it for them.
VIEWER = "You"
ACTIONS = ("unpublish", "takedown", "restore", "publish")
# Publish asks for no reason, yet the Gateway records one for every change.
PUBLISH_REASON = "Published again from Hermes Desktop"
REASON_BYTES = 1024
_NAME_BATCH = 8  # the Portal's publisher lookup takes at most 8 exact versions
_NAME_BUDGET_S = 3.0  # names are decoration: a slow Portal leaves the rest unnamed
_NAME_TTL_S = 3600.0
_NAMES_KEPT = 4096


@dataclass(frozen=True)
class Viewer:
    """The signed-in account and what its scopes allow."""

    account: str | None
    admin: bool  # holds wisdom:admin, which the Portal and the Gateway require of an admin
    publishes: bool  # holds wisdom:publish, which an author's own changes require


def viewer(service) -> Viewer:
    """Who is looking, from the bound account's scopes; no request is sent."""
    account = service.binding().get("account_id")
    claims = service.account.entitlement_claims()
    scopes = set(claims.scopes) if claims is not None else set()
    return Viewer(account, "wisdom:admin" in scopes, "wisdom:publish" in scopes)


def manage_actions(state, retired_by, mine, who: Viewer) -> list[str]:
    """Match the Manage menu. Authors can only undo their own unpublishing."""
    if who.admin:
        if state == "archived":
            return ["publish"]
        return ["unpublish", "takedown" if state == "active" else "restore"]
    if mine and who.publishes:
        if state == "active":
            return ["unpublish"]
        if state == "archived" and retired_by == "author":
            return ["publish"]
    return []


class PublisherNames:  # pylint: disable=too-few-public-methods
    """Who published each exact version, read from the Portal in batches and kept an hour.

    A version the Portal could not name stays unnamed until it is asked again.
    """

    def __init__(self):
        self._known: dict[tuple, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def read(self, service, owner: tuple, refs: list[tuple[str, int]]):
        """``refs``' publishers, keyed like ``refs``; unknown ones are left out."""
        now = time.monotonic()
        found, missing = {}, []
        with self._lock:
            for ref in dict.fromkeys(refs):
                hit = self._known.get((owner, ref))
                if hit is not None and hit[0] > now:
                    found[ref] = hit[1]
                else:
                    missing.append(ref)
        for start in range(0, len(missing), _NAME_BATCH):
            if time.monotonic() - now > _NAME_BUDGET_S:
                break
            batch = missing[start:start + _NAME_BATCH]
            try:
                names = service.notice_publishers(
                    [{"skill_id": skill_id, "version": version} for skill_id, version in batch])
            except WisdomError:
                break
            with self._lock:
                if len(self._known) > _NAMES_KEPT:
                    self._known.clear()
                for ref in batch:
                    if ref in names:
                        self._known[(owner, ref)] = (now + _NAME_TTL_S, names[ref])
                        found[ref] = names[ref]
        return found


NAMES = PublisherNames()


def _walk(client, state: InactiveState, mine: bool) -> list[dict[str, Any]]:
    def fetch(cursor):
        deadline_check()
        return client.list_skills(cursor=cursor, limit=DISCOVERY_PAGE_SIZE, state=state, mine=mine)

    return walk_skill_pages(fetch)


def _inactive(service, who: Viewer) -> list[dict[str, Any]]:
    """Authors see their own archived skills. Admins also see takedowns across the team."""
    if not (who.admin or who.publishes):
        return []
    states: tuple[InactiveState, ...] = ("archived", "taken_down") if who.admin else ("archived",)
    rows = []
    for state in states:
        try:
            rows.extend(_walk(service.client, state, mine=not who.admin))
        except WisdomAuthError as exc:
            if exc.status != 403:
                raise
    if not rows:
        return []
    status = CatalogInstallationStatus(
        service.installed, service.discovery_owner(), service.profile[1]).for_skill
    return [{**row, "installation_status":
             status(row.get("id"), row.get("slug"), row.get("latest_version"))} for row in rows]


def _owner(service) -> tuple:
    """Keep publisher labels scoped to the same login, service and profile as discovery."""
    return tuple(sorted(service.binding().items()))


def _named(name: dict[str, Any] | None, publisher: str | None, who: Viewer) -> str | None:
    if publisher and publisher == who.account:
        return VIEWER
    return (name or {}).get("publisher_display_name")


def discover(service, api, ids_only: bool) -> dict[str, Any]:
    """Read the active ranking fields without resolving local paths or publisher names."""
    profile = service.profile[0]
    if service.access()["state"] != "ready":
        return {"profile": profile, "skills": []}
    view_id = api.open_view(service)["view_id"]
    skills = []
    for row in service.listing_rows():
        if row.get("state") != "active":
            continue
        item = {"id": row["id"]}
        if not ids_only:
            item.update({key: row.get(key) for key in (
                "slug", "latest_version", "install_count", "members_30d")})
            item["recommendation"] = {"version": (row.get("recommendation") or {}).get("version")}
        skills.append(item)
    if not api.current(service, view_id):
        raise WisdomAuthError("Team Skills account changed")
    return {"profile": profile, "skills": skills, "view_id": view_id}


def discover_cards(service, api, view_id, versions, statuses_only):
    """Resolve only selected versions still visible to this profile."""
    if not api.current(service, view_id):
        raise WisdomAuthError("Team Skills account changed")
    rows = [row for row in service.listing_rows()
            if row.get("state") == "active" and row["id"] in versions
            and row.get("latest_version") == versions[row["id"]]]
    status = CatalogInstallationStatus(
        service.installed, service.discovery_owner(), service.profile[1]).for_skill
    cards = {row["id"]: {"installation_status": status(
        row["id"], row["slug"], row.get("latest_version"))} for row in rows}
    if not statuses_only:
        who = viewer(service)
        refs = [(row["id"], row["latest_version"]) for row in rows
                if row.get("latest_version") and row.get("created_by_user_id") != who.account]
        names = NAMES.read(service, _owner(service), refs)
        for row in rows:
            name = names.get((row["id"], row.get("latest_version")))
            cards[row["id"]].update(
                author_description=row.get("author_description"), category=row.get("category"),
                mine=row.get("created_by_user_id") == who.account,
                author=_named(name, (name or {}).get("published_by_user_id"), who))
    if not api.current(service, view_id):
        raise WisdomAuthError("Team Skills account changed")
    return cards


def team(service) -> dict[str, Any]:
    """Every team skill this viewer may see, who published its latest version, and what this
    viewer may do to it; with the team's name and whether the viewer is an admin."""
    who = viewer(service)
    rows = [*service.search_skills(None), *_inactive(service, who)]
    refs = [(row["id"], row["latest_version"]) for row in rows
            if type(row.get("latest_version")) is int]
    names = NAMES.read(service, _owner(service), refs)
    organization = next((name.get("team_display_name") for name in names.values()
                         if name.get("team_display_name")), None)
    skills = []
    for row in rows:
        state = row.get("state", "active")
        mine = bool(who.account) and row.get("created_by_user_id") == who.account
        retired_by = row.get("retired_by") if state != "active" else None
        name = names.get((row.get("id"), row.get("latest_version")))
        skills.append({
            **row, "mine": mine, "manage": manage_actions(state, retired_by, mine, who),
            "author": _named(name, (name or {}).get("published_by_user_id"), who),
        })
    return {"organization": organization, "admin": who.admin, "skills": skills}


def history(service, skill_id: str) -> dict[str, Any]:
    """The skill's published versions, newest first, with who published the newest eight."""
    who = viewer(service)
    rows = sorted(
        (row for row in service.skill_versions(skill_id)
         if type(row.get("version")) is int and row["version"] > 0
         and row.get("state") in (None, "published")),
        key=lambda row: row["version"], reverse=True)[:200]
    names = NAMES.read(service, _owner(service),
                       [(skill_id, row["version"]) for row in rows[:_NAME_BATCH]])
    return {"versions": [{
        "version": row["version"],
        "published_at": row.get("published_at"),
        "summary": row.get("author_description"),
        "content_hash": row.get("content_hash"),
        "author": _named(names.get((skill_id, row["version"])),
                         row.get("published_by_user_id"), who),
    } for row in rows]}


def manage(service, skill_id: str, action: str, reason: str | None, generation: int):
    """Apply a change only at the lifecycle generation the viewer saw."""
    if action not in ACTIONS:
        raise ValueError("Unknown Team Skills action")
    given = (reason or "").strip()
    if action != "publish" and not given:
        raise ValueError("A reason is required")
    if len(given.encode("utf-8")) > REASON_BYTES:
        raise ValueError("The reason is too long")
    if type(generation) is not int or generation < 0:
        raise ValueError("The lifecycle generation is invalid")
    if action == "publish":
        action, given = "restore", PUBLISH_REASON
    try:
        service.change_skill_lifecycle(skill_id, action, given, generation)
    except WisdomAuthError as exc:
        if exc.status == 403:
            raise PermissionError("This change is not allowed") from exc
        raise
    return {"ok": True}
