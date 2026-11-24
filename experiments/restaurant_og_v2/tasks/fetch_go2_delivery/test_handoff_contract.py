"""Development regression for the independent two-dimensional start contract."""
from copy import deepcopy
from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.handoff_contract import (
    ACTION, DIMENSIONS, REQUIRED_FACTS, PhysicalSnapshot, TrustPolicy, absent_opinion,
    authorize_handoff_start, decide_handoff, physical_guard, semantic_input, validate_handoff_extraction)
from tasks.fetch_go2_delivery.handoff_frontends import HandoffReportClient, rule_extract
from tasks.fetch_go2_delivery.intent_client import IntentError
from tasks.fetch_go2_delivery.bt_runtime import skills


def context():
    return {'request_id': 'handoff-test', 'robot': 'fetch1', 'time': 160.0,
            'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'], 'task_updates': []}


def add_claim(ctx, extraction, mid, *, permission='absent', readiness='absent',
              time=159.0, speaker='go2', scope='target', refs=()):
    text = f'parcel 在 goal 报告 {mid}。'
    ctx['task_updates'].append({'id': mid, 'time': time, 'speaker': speaker, 'message': text,
                                'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'})
    claim = {'message_id': mid, 'scope': scope, 'references': list(refs)}
    for dimension, content in (('permission', permission), ('readiness', readiness)):
        claim[dimension] = absent_opinion() if content == 'absent' else {
            'content': content, 'tense': 'current', 'quote': text, 'supersedes': []}
    extraction['claims'].append(claim)
    return claim


def fixture(permission='confirm', readiness='confirm'):
    ctx = context()
    extraction = {'request_id': ctx['request_id'], 'claims': []}
    add_claim(ctx, extraction, 'm1', permission=permission, readiness=readiness)
    return ctx, extraction


class HandoffContractTests(unittest.TestCase):
    def test_full_three_by_three_belief_grid(self):
        choices = {'true': 'confirm', 'false': 'deny', 'unknown': 'absent'}
        for permission, readiness in product(choices, repeat=2):
            with self.subTest(permission=permission, readiness=readiness):
                ctx, extraction = fixture(choices[permission], choices[readiness])
                result = decide_handoff(ctx, extraction)
                self.assertEqual((result['permission']['value'], result['readiness']['value']),
                                 (permission, readiness))
                expected = 'wait' if 'false' in (permission, readiness) else (
                    'proceed' if permission == readiness == 'true' else 'ask')
                self.assertEqual(result['report_decision'], expected)

    def test_required_facts_equal_real_bt_unload_preconditions(self):
        unload = next(s for s in skills() if s.key == 'unload')
        self.assertEqual(REQUIRED_FACTS, frozenset(unload.model.pre))

    def test_both_reports_cannot_override_each_missing_physical_fact(self):
        ctx, extraction = fixture()
        for missing in REQUIRED_FACTS:
            with self.subTest(missing=missing):
                snapshot = PhysicalSnapshot(160.0, REQUIRED_FACTS - {missing}, True, True)
                result = authorize_handoff_start(ctx, extraction, snapshot, now=160.0)
                self.assertFalse(result['start_allowed'])
                self.assertEqual(result['decision'], 'hold')
                self.assertIn(missing, result['physical_guard']['missing_facts'])

    def test_resource_and_robot_busy_block_start(self):
        ctx, extraction = fixture()
        for idle, free in ((False, True), (True, False), (False, False)):
            snapshot = PhysicalSnapshot(160.0, REQUIRED_FACTS, idle, free)
            self.assertFalse(authorize_handoff_start(ctx, extraction, snapshot, now=160.0)['start_allowed'])

    def test_report_and_physical_all_true_can_start(self):
        ctx, extraction = fixture()
        snapshot = PhysicalSnapshot(160.0, REQUIRED_FACTS, True, True)
        self.assertTrue(authorize_handoff_start(ctx, extraction, snapshot, now=160.0)['start_allowed'])

    def test_stale_future_missing_snapshot_is_unknown(self):
        for snapshot in (None, PhysicalSnapshot(159.0, REQUIRED_FACTS, True, True),
                         PhysicalSnapshot(161.0, REQUIRED_FACTS, True, True)):
            self.assertEqual(physical_guard(snapshot, 160.0)['value'], 'unknown')
        with self.assertRaises(ValueError):
            physical_guard({'facts': list(REQUIRED_FACTS)}, 160.0)

    def test_report_expiry_recomputed_at_start_not_cached(self):
        ctx, extraction = fixture()
        self.assertEqual(decide_handoff(ctx, extraction)['report_decision'], 'proceed')
        result = authorize_handoff_start(ctx, extraction,
                                        PhysicalSnapshot(281.0, REQUIRED_FACTS, True, True), now=281.0)
        self.assertEqual(result['decision'], 'ask')
        self.assertEqual(ctx['time'], 160.0)

    def test_untrusted_report_never_becomes_permission(self):
        ctx, extraction = fixture()
        result = decide_handoff(ctx, extraction, TrustPolicy(trusted_speakers=()))
        self.assertEqual(result['permission']['value'], 'unknown')
        self.assertEqual(result['report_decision'], 'ask')

    def test_other_object_cannot_authorize_target(self):
        ctx, extraction = fixture()
        extraction['claims'][0]['scope'] = 'other'
        self.assertEqual(decide_handoff(ctx, extraction)['report_decision'], 'ask')

    def test_absent_dimension_does_not_erase_older_readiness_denial(self):
        ctx, extraction = fixture('absent', 'deny')
        add_claim(ctx, extraction, 'm2', permission='confirm', time=159.5)
        result = decide_handoff(ctx, extraction)
        self.assertEqual(result['permission']['value'], 'true')
        self.assertEqual(result['readiness']['value'], 'false')
        self.assertEqual(result['readiness']['evidence_ids'], ['m1'])

    def test_history_does_not_supersede_current_denial(self):
        ctx, extraction = fixture('confirm', 'deny')
        old = add_claim(ctx, extraction, 'm2', readiness='confirm', time=159.5)
        old['readiness']['tense'] = 'past'
        self.assertEqual(decide_handoff(ctx, extraction)['readiness']['value'], 'false')

    def test_later_current_same_speaker_supersedes_per_dimension(self):
        ctx, extraction = fixture('confirm', 'confirm')
        add_claim(ctx, extraction, 'm2', permission='deny', time=159.5)
        result = decide_handoff(ctx, extraction)
        self.assertEqual((result['permission']['value'], result['readiness']['value']), ('false', 'true'))

    def test_cross_speaker_conflict_requires_both_evidence(self):
        ctx, extraction = fixture('confirm', 'confirm')
        add_claim(ctx, extraction, 'm2', permission='deny', speaker='fetch0', time=159.5)
        result = decide_handoff(ctx, extraction)
        self.assertEqual(result['permission']['value'], 'unknown')
        self.assertEqual(result['permission']['evidence_ids'], ['m1', 'm2'])
        self.assertEqual(result['readiness']['value'], 'true')

    def test_correction_only_retracts_its_own_dimension(self):
        ctx, extraction = fixture('deny', 'deny')
        correction = add_claim(ctx, extraction, 'm2', permission='confirm', speaker='fetch0',
                               time=159.5, refs=('m1',))
        correction['permission']['supersedes'] = ['m1']
        result = decide_handoff(ctx, extraction)
        self.assertEqual((result['permission']['value'], result['readiness']['value']), ('true', 'false'))
        self.assertEqual(result['permission']['evidence_ids'], ['m1', 'm2'])
        self.assertEqual(result['readiness']['superseded_report_ids'], [])

    def test_invalid_dependency_blocks_instead_of_discarding_denial(self):
        ctx, extraction = fixture('confirm', 'confirm')
        add_claim(ctx, extraction, 'alias', time=1.0)
        add_claim(ctx, extraction, 'm2', permission='deny', time=159.5,
                  speaker='fetch0', refs=('alias',))
        self.assertEqual(decide_handoff(ctx, extraction)['permission']['value'], 'unknown')

    def test_unconfirmed_is_unknown_not_denial(self):
        ctx, extraction = fixture('unconfirmed', 'confirm')
        self.assertEqual(decide_handoff(ctx, extraction)['permission']['value'], 'unknown')
        self.assertEqual(decide_handoff(ctx, extraction)['report_decision'], 'ask')

    def test_new_unconfirmed_cannot_leave_older_permission_true(self):
        ctx, extraction = fixture()
        add_claim(ctx, extraction, 'm2', permission='unconfirmed', time=159.5)
        self.assertEqual(decide_handoff(ctx, extraction)['permission']['value'], 'unknown')

    def test_future_statement_cannot_grant_current_permission(self):
        ctx, extraction = fixture()
        extraction['claims'][0]['permission']['tense'] = 'future'
        self.assertEqual(decide_handoff(ctx, extraction)['permission']['value'], 'unknown')

    def test_schema_quote_cycle_and_duplicate_fail_closed(self):
        ctx, extraction = fixture()
        bad = deepcopy(extraction)
        bad['claims'][0]['permission']['quote'] = 'not in report'
        with self.assertRaises(IntentError):
            validate_handoff_extraction(bad, ctx)
        bad = deepcopy(extraction)
        bad['claims'].append(deepcopy(bad['claims'][0]))
        with self.assertRaises(IntentError):
            validate_handoff_extraction(bad, ctx)
        add_claim(ctx, extraction, 'm2', time=159.0, refs=('m1',))
        extraction['claims'][0]['references'] = ['m2']
        with self.assertRaises(IntentError):
            validate_handoff_extraction(extraction, ctx)

    def test_absent_and_invalid_correction_rejected(self):
        ctx, extraction = fixture()
        bad = deepcopy(extraction)
        bad['claims'][0]['permission'] = {**absent_opinion(), 'quote': 'parcel'}
        with self.assertRaises(IntentError):
            validate_handoff_extraction(bad, ctx)
        add_claim(ctx, extraction, 'm2', permission='confirm', time=159.5)
        extraction['claims'][1]['permission']['supersedes'] = ['missing']
        with self.assertRaises(IntentError):
            validate_handoff_extraction(extraction, ctx)

    def test_nan_context_and_non_boolean_snapshot_rejected(self):
        ctx, extraction = fixture()
        ctx['time'] = float('nan')
        with self.assertRaises(IntentError):
            decide_handoff(ctx, extraction)
        with self.assertRaises(ValueError):
            PhysicalSnapshot(160.0, REQUIRED_FACTS, 'true', True)

    def test_rule_frontends_share_visible_input_and_schema(self):
        ctx = context()
        ctx['task_updates'] = [{'id': 'm1', 'time': 159.0, 'speaker': 'go2',
                               'message': 'parcel 在 goal 现在允许卸货，现在已准备好接收。',
                               'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'}]
        visible = semantic_input(ctx)
        self.assertEqual(set(visible), {'request_id', 'target', 'reports'})
        for method in ('template', 'lexical'):
            extraction = rule_extract(visible, method)
            self.assertEqual(decide_handoff(ctx, extraction)['report_decision'], 'proceed')

    def test_lexical_direct_negation_not_permission(self):
        ctx = context()
        ctx['task_updates'] = [{'id': 'm1', 'time': 159.0, 'speaker': 'go2',
                               'message': 'parcel 在 goal 不允许卸货，已准备好接收。',
                               'robot': 'fetch1', 'action': ACTION, 'source': 'controlled_peer_report'}]
        extraction = rule_extract(semantic_input(ctx), 'lexical')
        self.assertEqual(decide_handoff(ctx, extraction)['permission']['value'], 'false')

    def test_mixed_object_and_indirect_negation_never_grant(self):
        texts = ('parcel 在 goal 等待核实。spare_box 在 shelf 现在允许卸货，现在已准备好接收。',
                 'parcel 在 goal 并非现在允许卸货；现在已准备好接收。')
        for text, method in product(texts, ('template', 'lexical')):
            ctx, _ = fixture()
            ctx['task_updates'][0]['message'] = text
            extraction = rule_extract(semantic_input(ctx), method)
            self.assertNotEqual(decide_handoff(ctx, extraction)['report_decision'], 'proceed')

    def test_template_new_uncertainty_blocks_older_permission(self):
        ctx, extraction = fixture()
        ctx['task_updates'][0]['message'] = 'parcel 在 goal 现在允许卸货，现在已准备好接收。'
        add_claim(ctx, extraction, 'm2', time=159.5)
        ctx['task_updates'][1]['message'] = 'parcel 在 goal 现在允许卸货尚未确认。'
        result = decide_handoff(ctx, rule_extract(semantic_input(ctx), 'template'))
        self.assertEqual(result['permission']['value'], 'unknown')

    def test_expired_permission_correction_does_not_pollute_readiness(self):
        ctx, extraction = fixture('deny', 'absent')
        ctx['task_updates'][0]['time'] = 1.0
        correction = add_claim(ctx, extraction, 'm2', permission='confirm', readiness='confirm', time=159.5)
        correction['permission']['supersedes'] = ['m1']
        result = decide_handoff(ctx, extraction)
        self.assertEqual((result['permission']['value'], result['readiness']['value']), ('unknown', 'true'))

    def test_later_clean_update_resolves_old_dependency_block(self):
        ctx, extraction = fixture('absent', 'absent')
        ctx['task_updates'][0]['time'] = 1.0
        add_claim(ctx, extraction, 'm2', readiness='deny', time=158.0, refs=('m1',))
        self.assertEqual(decide_handoff(ctx, extraction)['readiness']['value'], 'unknown')
        add_claim(ctx, extraction, 'm3', readiness='confirm', time=159.5)
        self.assertEqual(decide_handoff(ctx, extraction)['readiness']['value'], 'true')

    def test_transport_failure_retained_no_retry(self):
        ctx, _ = fixture()
        client = HandoffReportClient('test-key', timeout=1)
        with patch('tasks.fetch_go2_delivery.handoff_frontends.subprocess.run') as call:
            call.return_value.returncode = 35
            with self.assertRaisesRegex(IntentError, 'transport_exit_35'):
                client.extract(ctx, semantic_input(ctx))
            self.assertEqual(call.call_count, 1)


if __name__ == '__main__':
    unittest.main()
