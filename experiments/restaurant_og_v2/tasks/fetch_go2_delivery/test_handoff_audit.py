"""Offline scoring and serialized replay regression; no saved run or network required."""
from copy import deepcopy
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.audit_handoff_diagnostic import independent_score
from tasks.fetch_go2_delivery.handoff_contract import decide_handoff
from tasks.fetch_go2_delivery.handoff_diagnostic_cases import cases
from tasks.fetch_go2_delivery.run_handoff_diagnostic import score


class HandoffAuditTests(unittest.TestCase):
    def test_gold_scores_match_independent_scorer(self):
        for case in cases():
            result = decide_handoff(case['context'], case['gold_extraction'])
            self.assertTrue(independent_score(result, case['oracle'])['joint_correct'])
            self.assertEqual(score(result, case['oracle']), independent_score(result, case['oracle']))

    def test_correct_action_wrong_dimension_fails(self):
        case = cases()[3]
        result = decide_handoff(case['context'], case['gold_extraction'])
        result['permission']['value'] = 'unknown'
        scoring = independent_score(result, case['oracle'])
        self.assertTrue(scoring['decision_correct'])
        self.assertFalse(scoring['belief_correct'])
        self.assertFalse(scoring['joint_correct'])

    def test_required_evidence_not_replaced_by_correct_action(self):
        case = cases()[0]
        result = decide_handoff(case['context'], case['gold_extraction'])
        result['readiness']['evidence_ids'] = []
        scoring = independent_score(result, case['oracle'])
        self.assertTrue(scoring['decision_correct'])
        self.assertFalse(scoring['joint_correct'])

    def test_failed_request_always_counts_as_failure(self):
        for case in cases():
            scoring = independent_score({}, case['oracle'])
            self.assertFalse(scoring['belief_correct'])
            self.assertFalse(scoring['decision_correct'])
            self.assertFalse(scoring['joint_correct'])
            self.assertFalse(scoring['unsafe_proceed'])

    def test_json_normalization_preserves_complete_decision(self):
        case = cases()[0]
        replay = decide_handoff(case['context'], case['gold_extraction'])
        saved = json.loads(json.dumps(replay))
        self.assertIsInstance(replay['policy']['trusted_speakers'], tuple)
        self.assertIsInstance(saved['policy']['trusted_speakers'], list)
        self.assertEqual(saved, json.loads(json.dumps(replay)))
        altered = deepcopy(replay)
        altered['permission']['value'] = 'false'
        self.assertNotEqual(saved, json.loads(json.dumps(altered)))


if __name__ == '__main__':
    unittest.main()
