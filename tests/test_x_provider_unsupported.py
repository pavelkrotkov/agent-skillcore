import json
from unittest.mock import patch

from x_publication_fixtures import PublicationCase
from x_fixtures import Client
from x_curator import provider_health as health
from x_curator.codex_profile import MODEL
from x_curator.worker import work
from x_curator.worker_errors import WorkerFailure


class UnsupportedRouteTests(PublicationCase):
    def test_unsupported_subscription_route_stays_blocked_before_next_claim(self):
        message = f"The '{MODEL}' model is not supported when using Codex with a ChatGPT account."
        log = json.dumps(dict(type='turn.failed', error=dict(message=message))).encode()
        error = WorkerFailure.from_exit('generic provider error', log)
        self.assertEqual(error.log, log)
        self.assertIn(MODEL, str(error))
        job = dict(self.db.execute('SELECT * FROM jobs').fetchone(), batch='daily')
        with patch('x_curator.worker.claim', return_value=job), patch('x_curator.quick_process.runner', side_effect=error):
            first = work(self.db, self.root, Client([]), 1)
        self.assertEqual((first['state'], first['attempted']), ('blocked', 1))
        failure = health.current(self.db)
        self.assertFalse(health.release(self.db, failure, 1, 2, b'concurrent result'))
        health.suspend(self.db, 'late timeout from concurrent worker')
        with patch('x_curator.provider_health.time.time', return_value=10**10):
            result = work(self.db, self.root, Client([]), 1)
        self.assertEqual((result['state'], result['attempted']), ('blocked', 0))
        self.assertEqual(health.current(self.db)['action'], str(error))

    def test_model_warning_and_unrelated_exit_only_cool_down(self):
        log = b'{"type":"error","message":"Model metadata not found"}\n{"type":"turn.failed"'
        error = WorkerFailure.from_exit('provider failed', log)
        health.suspend(self.db, str(error))
        self.assertEqual(health.blocked(self.db)['action'], 'provider failed')
        with patch('x_curator.provider_health.time.time', return_value=10**10):
            self.assertIsNone(health.blocked(self.db))
