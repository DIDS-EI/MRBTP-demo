"""Pre-call gate tests use controlled local annotations, never network responses."""
from copy import deepcopy
from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.run_live_handoff import shadow_gate


def fixture():
    primary = {'status': 'evaluated', 'result': {d: {'value': 'true'} for d in ('permission', 'readiness')}}
    stress = {'status': 'evaluated', 'checked_at': 20, 'start_allowed': False, 'result': {
        d: {'value': 'unknown', 'rejected_reports': {'m1': 'stale_or_future_report'}} for d in ('permission', 'readiness')}}
    return [
        {'phase': 'expiry_stress', 'request': {'submitted_sim_time': 10, 'context': {'task_updates': [{'time': 0}]}},
         'outcome': {'status': 'valid', 'observed_sim_time': 30}, 'check': {'primary': primary, 'stress': stress}},
        {'phase': 'revision_change', 'request': {'submitted_sim_time': 30},
         'outcome': {'status': 'valid', 'observed_sim_time': 50},
         'check': {'primary': {'status': 'unavailable', 'reason': 'input_revision_changed'}}},
        {'phase': 'stable_current', 'request': {'submitted_sim_time': 50},
         'outcome': {'status': 'valid', 'observed_sim_time': 70}, 'check': {'primary': deepcopy(primary)}}]


class LiveAdmissionGateTests(unittest.TestCase):
    def gate(self, rows):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            (p / 'outcomes.json').write_text(json.dumps(rows))
            (p / 'result.json').write_text(json.dumps({'physical_success': True, 'errors': []}))
            return shadow_gate(p)

    def test_predeclared_three_different_evidence_gates_pass(self):
        self.assertTrue(self.gate(fixture())['passed'])

    def test_unknown_before_expiry_cannot_prove_expiry_gate(self):
        rows = fixture()
        rows[0]['check']['primary']['result']['readiness']['value'] = 'unknown'
        self.assertFalse(self.gate(rows)['passed'])

    def test_expired_under_both_policies_does_not_pass(self):
        rows = fixture()
        rows[0]['check']['stress']['checked_at'] = 130
        self.assertFalse(self.gate(rows)['passed'])

    def test_wrong_rejection_reason_not_expiry_proof(self):
        rows = fixture()
        rows[0]['check']['stress']['result']['permission']['rejected_reports']['m1'] = 'untrusted_or_wrong_action'
        self.assertFalse(self.gate(rows)['passed'])

    def test_cleanup_response_or_transport_error_never_enables(self):
        for kind in ('cleanup', 'transport'):
            rows = fixture()
            if kind == 'cleanup':
                rows[2]['observed_after_loop'] = True
            else:
                rows[2]['outcome']['status'] = 'error'
            self.assertFalse(self.gate(rows)['passed'])


if __name__ == '__main__':
    unittest.main()
