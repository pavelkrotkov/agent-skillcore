"""Bind an explicitly reviewed revision to one exhausted technical check."""
import json
import time

from .receipts import digest
from .revisions import revision
from .source_evidence import selected_source


def current(db, job):
    return digest(revision(selected_source(db, job)['entry']))


def bind(db, job, grant, extra, original, target):
    from .quick_store import POLICY
    if extra or job['attempts'] != job['max_attempts'] or current(db, job) != target:
        raise ValueError('reviewed change requires exact revision, exhausted attempts and no extra requests')
    key = job['account'], job['id']
    require_failure(db, key, original, target)
    child = digest([POLICY, *key, target])
    if db.execute('SELECT 1 FROM quick_checks WHERE id=?', (child,)).fetchone():
        raise ValueError('reviewed target already has a check')
    evidence = json.dumps(dict(grant=grant, reviewed_revision=target, attempt=job['attempts'] + 1))
    db.execute('INSERT INTO quick_recoveries VALUES (?,?,?,?,?,?,NULL)',
               (original, child, *key, time.time(), evidence))


def require_failure(db, key, original, target):
    row = db.execute('''SELECT q.id FROM quick_checks q JOIN quick_retry_failures f ON f.check_id=q.id
        WHERE q.account=? AND q.source=? AND q.revision!=? AND q.id=? AND q.outcome='inconclusive'
        AND q.execution IS NULL AND f.token=q.token AND q.token=(
          SELECT token FROM attempts WHERE account=q.account AND id=q.source ORDER BY started DESC LIMIT 1)
        AND NOT EXISTS (SELECT 1 FROM research_permissions WHERE account=q.account AND source=q.source)
        AND NOT EXISTS (SELECT 1 FROM review_decisions d JOIN review_deliveries v ON v.id=d.delivery
          WHERE json_extract(v.payload,'$.account')=q.account AND substr(d.reference,instr(d.reference,':')+1)=q.source)
        ''', (*key, target, original)).fetchone()
    if not row:
        raise ValueError('latest undecided technical failure required')


class RevisionDrift(ValueError):
    """A reviewed attempt no longer has its exact input."""


def check(db, job, identity, target):
    key = job['account'], job['id']
    # The incoming identity changes on drift, so looking up the grant by identity would miss a reversion.
    row = db.execute("""SELECT replacement,evidence FROM quick_recoveries
        WHERE account=? AND source=? AND json_valid(evidence)
        AND (json_extract(evidence,'$.attempt')=? OR (replacement=? AND
            NOT EXISTS (SELECT 1 FROM quick_checks WHERE id=quick_recoveries.replacement)))
        AND json_extract(evidence,'$.reviewed_revision') IS NOT NULL""", (*key, job['attempts'], identity)).fetchone()
    if row:
        record = json.loads(row['evidence'])
        expected = record['reviewed_revision'], row['replacement'], record['attempt']
        if (target, identity, job["attempts"]) != expected or current(db, job) != target:
            raise RevisionDrift('reviewed technical retry changed')
        return
    previous = db.execute("""SELECT q.revision FROM quick_retry_failures f JOIN quick_checks q ON q.id=f.check_id
        WHERE q.account=? AND q.source=? ORDER BY f.created DESC LIMIT 1""", key).fetchone()
    if previous and previous['revision'] != target:
        raise ValueError('technical retry source revision changed; explicit review required')
