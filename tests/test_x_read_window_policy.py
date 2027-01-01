import json
import unittest
from x_read_window_fixtures import WindowCase
from x_curator import quick_mcp
from contextlib import nullcontext
from unittest.mock import patch
from x_curator import quick_window


class ReadWindowPolicyTests(unittest.TestCase):
    def test_approved_research_window_retains_its_own_deadline(self):
        row = dict(started=1000, deadline=1600, policy='approved-research/v1')
        with patch('x_curator.quick_window.quick_store.active', return_value=row), patch('time.time', return_value=1500), patch('x_curator.quick_window.until', return_value=nullcontext()) as timer:
            with quick_window.window(None, 'synthetic-approved-token'):
                timer.assert_called_once_with(row['deadline'])


class NativeReadDeliveryTests(WindowCase):
    def test_late_read_leaves_time_for_native_delivery_before_evidence_cutoff(self):
        self.at = self.start + 76
        with patch('x_curator.quick_web.fetch') as fetch, patch('x_curator.native_search.register') as register:
            response = quick_mcp.call(self.db, self.token, 'read', {'source': self.source})
            fetch.assert_not_called()
            register.assert_not_called()
        self.assertTrue(response['isError'])
        self.assertEqual(json.loads(response['content'][-1]['text'])['timing']['read_window_seconds_remaining'], 0)
