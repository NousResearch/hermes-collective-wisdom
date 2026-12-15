"""Per-process cache of unfiltered Gateway listing walks.

One store serves every reader of the organization listing: the Wisdom tab
``/catalog`` route, the Desktop Skills-tab provider, slash ``browse`` and the
auto-install recommender. Each reader passes its own freshness bound
(``max_age``), so a 60 s catalog reader and a 15 min recommender share one
stored walk instead of two caches.

What is cached is exactly the Gateway's rows (the ``skills`` items of every
page, before local enrichment). Everything local (installation status, owner
checks, the catalog deadline) is evaluated on every read, cached or not.

Invalidation is total and happens at the wire boundary: ``WisdomClient``
calls :func:`invalidate` after every non-GET request it sends, whether or not
the request succeeded, so install, update, uninstall, publication and
enrollment writes made by this process all drop the cached listing. A walk
that was already in flight when such a write landed is served to its own
caller but not stored (``clear`` bumps a generation that ``put`` checks), so
no later reader is handed rows read before the write. A
different owner binding (Gateway, organization, account, enrollment, profile)
is a different key and never reads another binding's rows.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable
from copy import deepcopy
import threading
import time
from typing import Any

Rows = list[dict[str, Any]]


class ListingCache:
    """Bounded, thread-safe ``key -> (stored_at, rows)`` store with reader-chosen TTLs."""

    def __init__(
        self, *, clock: Callable[[], float] = time.monotonic, max_entries: int = 32,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        self._clock = clock
        self._max_entries = max_entries
        self._entries: dict[Hashable, tuple[float, Rows]] = {}
        self._lock = threading.Lock()
        self._generation = 0

    def get(self, key: Hashable, *, max_age: float) -> Rows | None:
        """Return a copy of the rows stored under ``key`` if younger than ``max_age``."""

        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            stored_at, rows = entry
            if max_age <= 0 or self._clock() - stored_at > max_age:
                return None
            return deepcopy(rows)

    def generation(self) -> int:
        """Changes on every clear; a walk begun under an older one must not be stored."""

        with self._lock:
            return self._generation

    def put(self, key: Hashable, rows: Rows, *, generation: int | None = None) -> None:
        """Store a private copy of ``rows`` under ``key``, evicting the oldest entry when full."""

        copied = deepcopy(rows)
        with self._lock:
            if generation is not None and generation != self._generation:
                return
            self._entries.pop(key, None)
            while len(self._entries) >= self._max_entries:
                oldest = min(self._entries, key=lambda name: self._entries[name][0])
                del self._entries[oldest]
            self._entries[key] = (self._clock(), copied)

    def fetch(self, key: Hashable, loader: Callable[[], Rows], *, max_age: float) -> Rows:
        """Serve ``key`` from the store or run ``loader`` once and remember its rows.

        A loader failure stores nothing and propagates.
        """

        cached = self.get(key, max_age=max_age)
        if cached is not None:
            return cached
        generation = self.generation()
        rows = loader()
        self.put(key, rows, generation=generation)
        return deepcopy(rows)

    def clear(self) -> None:
        """Drop every entry."""

        with self._lock:
            self._generation += 1
            self._entries.clear()


SHARED = ListingCache()


def invalidate() -> None:
    """Drop every cached listing in this process (called after each Gateway write)."""

    SHARED.clear()
