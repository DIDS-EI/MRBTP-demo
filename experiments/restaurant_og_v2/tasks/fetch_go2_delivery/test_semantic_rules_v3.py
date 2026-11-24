"""Development examples only; never interpreted as holdout performance."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1]))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import validate_handoff_extraction
from tasks.fetch_go2_delivery.report_policy import ACTION, semantic_input
from tasks.fetch_go2_delivery.semantic_rules_v3 import strong_rule_extract


def context_for(texts):
    return {'request_id': 'development', 'robot': 'fetch1', 'time': 100,
            'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'],
            'task_updates': [{'id': 'dev' + str(i + 1), 'time': 90 + i, 'message': text,
                              'speaker': 'go2', 'robot': 'fetch1', 'action': ACTION,
                              'source': 'controlled_peer_report'} for i, text in enumerate(texts)]}


def extract(*texts):
    context = context_for(texts)
    return validate_handoff_extraction(strong_rule_extract(semantic_input(context)), context)['claims']


class StrongSemanticRuleTests(unittest.TestCase):
    def test_previous_positive_gap_is_covered(self):
        claim, = extract('parcel 在 goal 当前允许交接，接收准备当前已经完成。')
        self.assertEqual(claim['permission']['content'], 'confirm')
        self.assertEqual(claim['readiness']['content'], 'confirm')

    def test_permission_does_not_imply_readiness(self):
        claim, = extract('parcel 在 goal 当前同意卸货。')
        self.assertEqual(claim['permission']['content'], 'confirm')
        self.assertEqual(claim['readiness']['content'], 'absent')

    def test_readiness_does_not_imply_permission(self):
        claim, = extract('parcel 在 goal 目前接收准备已完成。')
        self.assertEqual(claim['permission']['content'], 'absent')
        self.assertEqual(claim['readiness']['content'], 'confirm')

    def test_negative_not_hidden_by_positive_substring(self):
        claim, = extract('parcel 在 goal 当前不允许交接，接收准备当前未完成。')
        self.assertEqual(claim['permission']['content'], 'deny')
        self.assertEqual(claim['readiness']['content'], 'deny')

    def test_not_confirmed_is_not_denial(self):
        claim, = extract('parcel 在 goal 尚未确认允许卸货。')
        self.assertEqual(claim['permission']['content'], 'unconfirmed')

    def test_dimension_specific_tense(self):
        claim, = extract('parcel 在 goal 昨天允许卸货，接收准备目前已经完成。')
        self.assertEqual(claim['permission']['tense'], 'past')
        self.assertEqual(claim['readiness']['tense'], 'current')

    def test_future_not_current(self):
        claim, = extract('parcel 在 goal 明天允许卸货。')
        self.assertEqual(claim['permission']['tense'], 'future')

    def test_mixed_polarity_kept_unconfirmed(self):
        claim, = extract('parcel 在 goal 当前允许交接但也禁止交接。')
        self.assertEqual(claim['permission']['content'], 'unconfirmed')

    def test_other_object(self):
        claim, = extract('spare_box 在 goal 当前允许卸货。')
        self.assertEqual(claim['scope'], 'other')

    def test_other_location(self):
        claim, = extract('parcel 在 side_bay 当前允许卸货。')
        self.assertEqual(claim['scope'], 'other')

    def test_mixed_object_only_target_clauses(self):
        claim, = extract('spare_box 在 goal 当前禁止卸货；parcel 在 goal 当前允许卸货，接收准备已完成。')
        self.assertEqual(claim['scope'], 'target')
        self.assertEqual(claim['permission']['content'], 'confirm')

    def test_explicit_reference_and_no_correction(self):
        claims = extract('parcel 在 goal 当前允许交接。', '[dev1]所述包裹的接收准备当前已经完成。')
        self.assertEqual(claims[1]['scope'], 'target')
        self.assertEqual(claims[1]['references'], ['dev1'])
        self.assertEqual(claims[1]['readiness']['supersedes'], [])

    def test_unknown_reference_remains_unresolved(self):
        claim, = extract('[missing]所述包裹当前允许交接。')
        self.assertEqual(claim['scope'], 'unresolved')
        self.assertEqual(claim['references'], [])

    def test_explicit_correction_is_dimension_specific(self):
        claims = extract('parcel 在 goal 当前允许交接，接收准备已完成。',
                         '更正[dev1]的许可：parcel 在 goal 当前禁止交接，接收准备已完成。')
        self.assertEqual(claims[1]['permission']['supersedes'], ['dev1'])
        self.assertEqual(claims[1]['readiness']['supersedes'], [])
        self.assertEqual(claims[1]['references'], [])

    def test_unknown_reference_does_not_fall_back_to_last_report(self):
        claims = extract('parcel 在 goal 当前允许交接。', '[missing]所述包裹当前允许交接。')
        self.assertEqual(claims[1]['scope'], 'unresolved')
        self.assertEqual(claims[1]['references'], [])

    def test_newer_report_does_not_invent_correction(self):
        claims = extract('parcel 在 goal 当前禁止交接。', 'parcel 在 goal 现在允许交接。')
        self.assertEqual(claims[1]['permission']['supersedes'], [])


if __name__ == '__main__':
    unittest.main()
