"""Allow concurrent deferred workers while giving a waiting wiki writer priority."""
from contextlib import ExitStack, contextmanager

from .command_lock import lockfile


@contextmanager
def check_slot(state, deferred, limit):
    if not 1 <= limit <= 1000:
        raise ValueError("work pass must be bounded between 1 and 1000 items")
    if not deferred:
        yield True
        return
    with ExitStack() as slot:
        with lockfile(state, '.wiki.lock', shared=True, defer=True) as available:
            if available:
                slot.enter_context(lockfile(state, '.checks.lock', shared=True))
        yield available


def slots(state, limit, deferred):
    """A waiting index needs at most the current check, even on multi-item passes.
    Only probe the admission lock without waiting while holding the shared check lock.
    """
    yield 0
    for index in range(1, limit):
        if deferred:
            with lockfile(state, '.wiki.lock', shared=True, defer=True) as available:
                if not available:
                    return
        yield index
