import time
from unittest.mock import patch

from x_retry_fixtures import RetryCase
from x_curator import leases, quick_store, recovery, review_store
from x_curator.receipts import digest


class ReviewedRetryTests(RetryCase):
    def setUp(self):
        super().setUp()
        review_store.initialize(self.db)
        self.failed()
        for _ in range(2):
            self.next_attempt()
            self.old = self.failed()
        self.source = patch('x_curator.quick_store.revision', return_value={'preview': 'changed'})
        self.changed = self.source.start()
        self.addCleanup(self.source.stop)
        other = patch('x_curator.reviewed_retry.revision', self.changed)
        other.start()
        self.addCleanup(other.stop)
        self.target = digest(self.changed())

    def grant(self, extra=0):
        return recovery.grant(self.db, self.client.account, '1', 'reviewed preview', extra,
                              (self.old['id'], self.target))

    def start(self):
        token = leases.claim(self.db, self.client.account)['token']
        return quick_store.start(self.db, token, time.time())

    def test_exact_change_keeps_old_check_and_new_deadline(self):
        self.grant()
        check = self.start()
        self.assertEqual((check['revision'], check['deadline'] - check['started']), (self.target, 120))
        self.assertEqual(dict(self.db.execute('SELECT * FROM quick_checks WHERE id=?', (self.old['id'],)).fetchone()), self.old)
        self.assertEqual(self.db.execute('SELECT replacement FROM quick_recoveries WHERE original=?',
                                         (self.old['id'],)).fetchone()[0], check['id'])

    def test_reject_stale_grant_and_drift_after_grant(self):
        with self.assertRaises(ValueError):
            self.grant(20)
        with self.assertRaisesRegex(ValueError, 'latest undecided'):
            recovery.grant(self.db, self.client.account, '1', 'stale', 0, ('stale', self.target))
        self.assertEqual(self.db.execute('SELECT count(*) FROM recovery_grants').fetchone()[0], 0)
        self.grant()
        self.changed.return_value = {'preview': 'different'}
        with self.assertRaisesRegex(ValueError, 'reviewed technical retry changed'):
            self.start()
        self.assertEqual(self.db.execute('SELECT count(*) FROM quick_checks').fetchone()[0], 3)

    def test_ordinary_grant_does_not_authorize_revision_change(self):
        recovery.grant(self.db, self.client.account, '1', 'ordinary')
        with self.assertRaisesRegex(ValueError, 'explicit review required'):
            self.start()
