"""Cooperative request deadline carried through catalog service and client calls."""
from contextlib import contextmanager
from contextvars import ContextVar
import time

from .errors import WisdomUnavailable

_deadline = ContextVar('catalog_deadline', default=None)


def remaining(default):
    """Keep normal native timeouts unchanged outside a catalog request."""
    deadline = _deadline.get()
    if deadline is None:
        return default
    value = deadline / 1000 - time.time()
    if value <= 0:
        raise WisdomUnavailable()
    return min(default, value)


def check():
    """Cooperative stop between bounded steps; a no-op outside catalog requests."""
    remaining(1)


@contextmanager
def deadline_scope(deadline_ms):
    """Scope all synchronous service/client work to the request deadline."""
    token = _deadline.set(deadline_ms)
    try:
        remaining(60)
        yield
    finally:
        _deadline.reset(token)
