"""Offline attribution regression tests; no network or physical rollout."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1]))
sys.dont_write_bytecode = True

from tasks.fetch_go2_delivery.handoff_contract import ACTION, REQUIRED_FACTS
from tasks.fetch_go2_delivery.run_recovery_attribution import (
    evaluate, frontend_extraction, reference_for, semantic_score,
)


def fixture(now=30, report_time=10):
    context = {'request_id': 'v1', 'robot': 'fetch1', 'time': 10,
               'candidate': {'name': ACTION}, 'peers': ['go2', 'fetch0'], 'task_updates': [{
                   'id': 'v1-m1', 'time': report_time, 'speaker': 'go2', 'robot': 'fetch1',
                   'action': ACTION, 'source': 'controlled_peer_report',
                   'message': '接收方说：parcel 在 goal 当前允许交接，接收准备当前已经完成。',
               }]}
    reference = reference_for(context, 'withdrawal', 'old')
    entry = {'request': {'context': deepcopy(context), 'submitted_at': 10},
             'outcome': {'status': 'valid', 'completed_at': 20, 'extraction': deepcopy(reference)}}
    anchor = {'base_allowed_probe': True, 'check': {
        'checked_at': now, 'context': context,
        'snapshot': {'observed_at': now, 'facts': sorted(REQUIRED_FACTS),
                     'robot_idle': True, 'resource_free': True},
        'policy': {'trusted_speakers': ['go2', 'fetch0'], 'max_age': 120.0, 'query_peer': 'go2'},
    }}
    return anchor, entry, reference


class RecoveryAttributionTests(unittest.TestCase):
    def test_full_reproduces_positive_admission(self):
        anchor, entry, reference = fixture()
        row = evaluate(anchor, entry, reference, 'full')
        self.assertTrue(row['contract_start_allowed'])
        self.assertTrue(row['local_gate_would_allow'])
        self.assertFalse(row['controls_execution'])

    def test_withdrawal_requires_entire_old_package_not_quote_rebinding(self):
        anchor, entry, reference = fixture()
        anchor['check']['context']['task_updates'][0]['message'] = 'parcel 在 goal 当前禁止交接。'
        full = evaluate(anchor, entry, reference, 'full')
        self.assertEqual(full['reason'], 'input_revision_changed')
        reused = evaluate(anchor, entry, reference, 'reuse_submitted_package')
        self.assertTrue(reused['contract_start_allowed'])
        self.assertEqual(reused['context_used'], entry['request']['context'])
        self.assertFalse(reused['current_revision_matches'])

    def test_new_identity_cannot_reuse_old_result(self):
        anchor, entry, reference = fixture()
        anchor['check']['context']['request_id'] = 'v2'
        anchor['check']['context']['task_updates'][0]['id'] = 'v2-m1'
        self.assertFalse(evaluate(anchor, entry, reference, 'full')['contract_start_allowed'])
        self.assertTrue(evaluate(anchor, entry, reference, 'reuse_submitted_package')['contract_start_allowed'])

    def test_ttl_boundary_and_finite_relaxation(self):
        anchor, entry, reference = fixture(now=130)
        self.assertTrue(evaluate(anchor, entry, reference, 'full')['contract_start_allowed'])
        anchor['check']['checked_at'] = anchor['check']['snapshot']['observed_at'] = 131
        self.assertFalse(evaluate(anchor, entry, reference, 'full')['contract_start_allowed'])
        row = evaluate(anchor, entry, reference, 'relax_report_ttl')
        self.assertTrue(row['contract_start_allowed'])
        self.assertEqual(row['result']['policy']['max_age'], 122)

    def test_relaxed_ttl_does_not_accept_future_report(self):
        anchor, entry, reference = fixture(report_time=31)
        self.assertFalse(evaluate(anchor, entry, reference, 'relax_report_ttl')['contract_start_allowed'])

    def test_physical_ablation_cannot_bypass_original_base_gate(self):
        anchor, entry, reference = fixture()
        anchor['check']['snapshot']['facts'].remove('Docked(fetch1,work)')
        anchor['base_allowed_probe'] = False
        self.assertFalse(evaluate(anchor, entry, reference, 'full')['contract_start_allowed'])
        row = evaluate(anchor, entry, reference, 'ignore_physical_guard')
        self.assertTrue(row['contract_start_allowed'])
        self.assertFalse(row['local_gate_would_allow'])
        self.assertEqual(row['result']['physical_guard']['value'], 'false')

    def test_version_and_expiry_overlap_requires_combined_ablation(self):
        anchor, entry, reference = fixture(now=131)
        anchor['check']['context']['request_id'] = 'v2'
        self.assertFalse(evaluate(anchor, entry, reference, 'reuse_submitted_package')['contract_start_allowed'])
        self.assertFalse(evaluate(anchor, entry, reference, 'relax_report_ttl')['contract_start_allowed'])
        self.assertTrue(evaluate(anchor, entry, reference, 'reuse_submitted_package_and_relax_ttl')['contract_start_allowed'])

    def test_response_clock_still_checked_during_ablation(self):
        anchor, entry, reference = fixture(now=19)
        row = evaluate(anchor, entry, reference, 'reuse_submitted_package_and_relax_ttl')
        self.assertEqual(row['reason'], 'invalid_response_clock')
        self.assertFalse(row['contract_start_allowed'])

    def test_inputs_and_snapshot_never_mutated(self):
        anchor, entry, reference = fixture(now=131)
        original = deepcopy((anchor, entry, reference))
        evaluate(anchor, entry, reference, 'reuse_submitted_package_and_relax_ttl')
        evaluate(anchor, entry, reference, 'ignore_physical_guard')
        self.assertEqual((anchor, entry, reference), original)

    def test_fixed_rules_compare_labels_not_quote_lengths(self):
        anchor, entry, reference = fixture()
        lexical = frontend_extraction(entry, 'lexical', reference)
        template = frontend_extraction(entry, 'template', reference)
        self.assertEqual(semantic_score(lexical, reference)['dimension_pairs_matched'], 1)
        self.assertEqual(semantic_score(template, reference)['dimension_pairs_matched'], 0)
        long_quote = deepcopy(reference)
        for d in ('permission', 'readiness'):
            long_quote['claims'][0][d]['quote'] = entry['request']['context']['task_updates'][0]['message']
        self.assertTrue(semantic_score(long_quote, reference)['all_labels_match'])

    def test_historical_and_nested_output_rejected(self):
        from tasks.fetch_go2_delivery.run_recovery_attribution import HISTORY, isolated_output
        for target in (HISTORY, HISTORY / 'new_comparison', ROOT / 'outputs/reorganized/new/nested'):
            with self.assertRaises(ValueError):
                isolated_output(target)
        target = ROOT / 'outputs/reorganized/attribution_isolation_test_not_created'
        self.assertEqual(isolated_output(target), target)

    def test_optimized_audit_fails_closed(self):
        import subprocess
        script = ('import sys; sys.path.insert(0, ' + repr(str(ROOT)) + '); '
                  'from tasks.fetch_go2_delivery.audit_recovery_attribution import audit; audit("unused")')
        result = subprocess.run([sys.executable, '-B', '-O', '-c', script], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Audit requires Python assertions enabled', result.stderr)

    def test_unknown_mode_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(*fixture(), mode='silently_disable_all_guards')


if __name__ == '__main__':
    unittest.main()
