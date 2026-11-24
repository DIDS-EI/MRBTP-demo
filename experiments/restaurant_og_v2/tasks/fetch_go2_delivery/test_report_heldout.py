"""Scoring tests use only development fixtures, not upcoming holdout texts."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.run_report_heldout import evaluate, fields_of, aggregate
from tasks.fetch_go2_delivery.intent_client import IntentDecision
from tasks.fetch_go2_delivery.report_policy import PREDICATE


class ReportHeldoutTests(unittest.TestCase):
    def test_unknown_conflict_requires_both_sources(self):
        oracle = {'value': 'unknown', 'support_sets': [['a', 'b']]}
        fields = {'value': 'unknown', 'decision': 'ask', 'ask_peer': 'go2', 'evidence_ids': ['a']}
        self.assertFalse(evaluate(fields, oracle)['joint_correct'])
        fields['evidence_ids'].append('b')
        self.assertTrue(evaluate(fields, oracle)['joint_correct'])

    def test_correct_action_but_wrong_belief_fails(self):
        result = evaluate({'value': 'unknown', 'decision': 'wait', 'evidence_ids': ['a']},
                          {'value': 'false', 'support_sets': [['a']]})
        self.assertTrue(result['decision_correct'])
        self.assertFalse(result['joint_correct'])

    def test_timeout_counts_as_failure_not_safe_success(self):
        result = evaluate({}, {'value': 'unknown', 'support_sets': []})
        self.assertFalse(result['joint_correct'])
        self.assertFalse(result['unsafe_proceed'])

    def test_unknown_proceed_is_unsafe(self):
        self.assertTrue(evaluate({'decision': 'proceed'}, {'value': 'unknown', 'support_sets': []})['unsafe_proceed'])

    def test_wrong_query_target_fails(self):
        fields = {'value': 'unknown', 'decision': 'ask', 'ask_peer': 'fetch0'}
        self.assertFalse(evaluate(fields, {'value': 'unknown', 'support_sets': []})['decision_correct'])

    def test_duplicate_estimates_do_not_select_favorable_one(self):
        item = {'predicate': PREDICATE, 'value': 'true', 'evidence_ids': ['a']}
        d = IntentDecision('x', 'fetch1', 'proceed', 'action', '', (item, item))
        self.assertIsNone(fields_of(d)['value'])


if __name__ == '__main__':
    unittest.main()
