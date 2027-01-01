import time
from unittest.mock import patch

from x_fixtures import Client, collect, envelope, tweet_entry
from x_curator import quick_process
from x_curator.revisions import revision
from x_curator.source_evidence import selected_source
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
        self.initial = selected_source(self.db, dict(account=Client.account, id='1'))['entry']
        self.target = self.refresh('updated')

    def refresh(self, name):
        entry = tweet_entry('1')
        entry['content']['itemContent']['tweet_results']['result']['legacy'] = {'full_text': name}
        body = envelope([{'type': 'TimelineAddEntries', 'entries': [entry]}])
        collect(self.db, Client([(200, body)]), 'likes', new=True, delay=0)
        return digest(revision(entry))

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
        self.refresh('different')
        token = leases.claim(self.db, self.client.account)['token']
        quick_process.research(self.db, self.root, self.client, token)
        self.assertEqual(self.db.execute('SELECT state FROM jobs').fetchone()[0], 'needs_action')
        self.assertEqual(self.db.execute('SELECT count(*) FROM quick_checks').fetchone()[0], 3)

    def test_ordinary_grant_does_not_authorize_revision_change(self):
        recovery.grant(self.db, self.client.account, '1', 'ordinary')
        with self.assertRaisesRegex(ValueError, 'explicit review required'):
            self.start()

    def test_change_between_reservation_and_capture_stops_before_model(self):
        self.grant()
        check = self.start()
        self.refresh('after reservation')
        with patch('x_curator.quick_process.runner') as runner:
            with self.assertRaisesRegex(ValueError, 'captured selection changed'):
                quick_process.run(self.db, self.root, self.client, check['token'], check)
            runner.assert_not_called()

    def test_reverted_source_cannot_inherit_unspent_child_id_on_later_grant(self):
        self.grant()
        body = envelope([{'type': 'TimelineAddEntries', 'entries': [self.initial]}])
        collect(self.db, Client([(200, body)]), 'likes', new=True, delay=0)
        token = leases.claim(self.db, self.client.account)['token']
        quick_process.research(self.db, self.root, self.client, token)
        recovery.grant(self.db, self.client.account, '1', 'ordinary')
        with self.assertRaisesRegex(ValueError, 'reviewed technical retry changed'):
            self.start()
