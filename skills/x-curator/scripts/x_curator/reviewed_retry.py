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


def check(db, job, identity, target):
    row = db.execute('''SELECT q.revision,r.replacement,r.evidence FROM quick_retry_failures f
        JOIN quick_checks q ON q.id=f.check_id LEFT JOIN quick_recoveries r ON r.original=q.id
        WHERE q.account=? AND q.source=? ORDER BY f.created DESC LIMIT 1''', (job['account'], job['id'])).fetchone()
    if not row:
        return
    # A reviewed change must still match at reservation, even if X reverted to the old revision.
    evidence = json.loads(row['evidence'] or '{}')
    if 'reviewed_revision' in evidence:
        expected = (evidence['reviewed_revision'], evidence['attempt'], row['replacement'])
        if (target, job['attempts'], identity) != expected or current(db, job) != target:
            raise ValueError('reviewed technical retry changed')
    elif row['revision'] != target:
        raise ValueError('technical retry source revision changed; explicit review required')
