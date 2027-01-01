"""The default is one bounded checker; approval-gated deep research is separate."""
from .stage_timings import timed
import time

from . import codex_profile, executions, execution_failure, native_search, quick_context, quick_linked, quick_phases, quick_proof, quick_store, quick_retry, quick_failures
from .codex_runner import runner
from .deadlines import until
from .evidence import bundle
from .publication import publish
from .quick_final import output
from .reviewed_retry import RevisionDrift
from .revisions import revision
from .receipts import digest

SEARCH_MODE = native_search.MODE


def research(db, state, client, token):
    started = time.time()
    try:
        with until(started + 120):
            check = quick_store.start(db, token, started)
        with until(check['deadline']):
            return run(db, state, client, token, check)
    except RevisionDrift as exc:
        quick_retry.fail(db, token, str(exc))
        return None
    except Exception as exc:
        execution_failure.record(db, state, token, exc)
        reason = 'Quick check inconclusive: ' + type(exc).__name__ + ': ' + str(exc)[:400]
        # Operational failures are separate from completed evidence judgments.
        # Retrying appends a child allowance; it cannot renew this check's deadline.
        if quick_retry.technical(exc) or quick_failures.retrieval(db, token):
            quick_retry.fail(db, token, reason)
        else:
            quick_store.finish(db, token, 'inconclusive', reason)
        return None


@timed("research.quick", scope="selected")
def run(db, state, client, token, check):
    if check['outcome'] is not None:
        raise ValueError('this revision already has a quick-check disposition')
    selection, evidence = quick_context.capture(db, token, client), bundle(db, token)
    captured = evidence['captures'][selection]
    if digest(revision(captured['source']['entry'])) != check['revision']:
        raise RevisionDrift('captured selection changed after quick-check reservation')
    linked = quick_linked.capture(db, token, captured)
    if linked is False:
        quick_store.finish(db, token, 'inconclusive', 'Linked source body did not provide usable text evidence.')
        return None
    request = quick_linked.request(db, token, check, bundle(db, token), SEARCH_MODE)
    executor = runner(db, token)
    request = quick_phases.prepare(db, token, executor, request, check)
    execution = executions.recorded(db, token, 'factcheck', codex_profile.MODEL, executor, request)
    decision = output(db, execution)
    quick_proof.decision_proof(db, token, execution, bundle(db, token))
    if decision['outcome'] == 'supported':
        return publish(db, state, token, execution, execution)
    failures = quick_failures.retrieval(db, token) if decision['outcome'] == 'inconclusive' else []
    if failures:
        quick_retry.fail(db, token, 'Quick check acquisition failed: ' + '; '.join(failures), execution)
    else:
        quick_store.finish(db, token, decision['outcome'], decision['reason'], execution)
    return None
