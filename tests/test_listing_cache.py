"""Per-process cache for unfiltered Gateway listing walks, shared by every reader."""

# pylint: disable=missing-function-docstring

from __future__ import annotations

import pytest

from hermes_wisdom_plugin import listing_cache
from hermes_wisdom_plugin.listing_cache import ListingCache


class Clock:  # pylint: disable=too-few-public-methods
    """Deterministic monotonic clock."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _rows(tag="a"):
    return [{"id": f"skill-{tag}", "slug": tag, "nested": {"n": 1}}]


def _loader(rows, calls):
    def load():
        calls.append(True)
        return rows
    return load


def test_fetch_loads_once_within_the_ttl_and_returns_equal_rows():
    clock, calls = Clock(), []
    cache = ListingCache(clock=clock)

    first = cache.fetch(("k",), _loader(_rows(), calls), max_age=60)
    clock.now += 59
    second = cache.fetch(("k",), _loader(_rows("other"), calls), max_age=60)

    assert first == second == _rows()
    assert calls == [True]


def test_returned_rows_are_copies_so_callers_cannot_corrupt_the_cache():
    cache = ListingCache(clock=Clock())
    rows = _rows()

    first = cache.fetch(("k",), lambda: rows, max_age=60)
    first[0]["slug"] = "mutated"
    first[0]["nested"]["n"] = 2
    first.append({"id": "extra"})
    rows[0]["slug"] = "source-mutated"

    hit = cache.fetch(("k",), lambda: pytest.fail("loader must not run"), max_age=60)
    assert hit == [{"id": "skill-a", "slug": "a", "nested": {"n": 1}}]
    hit[0]["nested"]["n"] = 3  # a hit is a copy too
    assert cache.get(("k",), max_age=60) == [{"id": "skill-a", "slug": "a", "nested": {"n": 1}}]


def test_max_age_is_the_readers_parameter_over_one_shared_entry():
    """A 60 s reader and a 15 min reader share the stored walk; each judges freshness."""
    clock, calls = Clock(), []
    cache = ListingCache(clock=clock)

    cache.fetch(("k",), _loader(_rows(), calls), max_age=60)
    clock.now += 61
    assert cache.fetch(("k",), _loader(_rows("fresh"), calls), max_age=900) == _rows()
    assert calls == [True]

    assert cache.fetch(("k",), _loader(_rows("fresh"), calls), max_age=60) == _rows("fresh")
    assert calls == [True, True]
    clock.now += 1
    assert cache.fetch(("k",), _loader(_rows("newer"), calls), max_age=60) == _rows("fresh")
    assert calls == [True, True]


def test_keys_are_independent():
    clock, calls = Clock(), []
    cache = ListingCache(clock=clock)

    assert cache.fetch(("org-1",), _loader(_rows("one"), calls), max_age=60) == _rows("one")
    assert cache.fetch(("org-2",), _loader(_rows("two"), calls), max_age=60) == _rows("two")
    assert cache.fetch(("org-1",), _loader(_rows("x"), calls), max_age=60) == _rows("one")
    assert calls == [True, True]


def test_clear_drops_every_entry():
    clock, calls = Clock(), []
    cache = ListingCache(clock=clock)
    cache.fetch(("one",), _loader(_rows("one"), calls), max_age=60)
    cache.fetch(("two",), _loader(_rows("two"), calls), max_age=60)

    cache.clear()

    assert cache.fetch(("one",), _loader(_rows("1b"), calls), max_age=60) == _rows("1b")
    assert cache.fetch(("two",), _loader(_rows("2b"), calls), max_age=60) == _rows("2b")
    assert calls == [True] * 4


def test_loader_failure_caches_nothing_and_propagates():
    clock, calls = Clock(), []
    cache = ListingCache(clock=clock)

    def failing():
        calls.append(True)
        raise TimeoutError("late")

    with pytest.raises(TimeoutError, match="late"):
        cache.fetch(("k",), failing, max_age=60)
    assert cache.fetch(("k",), _loader(_rows(), calls), max_age=60) == _rows()
    assert calls == [True, True]


def test_zero_max_age_always_reloads():
    clock, calls = Clock(), []
    cache = ListingCache(clock=clock)
    cache.fetch(("k",), _loader(_rows(), calls), max_age=60)

    assert cache.fetch(("k",), _loader(_rows("again"), calls), max_age=0) == _rows("again")
    assert calls == [True, True]


def test_entries_are_bounded_oldest_first():
    clock, calls = Clock(), []
    cache = ListingCache(clock=clock, max_entries=2)
    for key in ("one", "two", "three"):
        clock.now += 1
        cache.fetch((key,), _loader(_rows(key), calls), max_age=60)

    assert cache.fetch(("one",), _loader(_rows("1b"), calls), max_age=60) == _rows("1b")
    assert cache.fetch(("three",), _loader(_rows("x"), calls), max_age=60) == _rows("three")


def test_module_invalidate_clears_the_shared_process_cache():
    calls = []
    listing_cache.SHARED.fetch(("k",), _loader(_rows(), calls), max_age=60)

    listing_cache.invalidate()

    assert listing_cache.SHARED.fetch(("k",), _loader(_rows("b"), calls), max_age=60) == _rows("b")
    assert calls == [True, True]


def test_rows_loaded_across_a_clear_are_returned_but_not_stored():
    """A walk that began before ``clear()`` may carry pre-write rows: serve them to
    that caller, never to the next one (the cache holds nothing it saw cleared)."""
    cache = ListingCache(clock=Clock())
    calls = []

    def stale_loader():
        calls.append(True)
        cache.clear()  # the write lands while this walk is in flight
        return _rows("stale")

    assert cache.fetch(("k",), stale_loader, max_age=60) == _rows("stale")
    assert cache.get(("k",), max_age=60) is None
    assert cache.fetch(("k",), _loader(_rows("fresh"), calls), max_age=60) == _rows("fresh")
    assert calls == [True, True]


def test_put_from_before_a_clear_is_dropped_while_a_current_put_is_kept():
    cache = ListingCache(clock=Clock())

    before = cache.generation()
    cache.clear()
    cache.put(("k",), _rows("stale"), generation=before)
    assert cache.get(("k",), max_age=60) is None

    cache.put(("k",), _rows("fresh"), generation=cache.generation())
    assert cache.get(("k",), max_age=60) == _rows("fresh")
