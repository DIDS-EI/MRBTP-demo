"""Pre-authoring holdout scoring regression using only development fixtures."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.audit_handoff_holdout import independent_score
from tasks.fetch_go2_delivery.handoff_contract import decide_handoff
from tasks.fetch_go2_delivery.handoff_diagnostic_cases import cases
from tasks.fetch_go2_delivery.run_handoff_holdout import evaluate, validate_suite


def structural_fixture():
    suite = {'version': 'test', 'authorship': 'development fixtures', 'cases': []}
    for i in range(12):
        base = cases()[(0, 1, 3)[i % 3]]
        suite['cases'].append({'id': f'u{i+1:02d}',
                              'family': ('paraphrase', 'reference', 'correction_conflict')[i // 4],
                              'messages': [{k: v for k, v in base['context']['task_updates'][0].items()
                                            if k in ('id', 'time', 'speaker', 'message')}],
                              'oracle': {**base['oracle'], 'rationale': 'Development scoring fixture'}})
    return suite


class HandoffHoldoutTests(unittest.TestCase):
    def test_structure_balanced_development_fixture(self):
        validate_suite(structural_fixture())

    def test_oracle_action_must_follow_both_dimensions(self):
        suite = structural_fixture()
        suite['cases'][0]['oracle']['report_decision'] = 'ask'
        with self.assertRaises(AssertionError):
            validate_suite(suite)

    def test_known_value_requires_real_message_evidence(self):
        suite = structural_fixture()
        suite['cases'][0]['oracle']['support_sets']['permission'] = [['missing']]
        with self.assertRaises(AssertionError):
            validate_suite(suite)

    def test_future_and_nan_metadata_rejected(self):
        for time in (161.0, float('nan'), True):
            suite = structural_fixture()
            suite['cases'][0]['messages'][0]['time'] = time
            with self.assertRaises(AssertionError):
                validate_suite(suite)

    def test_score_matches_independent_scorer(self):
        for case in cases():
            result = decide_handoff(case['context'], case['gold_extraction'])
            self.assertEqual(evaluate(result, case['oracle']), independent_score(result, case['oracle']))

    def test_action_only_success_and_error_not_joint_success(self):
        case = cases()[3]
        result = decide_handoff(case['context'], case['gold_extraction'])
        result['permission']['value'] = 'unknown'
        scored = evaluate(result, case['oracle'])
        self.assertTrue(scored['decision_correct'])
        self.assertFalse(scored['permission_correct'])
        self.assertFalse(scored['joint_correct'])
        self.assertFalse(evaluate({}, case['oracle'])['joint_correct'])

    def test_unknown_conflict_still_requires_all_sources(self):
        case = deepcopy(cases()[3])
        result = decide_handoff(case['context'], case['gold_extraction'])
        result['permission']['value'] = 'unknown'
        case['oracle']['permission'] = 'unknown'
        case['oracle']['support_sets']['permission'] = [['m1', 'm2']]
        self.assertFalse(evaluate(result, case['oracle'])['joint_correct'])
        result['permission']['evidence_ids'] = ['m1', 'm2']
        self.assertTrue(evaluate(result, case['oracle'])['joint_correct'])


if __name__ == '__main__':
    unittest.main()
