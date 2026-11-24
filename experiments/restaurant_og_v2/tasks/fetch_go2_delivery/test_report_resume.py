"""Interruption bookkeeping regression; no network calls or heldout-text tuning."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery import run_report_heldout as runner
from tasks.fetch_go2_delivery.intent_client import IntentError


class ResumeTests(unittest.TestCase):
    def test_transport_exception_type_is_available(self):
        self.assertIs(runner.IntentError, IntentError)

    def test_failed_request_retained_and_not_in_remaining_cases(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            saved = {'case_id': 'a', 'method': 'report_policy', 'status': 'valid'}
            original = json.dumps(saved) + '\n'
            (p / 'model_responses.jsonl').write_text(original)
            interruption = {'case_id': 'b', 'model_attempts': 1, 'no_valid_response_available': True,
                            'persisted_model_case_ids': ['a'], 'transport_error': 'transport_exit_35'}
            (p / 'interruption.json').write_text(json.dumps(interruption))
            suite = {'cases': [{'id': c, 'oracle': {'value': 'unknown', 'support_sets': []}} for c in ('a', 'b', 'c')]}
            rows = runner.recovered_rows(p, suite)
            self.assertEqual([r['case_id'] for r in rows], ['a', 'b'])
            self.assertEqual(rows[-1]['reason'], 'transport_exit_35')
            self.assertFalse(rows[-1]['score']['joint_correct'])
            self.assertTrue((p / 'model_responses.jsonl').read_text().startswith(original))
            completed = {r['case_id'] for r in rows}
            self.assertEqual([c['id'] for c in suite['cases'] if c['id'] not in completed], ['c'])
            with self.assertRaises(AssertionError):
                runner.recovered_rows(p, suite)

    def test_wrong_interruption_index_cannot_skip_unattempted_case(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            (p / 'model_responses.jsonl').write_text('')
            (p / 'interruption.json').write_text(json.dumps({'case_id': 'b', 'model_attempts': 1,
                'no_valid_response_available': True, 'persisted_model_case_ids': [], 'transport_error': 'transport_exit_35'}))
            with self.assertRaises(AssertionError):
                runner.recovered_rows(p, {'cases': [{'id': 'a'}, {'id': 'b'}]})


if __name__ == '__main__':
    unittest.main()
