"""Owner-bound read-only Collective Wisdom discovery operations.

Local installation and compatibility reads are deliberately outside this
kernel.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable
from typing import Any, cast

from .catalog_deadline import check as deadline_check
from .catalog_table import newest_first
from .client import searchable_query
from .errors import WisdomNotFound, WisdomValidationError
from .listing_cache import ListingCache
from .portal_urls import portal_skill_url


MAX_DISCOVERY_PAGES = 100
# The Gateway's page maximum (WISDOM_PAGE_MAX); its default is 50, which doubled the
# pages and the per-call identity hops of every unfiltered walk.
DISCOVERY_PAGE_SIZE = 100


class Discovery:  # pylint: disable=too-many-instance-attributes
    """Read the organization catalog while continuously checking ownership."""

    def __init__(  # pylint: disable=too-many-arguments
        self,
        client: object,
        check_owner: Callable[[], object],
        portal_base_url: str,
        organization_id: str,
        installation_status: Callable[[object, object, object], dict[str, Any]] | None = None,
        *,
        org_slug: Callable[[], str | None] | None = None,
        listing_cache: ListingCache | None = None,
        listing_cache_key: Hashable | None = None,
        listing_cache_ttl: float = 60.0,
    ) -> None:
        required_client_methods = ("list_skills", "skill", "version")
        if any(not callable(getattr(client, name, None)) for name in required_client_methods):
            raise TypeError("client must provide Wisdom discovery read methods")
        if not callable(check_owner):
            raise TypeError("check_owner must be callable")
        if not isinstance(portal_base_url, str) or not portal_base_url.strip():
            raise ValueError("portal_base_url must be a non-empty string")
        if not isinstance(organization_id, str) or not organization_id.strip():
            raise ValueError("organization_id must be a non-empty string")
        if listing_cache is not None and listing_cache_key is None:
            raise ValueError("listing_cache_key is required with a listing cache")
        if listing_cache_ttl < 0:
            raise ValueError("listing_cache_ttl must not be negative")
        self.client = client
        self._check_owner = check_owner
        self.portal_base_url = portal_base_url.rstrip("/")
        self.organization_id = organization_id
        self._installation_status = installation_status
        self._org_slug = org_slug
        self._listing_cache = listing_cache
        self._listing_cache_key = listing_cache_key
        self._listing_cache_ttl = listing_cache_ttl

    def _enrich(
        self, item: dict[str, Any], *, latest_version: object = None,
    ) -> dict[str, Any]:
        if self._installation_status is None:
            return item
        return {
            **item,
            "installation_status": self._installation_status(
                item.get("id") or item.get("skill_id"), item.get("slug"), latest_version,
            ),
        }

    def _response(self, operation: Callable[[], Any]) -> Any:
        """Check the bound owner on both sides of every client operation."""

        deadline_check()
        self._check_owner()
        try:
            return operation()
        finally:
            self._check_owner()

    def probe(self) -> None:
        """One owner-checked, one-row discovery read; nothing is enriched or returned.

        Availability needs the library to be reachable and authorized, not a local
        status for every row of a page it would discard.
        """

        self._response(lambda: self.client.list_skills(limit=1))

    def list_skills(self) -> dict[str, Any]:
        """Return the first authoritative discovery page."""

        response = self._response(self.client.list_skills)
        result = response.model_dump(mode="json")
        result["skills"] = [
            self._enrich(item, latest_version=item.get("latest_version"))
            for item in result.get("skills", []) if isinstance(item, dict)
        ]
        if self._installation_status is not None:
            self._check_owner()
        return result

    def search_skills(self, query: str | None = None) -> list[dict[str, Any]]:
        """Search authoritative discovery pages without inventing authority, newest first.

        A query is matched by the Gateway (``q``: slug and author description,
        case-insensitive substring, the same two fields the listing carries); the
        plugin no longer walks every page to filter locally, so the Gateway must
        honour ``q`` (not in Gateway release v1.0.1 or earlier, a Gateway built from
        ``main`` on or after 2026-09-27 does, the production Gateway does). A query the Gateway
        would refuse (over 256 characters, a NUL byte) matches nothing, as it did
        under the local filter, and sends nothing. An unfiltered walk is served
        from the shared listing cache when one is wired and fresh; only the
        Gateway rows are cached, the local installation status is read every time.
        """

        needle = str(query or "").strip()
        if needle:
            if searchable_query(needle) is None:
                return []
            rows = self._walk(needle)
        elif self._listing_cache is None:
            rows = self._walk(None)
        else:
            rows = self._cached_walk()
        results = newest_first([
            self._enrich(value, latest_version=value.get("latest_version")) for value in rows
        ])
        if self._installation_status is not None:
            self._check_owner()
        return results

    def _cached_walk(self) -> list[dict[str, Any]]:
        cache = cast(ListingCache, self._listing_cache)
        hit = cache.get(self._listing_cache_key, max_age=self._listing_cache_ttl)
        if hit is not None:
            # A hit sends nothing, but the owner and the catalog deadline are still
            # fenced exactly as a Gateway read would fence them.
            deadline_check()
            self._check_owner()
            return hit
        generation = cache.generation()
        rows = self._walk(None)
        cache.put(self._listing_cache_key, rows, generation=generation)
        return rows

    def _walk(self, q: str | None) -> list[dict[str, Any]]:
        """Read every page of one listing (bounded pages, no repeated cursor)."""

        rows: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        for _page in range(MAX_DISCOVERY_PAGES):
            response = self._response(
                lambda current_cursor=cursor: self.client.list_skills(
                    cursor=current_cursor, limit=DISCOVERY_PAGE_SIZE, q=q,
                )
            )
            rows.extend(
                value for item in response.skills
                if isinstance((value := item.model_dump(mode="json")), dict)
            )
            cursor = response.next_cursor
            if not cursor:
                break
            if cursor in seen_cursors:
                raise WisdomValidationError(
                    "Gateway returned a repeated Wisdom discovery cursor"
                )
            seen_cursors.add(cursor)
        else:
            raise WisdomValidationError("Wisdom discovery exceeded the page limit")
        return rows

    def resolve_skill(self, reference: str) -> dict[str, Any]:
        """Resolve an opaque ID or exact slug while keeping misses opaque."""

        raw = _reference(reference)
        try:
            detail = self.show(raw)
        except WisdomNotFound:
            detail = None
        skill = detail.get("skill") if isinstance(detail, dict) else None
        if detail is not None and isinstance(skill, dict) and skill.get("slug") == raw:
            return detail
        matches = [
            item for item in self.search_skills(raw) if item.get("slug") == raw
        ]
        if len(matches) > 1:
            raise WisdomNotFound("Wisdom skill not found")
        if matches:
            return self.show(str(matches[0]["id"]))
        if detail is not None:
            return detail
        raise WisdomNotFound("Wisdom skill not found")

    def show(self, skill_id: str) -> dict[str, Any]:
        """Return public metadata plus the newest positive published version."""

        skill_id = _reference(skill_id)
        detail = self._response(lambda: self.client.skill(skill_id))
        result = detail.model_dump(mode="json")
        versions = [
            item["version"]
            for item in detail.versions
            if _is_published_positive_version(item)
        ]
        if versions:
            latest = self._response(
                lambda: self.client.version(skill_id, max(versions))
            )
            result["latest_version_detail"] = latest.model_dump(mode="json")
        skill = result.get("skill")
        if isinstance(skill, dict) and self._installation_status is not None:
            result["installation_status"] = self._installation_status(
                skill.get("id"), skill.get("slug"), max(versions) if versions else None,
            )
        # The slug is read inside the owner-checked path: the owner is checked
        # immediately before and after the read, so a switch fails closed.
        result["portal_url"] = self._response(lambda: self._portal_skill_url(skill_id))
        return result

    def versions(self, skill_id: str) -> list[dict[str, Any]]:
        """Return the authoritative published version index."""

        skill_id = _reference(skill_id)
        detail = self._response(lambda: self.client.skill(skill_id))
        result = detail.model_dump(mode="json")
        skill = result.get("skill") if isinstance(result, dict) else {}
        published = [
            item.get("version") for item in detail.versions
            if _is_published_positive_version(item)
        ]
        latest = max(published) if published else None
        status = (
            self._installation_status(skill.get("id"), skill.get("slug"), latest)
            if self._installation_status is not None and isinstance(skill, dict) else None
        )
        if self._installation_status is not None:
            self._check_owner()
        return [
            {**item, "installation_status": status} if status is not None else item
            for item in detail.versions
        ]

    def version(self, skill_id: str, version: int) -> dict[str, Any]:
        """Return one exact positive published version with identity checks."""
        skill_id = _reference(skill_id)
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise WisdomValidationError("Wisdom version is invalid")
        client = cast(Any, self.client)
        detail = self._response(lambda: client.version(skill_id, version))
        result = detail.model_dump(mode="json")
        skill = result.get("skill") or {}
        version_row = result.get("version") or {}
        if skill.get("id") != skill_id or version_row.get("version") != version:
            raise WisdomValidationError("Wisdom version identity changed")
        return result

    def _portal_skill_url(self, skill_id: str) -> str:
        slug = None
        if self._org_slug is not None:
            try:
                slug = self._org_slug()
            except Exception:  # pylint: disable=broad-exception-caught
                # The redirect route resolves the slug server-side.
                slug = None
        return portal_skill_url(
            self.portal_base_url, skill_id, org_slug=slug,
            organization_id=self.organization_id,
        )


def _reference(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise WisdomValidationError("Wisdom skill reference is invalid")
    return value


def _is_published_positive_version(item: object) -> bool:
    if not isinstance(item, dict):
        return False
    version = item.get("version")
    state = item.get("state")
    return (
        isinstance(version, int)
        and not isinstance(version, bool)
        and version > 0
        and state in (None, "published")
    )
