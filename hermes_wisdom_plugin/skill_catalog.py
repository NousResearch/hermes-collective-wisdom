"""Plain-data mapping for the experimental Hermes Team skill catalog.

Reads reuse Wisdom's scoped discovery and local install records. No Hub bundle
installer, setup execution or automatic prompt injection is involved. The ``lifecycle``
feature adds what the Portal's skill pages show and do: whether a skill is live, its checks
and history, and the Manage actions (``catalog_lifecycle``, ``catalog_detail``).
"""

# Strict JSON contracts deliberately reject bool-as-int and coercion.
# pylint: disable=unidiomatic-typecheck
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from functools import wraps

from .catalog_deadline import deadline_scope
from .catalog_detail import activity, published, requirements, security_checks, versions
from .catalog_lifecycle import (
    PermissionDenied, SkillChanged, detail_row, entry_fields, inactive_skills, listed_skill,
    listed_version, milliseconds, raw_content, transition,
)
from .catalog_table import recommended_version, team_installs, team_usage, team_usage_unit
from .catalog_team import VIEWER, TeamName, Viewer, viewer
from .catalog_validation import ReasonTooLong, validate_effect
from .errors import (
    WisdomAuthError, WisdomConflict, WisdomError, WisdomNotFound, WisdomUnavailable,
    WisdomValidationError,
)
from .managed_target import validate_managed_target
from .package import PackagePolicyError, source_fingerprint
from .package_application import tree_hashes

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,191}", re.ASCII)
_OPAQUE = re.compile(r"[A-Za-z0-9_-]{16,256}", re.ASCII)
_CONTEXT_FIELDS = {"profile_key", "plugin_key", "request_id", "deadline_ms"}
_MAX_PAGES = 128
# Who shared a team skill. "You" is the viewer's own share (Hermes words it for the viewer); anyone
# else is named by the Portal for that exact version. Names are decoration, so a page asks the
# Portal at most once per batch of 8, within a few seconds, and remembers the answers.
_PORTAL_ID = re.compile(r"[A-Za-z0-9_-]{1,128}", re.ASCII)
_NAME_BATCH = 8
_NAME_BUDGET_S = 3.0
_NAME_TIMEOUT = (2, 3)
_NAME_TTL_S = 3600.0
_NAME_RETRY_S = 120.0
_MAX_NAMES = 1024


def digest(value):
    """Stable opaque revision for exact JSON facts, not a trust signature."""
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    ).encode()).hexdigest()


def failure(code, message):
    """Return provider-authored text, never a raw service exception."""
    return {"ok": False, "error": {"code": code, "message": message}}


def _package_check_passes(target):
    """The same package rule ``UpdateReviewer.check`` applies before it reads the Gateway."""
    try:
        source_fingerprint(target)
    except (OSError, ValueError):
        return False
    return True


def _actions(state, status, live=True):
    """Offer only what the projected facts support; an unknown latest keeps update. A skill that
    is not ``live`` can be neither installed nor updated: the Gateway serves it to no installer."""
    if state in {"not_installed", "removed"}:
        return ["install"] if live else []
    if state != "installed":
        return []
    installed, latest = status.get("installed_version"), status.get("latest_version")
    current = type(installed) is int and type(latest) is int and latest <= installed
    return ["uninstall"] if current or not live else ["update", "uninstall"]


class OutcomeUnknown(Exception):
    """A confirmation failed after its native journal may already have had effects."""


_RETRYABLE = {"review_expired", "review_changed", "acknowledgement_required", "ownership_conflict"}
_FAILURES = (  # first match wins; every message is provider-authored
    (OutcomeUnknown, "outcome_unknown",
     "The outcome is not known yet. Review the skill again to resume."),
    (PermissionDenied, "permission_denied", "You don't have permission to change this skill."),
    (SkillChanged, "review_changed", "This skill has changed. Reload and try again."),
    (ReasonTooLong, "invalid_request", "That reason is too long. Shorten it and try again."),
    (WisdomValidationError, "invalid_request",
     "The catalog request is invalid or its review changed."),
    ((PackagePolicyError, WisdomConflict), "review_changed",
     "The reviewed facts changed; review the skill again."),
    (WisdomAuthError, "sign_in_required",
     "Sign in to an enabled team and complete Team Skills setup."),
    (WisdomNotFound, "not_found", "This team skill is unavailable."),
    (WisdomUnavailable, "provider_unavailable", "The team library is temporarily unavailable."),
)


def expected_failure(exc):
    """True for the service failures the catalog vocabulary names."""
    return any(isinstance(exc, kinds) for kinds, _code, _message in _FAILURES)


def _failure_for(exc):
    """Map a service exception onto the catalog error vocabulary without its raw text."""
    for kinds, code, message in _FAILURES:
        if isinstance(exc, kinds):
            if isinstance(exc, WisdomValidationError) and exc.code in _RETRYABLE:
                code = exc.code
            return failure(code, message)
    return failure("provider_error", "Couldn't read the team library. Please try again.")


def _category(row):
    """Gateway's optional category label, only when it is displayable as sent."""
    value = row.get("category")
    if (type(value) is not str or not 1 <= len(value) <= 64
            or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value)):
        return None
    return value


def endpoint(*fields):
    """Validate the consumed request before any scoped service or credential read."""
    def decorate(method):
        @wraps(method)
        def call(self, request):
            try:
                self.validate(request, fields)
                with deadline_scope(request['context']['deadline_ms']):
                    return {"ok": True, "data": method(self, request)}
            except Exception as exc:  # pylint: disable=broad-exception-caught
                return _failure_for(exc)
        return call
    return decorate


class WisdomCatalog:  # pylint: disable=too-many-instance-attributes
    """Provider mapping independent of new core imports for old-host compatibility."""

    name = "team"
    label = "Team Skills"
    implementation_revision = "1"
    # ``lifecycle``: ``manage`` exists, ``search`` accepts ``include_inactive``, and entries say
    # whether a skill is live. A Hermes that predates the feature reads none of it.
    features = ("lifecycle",)

    def __init__(self, services, plugin_key, host):
        self.services = services
        self.plugin_key = plugin_key
        owner_digest = hashlib.sha256(plugin_key.encode("utf-8")).hexdigest()
        self.source = f"plugin.{owner_digest}.{self.name}"
        self.host = host
        self._pages = OrderedDict()
        self._names = OrderedDict()
        self._team = TeamName()
        self._lock = threading.Lock()

    def validate(self, request, fields):
        """Reject wrong-owner stamps, unknown fields and coercion before work."""
        if type(request) is not dict or set(request) - {"context", *fields}:
            raise WisdomValidationError("invalid request fields")
        context = request.get("context")
        if (type(context) is not dict or set(context) != _CONTEXT_FIELDS
                or context.get("plugin_key") != self.plugin_key):
            raise WisdomValidationError("invalid context")
        if any(type(context[key]) is not str or not _OPAQUE.fullmatch(context[key])
               for key in ("profile_key", "request_id")):
            raise WisdomValidationError("invalid context identity")
        self._validate_fields(request, fields, context)
        cursor = request.get("cursor")
        if cursor is not None and (type(cursor) is not str or not _OPAQUE.fullmatch(cursor)):
            raise WisdomValidationError("invalid cursor")
        validate_effect(request, fields)

    def _validate_fields(self, request, fields, context):
        """Keep catalog-specific admission separate from the native sequence."""
        deadline = context["deadline_ms"]
        if type(deadline) is not int or not 1 <= deadline <= 9007199254740991:
            raise WisdomValidationError("invalid deadline")
        if "limit" in request and (type(request["limit"]) is not int
                                   or not 1 <= request["limit"] <= 100):
            raise WisdomValidationError("invalid limit")
        if "query" in request and (type(request["query"]) is not str
                                   or len(request["query"]) > 256):
            raise WisdomValidationError("invalid query")
        if type(request.get("include_inactive", False)) is not bool:
            raise WisdomValidationError("invalid include_inactive")
        for key in ("id",):
            if key in fields and (type(request.get(key)) is not str
                                  or not _ID.fullmatch(request[key])):
                raise WisdomValidationError("invalid item")
        for key in ("review_token", "operation_id"):
            if key in fields and (type(request.get(key)) is not str
                                  or not _OPAQUE.fullmatch(request[key])):
                raise WisdomValidationError("invalid authority")


    @contextmanager
    def opened(self, *, inventory=False):
        """Recheck the exact owner, including proven pre-enrollment absence."""
        with self.services() as service:
            def resolve():
                return (getattr(service, "inventory_owner", service.native_owner)()
                        if inventory else service.native_owner())

            owner = resolve()
            yield service, owner
            if resolve() != owner:
                raise WisdomAuthError("Catalog owner changed")

    @endpoint()
    def availability(self, _request):
        """Known ineligibility is hidden; failure is never a flag-off inference.

        ``shares`` says this source accepts the profile's own skills: the enrolled
        account holds the same share authority ``hermes wisdom share`` requires.
        ``organization`` is the team's display name when known, and ``role`` is ``admin``
        for an account that holds the Team Skills admin scope, else ``member``.
        """
        try:
            with self.opened() as (service, owner):
                service.probe_discovery()
                who = viewer(service, owner)
                return {"state": "ready", "message": "", "shares": who.publishes,
                        "organization": self._team.read(service, owner),
                        "role": "admin" if who.admin else "member"}
        except WisdomAuthError:
            return {"state": "hidden", "message": ""}
        except WisdomValidationError as exc:
            if exc.code in {"setup_required", "setup_pending"}:
                return {"state": "hidden", "message": ""}
            raise
        except WisdomUnavailable:
            return {"state": "unavailable",
                    "message": "The team library is temporarily unavailable."}

    def _page(self, request, scope, items=None):
        """Keep continuation scope and snapshot stable without slicing away later rows."""
        limit = request.get("limit", 20)
        cursor = request.get("cursor")
        with self._lock:
            if cursor is not None:
                saved = self._pages.get(cursor)
                if saved is None or saved[0] != scope:
                    raise WisdomValidationError("cursor scope changed")
                items = saved[1]
            selected = copy.deepcopy(items[:limit])
            remaining = items[limit:]
            next_cursor = None
            if remaining:
                next_cursor = uuid.uuid4().hex
                self._pages[next_cursor] = (scope, copy.deepcopy(remaining))
                while len(self._pages) > _MAX_PAGES:
                    self._pages.popitem(last=False)
        return {"items": selected, "next_cursor": next_cursor}

    def _scope(self, request, owner, method):
        context = request["context"]
        return digest([owner, context["profile_key"],
                       method, request.get("query", "")])

    def entry(self, row, who=None, *, shown=None):
        """Map catalog metadata only; core stamps the authoritative owner/source. ``who`` is the
        ``Viewer`` (a signed-out member by default): their own shares are authored by ``VIEWER``,
        and the lifecycle fields say what they may do to the skill now. The version is the one
        Install gets (the team's recommended version, else the latest), or ``shown`` for a preview
        of an exact version: that version's Gateway record."""
        skill_id = row["id"]
        if type(skill_id) is not str or not _ID.fullmatch(skill_id):
            raise WisdomValidationError("invalid team skill id")
        status = row.get("installation_status") or {}
        state = status.get("state", "not_installed")
        if state not in {"not_installed", "installed", "removed", "unmanaged_local",
                          "pending", "unavailable"}:
            state = "unavailable"
        lifecycle = entry_fields(row, who or Viewer())
        actions = _actions(state, status, lifecycle["status"] == "active")
        recommended = recommended_version(row.get("recommendation"))
        shown = shown or listed_version(row, recommended or row.get("latest_version"))
        version = shown.get("version")
        return {
            "id": skill_id, "name": row.get("editorial_name") or row["slug"],
            "description": row.get("author_description") or "", "source": self.source,
            "identifier": self.source + ":" + skill_id, "trust_level": "community",
            "repo": None, "path": None, "tags": list(row.get("tags") or []),
            "category": _category(row), "usage": team_usage(row),
            # The version the team recommends; a Hermes that predates the field drops it.
            "recommended_version": str(recommended) if recommended is not None else None,
            # Lifecycle facts; a Hermes that predates them drops them too.
            "usage_unit": team_usage_unit(row), "installs": team_installs(row), **lifecycle,
            "published_at_ms": milliseconds(shown.get("published_at")),
            "requirements": requirements(shown.get("system_spec")),
            "provider": {"id": self.name, "plugin_id": self.plugin_key, "label": self.label,
                         "version": str(version) if version is not None else None,
                         "author": (VIEWER if lifecycle["mine"]
                                    else row.get("created_by_display_name")
                                    or row.get("author_name")),
                         "managed_state": state, "scan_verdict": "unknown", "actions": actions},
        }

    @endpoint("query", "limit", "cursor", "include_inactive")
    def search(self, request):
        """Browse/search the same authoritative paginated library as native Wisdom.

        Only live skills are listed unless ``include_inactive`` is true. Then the skills that
        are not live and that this viewer may see follow them: a member's own unpublished
        skills, and for an admin every unpublished and taken-down skill.
        """
        with self.opened() as (service, owner):
            inactive = request.get("include_inactive") is True
            scope = digest([self._scope(request, owner, "search"), inactive])
            if request.get("cursor") is not None:
                page = self._page(request, scope)
            else:
                who = viewer(service, owner)
                query = request.get("query", "")
                rows = list(service.search_skills(query))
                if inactive:
                    rows += inactive_skills(service, owner, who, query)
                page = self._page(request, scope, [self.entry(row, who) for row in rows])
            self._name_publishers(service, owner, page["items"])
            return page

    def _name_publishers(self, service, owner, items):
        """Fill in each listed skill's publisher from the Portal; a slow or refusing Portal
        leaves the rest unnamed rather than holding up the list."""
        lookup = getattr(service, "notice_publishers", None)
        if lookup is None:
            return
        now = time.monotonic()
        pending = self._unnamed(owner.get("account_id"), items, now)
        for start in range(0, len(pending), _NAME_BATCH):
            batch = pending[start:start + _NAME_BATCH]
            try:
                names = lookup([{"skill_id": key[1], "version": key[2]}
                                for key, _provider in batch], timeout=_NAME_TIMEOUT)
            except WisdomError:  # opened() still rechecks the owner after the page
                names = {}
            with self._lock:
                for key, provider in batch:
                    provider["author"] = (names.get(key[1:]) or {}).get("publisher_display_name")
                    self._names[key] = (now + (_NAME_TTL_S if names else _NAME_RETRY_S),
                                        provider["author"])
                    self._names.move_to_end(key)
                while len(self._names) > _MAX_NAMES:
                    self._names.popitem(last=False)
            if not names or time.monotonic() > now + _NAME_BUDGET_S:
                break

    def _unnamed(self, account, items, now):
        """Name rows from memory; return the (key, provider) pairs still to ask the Portal."""
        pending = []
        for item in items:
            provider = item["provider"]
            if (provider["author"] is not None or provider["version"] is None
                    or not _PORTAL_ID.fullmatch(item["id"])):
                continue
            key = (account, item["id"], int(provider["version"]))
            with self._lock:
                known = self._names.get(key)
            if known is not None and known[0] > now:
                provider["author"] = known[1]
            else:
                pending.append((key, provider))
        return pending

    def _version_names(self, service, owner, entry, history):
        """Who published each of one skill's versions, as ``{version: name}``; the previewed
        version's publisher also becomes the entry's author when it has none.

        The viewer is ``VIEWER``. Anyone else is named by the Portal within a listing page's
        bounds, newest version first, so a long history can stay partly unnamed.
        """
        account = owner.get("account_id")
        rows = [{"id": entry["id"], "provider": {
            "version": str(row["version"]),
            "author": VIEWER if account and row.get("published_by_user_id") == account else None,
        }} for row in published(history)[:200]]
        self._name_publishers(service, owner, rows)
        names = {int(row["provider"]["version"]): row["provider"]["author"] for row in rows}
        provider = entry["provider"]
        if provider["author"] is None and provider["version"] is not None:
            provider["author"] = names.get(int(provider["version"]))
        return names

    @endpoint("id", "version")
    def inspect(self, request):  # pylint: disable=too-many-locals
        """Read exact content for preview without preparing or activating an install.

        Beside the preview come the content hash, the version's security checks, the skill's
        version history and what the Gateway tells this viewer about its lifecycle. A skill that
        is not live has no installable content, so its preview is the Gateway's read-only copy.
        """
        from .package import verify_content_files  # pylint: disable=import-outside-toplevel
        with self.opened() as (service, _owner):
            skill_id = request["id"]
            detail = service.skill_detail(skill_id)
            skill = detail["skill"]
            if skill.get("id") != skill_id:
                raise WisdomValidationError("catalog identity changed")
            version = request.get("version")
            if version is None:  # the version Install gets, as the listing shows it
                latest = detail.get("latest_version_detail") or {}
                version = (recommended_version(skill.get("recommendation"))
                           or (latest.get("version") or {}).get("version"))
                version = str(version) if type(version) is int else None
            if (type(version) is not str or not version.isascii() or not version.isdecimal()
                    or version.startswith("0") or len(version) > 16):
                raise WisdomValidationError("invalid version")
            selected = service.client.version(skill_id, int(version))
            if selected.skill.get("state", "active") == "active":
                content, files = service.client.content(
                    skill_id, int(version), installation_id=_owner["installation_id"],
                    takedown_generation=selected.skill["takedown_generation"],
                )
            else:
                content, files = raw_content(service.client, skill_id, int(version))
            _records, content_hash = verify_content_files(files)
            if (content_hash != content.content_hash
                    or content_hash != selected.version["content_hash"]):
                raise WisdomValidationError("preview content changed")
            text = next((body for path, _mode, body in files if path == "SKILL.md"), b"")
            complete = len(text) <= 256 * 1024
            preview = text.decode("utf-8") if complete else ""
            shown = {**selected.version, "version": int(version)}
            entry = self.entry({**skill, "installation_status": detail.get("installation_status"),
                                "author_description": shown.get("author_description")},
                               viewer(service, _owner), shown=shown)
            history = detail.get("versions")
            names = self._version_names(service, _owner, entry, history)
            return {"entry": entry, "skill_md": preview, "preview_complete": complete,
                    "files": [{"path": path, "size": len(body), "change": "add"}
                              for path, _mode, body in files],
                    "content_hash": content_hash,
                    "security_checks": security_checks(shown.get("security_check")),
                    "versions": versions(history, names),
                    "activity": activity(skill, history, names, _owner.get("account_id"))}

    @endpoint("id", "action", "reason")
    def manage(self, request):
        """Unpublish, take down, restore or publish again one shared skill, as the Portal's
        Manage menu does, and return the skill's entry after the change.

        ``reason`` is the person's own for every action but ``publish``, which records a fixed
        one. The Gateway applies the change only to the state read here, so a skill that changed
        meanwhile asks for a reload (``review_changed``) and nothing is written.
        """
        with self.opened() as (service, owner):
            who = viewer(service, owner)
            skill = service.client.skill(request["id"]).skill
            if skill.get("id") != request["id"]:
                raise WisdomValidationError("catalog identity changed")
            state = transition(service.client, skill, request["action"], request.get("reason"), who)
            # Only a listing row carries the usage count, so the changed skill is read as listed.
            row = (listed_skill(service, owner, who, skill, state)
                   or detail_row(service.skill_detail(request["id"])))
            entry = self.entry(row, who)
            self._name_publishers(service, owner, [entry])
            return {"entry": entry}

    def installation(self, row, owner):
        """Edited trees stay managed, like bundled and hub skills; only absence changes state.

        The review of an update or uninstall decides what happens to local edits
        (preserve, then replace or delete after acknowledgement), not the listing.
        An edited tree that the package check refuses (SKILL.md gone, emptied, over
        the size limit) can never be reviewed for update, so it offers uninstall only.
        """
        state, updatable = "unavailable", False
        try:
            target = validate_managed_target(self.host, row, owner, require_tree=False)
            relative = target.relative_to(self.host.skills_root).as_posix()
            actual = tree_hashes(target)
            state = ("removed" if not os.path.lexists(target) else "unavailable") \
                if actual is None else "installed"
            updatable = state == "installed" and _package_check_passes(target)
        except (OSError, ValueError, PackagePolicyError):
            # The record's canonical target is still useful display data, not a claim.
            relative = self._record_relative(row)
        return {
            "identifier": self.source + ":" + row["skill_id"], "name": row["slug"],
            "target_relative_path": relative, "installed_version": str(row["version"]),
            "latest_version": None, "managed_state": state,
            "installation_revision": digest(row),
            "actions": (["update", "uninstall"] if updatable else ["uninstall"])
            if state == "installed" else (["install"] if state == "removed" else []),
        }

    def _record_relative(self, row):
        from pathlib import Path  # pylint: disable=import-outside-toplevel
        return Path(row["target_path"]).relative_to(self.host.skills_root).as_posix()

    @endpoint("limit", "cursor")
    def installed(self, request):
        """Read only local provider records; no remote installation listing or writes."""
        with self.opened(inventory=True) as (service, owner):
            scope = self._scope(request, owner, "installed")
            if request.get("cursor") is not None:
                return self._page(request, scope)
            rows = [] if owner is None else service.installed.installations(owner=owner)
            return self._page(request, scope, [self.installation(row, owner) for row in rows
                                                if row.get("state") == "active"
                                                and (row.get("target_provenance") or {}).get("kind")
                                                != "publisher_source"])
