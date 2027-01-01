"""Long-running workers use database leases so intake remains available concurrently."""
from contextlib import contextmanager, ExitStack
import fcntl


@contextmanager
def command_lock(args):
    if args.command in ("work", "report", "batches", "review", "research", "policy-report", "retain"):
        yield True
        return
    name = {'wiki': '.wiki.lock', 'zk-refresh': '.wiki.lock', 'index-pending': '.wiki.lock', 'recover-wiki': '.wiki.lock', 'supervise': '.supervisor.lock', 'complete-publication': '.publication-recovery.lock'}.get(args.command, '.collector.lock')
    with lockfile(args.state, name, defer=args.command == "index-pending") as acquired:
        yield acquired


@contextmanager
def lockfile(root, name, *, blocking=False, defer=False, shared=False):
    with (root / name).open("a") as lock:
        try:
            mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
            fcntl.flock(lock, mode | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            if not defer:
                raise
            yield False
            return
        yield True


@contextmanager
def check_slot(state, deferred):
    if not deferred:
        yield True
        return
    with ExitStack() as slot:
        with lockfile(state, '.wiki.lock', shared=True, defer=True) as available:
            if available:
                slot.enter_context(lockfile(state, '.checks.lock', shared=True))
        yield available
