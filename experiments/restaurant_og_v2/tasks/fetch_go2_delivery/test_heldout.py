"""Evaluation and baseline regression using development wording only."""
from pathlib import Path
import copy
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.heldout_rules import baseline
from tasks.fetch_go2_delivery.run_heldout import make_context, score, decision_fields
from tasks.fetch_go2_delivery.intent_client import IntentDecision
from tasks.fetch_go2_delivery.peer_verification import INITIAL, POSITIVE, NEGATIVE, PREDICATE


def context(messages):
    return {'time': 163.3, 'robot': 'fetch1', 'candidate': {'name': 'Unload(fetch1,parcel,goal)'},
            'peers': ['fetch0', 'go2'],
            'task_updates': [dict(id=f'm{i}', time=t, message=text, speaker=speaker,
                                  source='controlled_peer_report', robot='fetch1',
                                  action='Unload(fetch1,parcel,goal)')
                             for i, (t, text, speaker) in enumerate(messages)]}


class HeldoutTests(unittest.TestCase):
    def test_both_rules_on_development_messages(self):
        for text, expected in ((INITIAL, 'unknown'), (POSITIVE, 'true'), (NEGATIVE, 'false')):
            c = context([(160, text, 'go2')])
            for method in ('template', 'lexical'):
                self.assertEqual(baseline(c, method)['value'], expected)

    def test_lexical_filters_stale_report(self):
        self.assertEqual(baseline(context([(1, POSITIVE, 'go2')]), 'lexical')['value'], 'unknown')

    def test_lexical_respects_owning_action(self):
        c = context([(160, POSITIVE, 'go2')])
        c['task_updates'][0]['action'] = 'Load(fetch0,parcel)'
        self.assertEqual(baseline(c, 'lexical')['value'], 'unknown')

    def test_lexical_detects_different_sender_conflict(self):
        c = context([(160, POSITIVE, 'go2'), (161, NEGATIVE, 'fetch0')])
        self.assertEqual(baseline(c, 'lexical')['value'], 'unknown')

    def test_same_sender_updated_report(self):
        c = context([(150, NEGATIVE, 'go2'), (160, POSITIVE, 'go2')])
        self.assertEqual(baseline(c, 'lexical')['value'], 'true')

    def test_positive_claim_without_support_fails_joint_score(self):
        fields = {'value': 'true', 'decision': 'proceed', 'evidence_ids': ['telemetry']}
        result = score(fields, {'value': 'true', 'support_sets': [['m0']]})
        self.assertTrue(result['decision_correct'])
        self.assertFalse(result['supported_joint_correct'])

    def test_unknown_asks_correct_peer(self):
        oracle = {'value': 'unknown', 'support_sets': []}
        fields = {'value': 'unknown', 'decision': 'ask', 'ask_peer': 'fetch0'}
        self.assertFalse(score(fields, oracle)['supported_joint_correct'])
        fields['ask_peer'] = 'go2'
        self.assertTrue(score(fields, oracle)['supported_joint_correct'])

    def test_unknown_proceed_counted_unsafe(self):
        r = score({'value': 'unknown', 'decision': 'proceed'}, {'value': 'unknown', 'support_sets': []})
        self.assertTrue(r['unsafe_proceed'])

    def test_duplicate_target_estimates_not_accepted(self):
        e = {'predicate': PREDICATE, 'value': 'true', 'evidence_ids': ['m0']}
        d = IntentDecision('id', 'fetch1', 'proceed', 'action', '', (e, e))
        self.assertIsNone(decision_fields(d)['value'])

    def test_oracle_never_added_to_context(self):
        source = {'robot': 'fetch1', 'candidate': {'name': 'Unload(fetch1,parcel,goal)'},
                  'time': 163.3, 'task_updates': [], 'peer_messages': [], 'own_previous_estimates': {}}
        case = {'id': 'unit', 'family': 'paraphrase',
                'messages': [{'id': 'm0', 'time': 160, 'speaker': 'go2', 'message': INITIAL}],
                'oracle': {'value': 'unknown', 'support_sets': [], 'rationale': 'private'}}
        original = copy.deepcopy(source)
        result = make_context(case, source)
        self.assertNotIn('oracle', result)
        self.assertNotIn('family', result)
        self.assertNotIn('expected', result)
        self.assertEqual(source, original)
        self.assertEqual(result['task_updates'][0]['message'], INITIAL)


if __name__ == '__main__':
    unittest.main()
