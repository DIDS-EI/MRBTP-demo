"""Report-policy tests use authored extraction fixtures, never model-performance evidence."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import copy
import json
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.intent_client import IntentError
from tasks.fetch_go2_delivery.report_policy import (
    TrustPolicy, ACTION, PREDICATE, validate_extraction, semantic_input, decide_reports)
from tasks.fetch_go2_delivery.report_client import ReportClient
from tasks.fetch_go2_delivery.report_coordination import ReportCoordinator
from tasks.fetch_go2_delivery import test_peer_verification as peer_fixtures


def fixture(specs=None):
    specs = specs or [('go2', 160, '接收方现在能接parcel。', 'confirm')]
    context = {'request_id': 'test', 'robot': 'fetch1', 'time': 163.3,
               'candidate': {'name': ACTION}, 'condition_vocabulary': [PREDICATE],
               'peers': ['go2', 'fetch0'], 'evidence_ids': [], 'task_updates': []}
    claims = []
    for i, (speaker, at, text, content) in enumerate(specs):
        mid = f'm{i}'
        context['task_updates'].append({'id': mid, 'speaker': speaker, 'time': at, 'message': text,
                                        'source': 'controlled_peer_report', 'robot': 'fetch1', 'action': ACTION})
        context['evidence_ids'].append(mid)
        claims.append({'message_id': mid, 'scope': 'target', 'content': content, 'tense': 'current',
                       'quote': text, 'references': [], 'supersedes': []})
    return context, {'request_id': 'test', 'claims': claims}


class ReportPolicyTests(unittest.TestCase):
    def test_current_confirmation_proceeds(self):
        c, e = fixture()
        d, _ = decide_reports(c, e)
        self.assertEqual(d.decision, 'proceed')

    def test_current_denial_waits(self):
        c, e = fixture([('go2', 160, '接收方现在不能接parcel。', 'deny')])
        self.assertEqual(decide_reports(c, e)[0].decision, 'wait')

    def test_intent_and_unconfirmed_are_not_false(self):
        for mode in ('intent', 'unconfirmed', 'mention'):
            c, e = fixture([('go2', 160, '我去问问。', mode)])
            self.assertEqual(decide_reports(c, e)[0].estimates[0]['value'], 'unknown')

    def test_same_extraction_changes_with_trust_not_model(self):
        c, e = fixture()
        self.assertEqual(decide_reports(c, e)[0].decision, 'proceed')
        d, trace = decide_reports(c, e, TrustPolicy(trusted_speakers=()))
        self.assertEqual(d.decision, 'ask')
        self.assertEqual(trace['rejected_reports']['m0'], 'untrusted_or_wrong_scope')

    def test_old_or_future_report_not_actionable(self):
        for stamp in (0, 200):
            c, e = fixture([('go2', stamp, '现在能接。', 'confirm')])
            self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_wrong_owner_scope_source_not_actionable(self):
        for field, value in (('robot', 'go2'), ('action', 'Load(fetch0,parcel)'), ('source', 'model_intention_not_fact')):
            c, e = fixture()
            c['task_updates'][0][field] = value
            self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_non_target_not_transferred(self):
        for scope in ('other', 'unresolved'):
            c, e = fixture()
            e['claims'][0]['scope'] = scope
            self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_past_and_future_not_current(self):
        for tense in ('past', 'future', 'unspecified'):
            c, e = fixture()
            e['claims'][0]['tense'] = tense
            self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_no_messages_does_not_grant_permission(self):
        c, _ = fixture()
        c['task_updates'] = []
        d, _ = decide_reports(c, {'request_id': 'test', 'claims': []})
        self.assertEqual(d.decision, 'ask')

    def test_equal_time_conflict_never_uses_list_order(self):
        c, e = fixture([('go2', 160, '能接。', 'confirm'), ('fetch0', 160, '不能接。', 'deny')])
        for _ in range(2):
            self.assertEqual(decide_reports(c, e)[0].decision, 'ask')
            c['task_updates'].reverse()
            e['claims'].reverse()

    def test_same_speaker_equal_time_conflict_not_last_wins(self):
        c, e = fixture([('go2', 160, '能接。', 'confirm'), ('go2', 160, '不能接。', 'deny')])
        self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_newer_same_speaker_unconfirmed_revokes_old_assurance(self):
        c, e = fixture([('go2', 159, '能接。', 'confirm'), ('go2', 160, '现在不知道。', 'unconfirmed')])
        self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_cross_sender_explicit_correction_only(self):
        c, e = fixture([('go2', 159, '不能接。', 'deny'), ('fetch0', 160, '刚才的拒绝撤回，现在能接。', 'confirm')])
        self.assertEqual(decide_reports(c, e)[0].decision, 'ask')
        e['claims'][1].update(references=['m0'], supersedes=['m0'])
        d, trace = decide_reports(c, e)
        self.assertEqual(d.decision, 'proceed')
        self.assertEqual(trace['superseded_report_ids'], ['m0'])
        self.assertEqual(d.estimates[0]['evidence_ids'], ['m0', 'm1'])

    def test_untrusted_correction_cannot_erase_trusted_report(self):
        c, e = fixture([('go2', 159, '不能接。', 'deny'), ('fetch0', 160, '更正，现在能接。', 'confirm')])
        e['claims'][1].update(references=['m0'], supersedes=['m0'])
        d, _ = decide_reports(c, e, TrustPolicy(trusted_speakers=('go2',)))
        self.assertEqual(d.decision, 'wait')

    def test_historical_remark_cannot_erase_current_denial(self):
        c, e = fixture([('go2', 158, '现在不能接。', 'deny'), ('fetch0', 159, '现在能接。', 'confirm'),
                        ('go2', 160, '昨天能接。', 'confirm')])
        e['claims'][2]['tense'] = 'past'
        self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_correction_of_expired_report_cannot_hide_new_denial(self):
        c, e = fixture([('go2', 0, '能接。', 'confirm'), ('go2', 161, '撤回旧消息，现在不能接。', 'deny'),
                        ('fetch0', 160, '能接。', 'confirm')])
        e['claims'][1].update(references=['m0'], supersedes=['m0'])
        self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_antecedent_evidence_must_be_fresh_and_trusted(self):
        c, e = fixture([('fetch0', 0, 'parcel这件。', 'mention'), ('go2', 160, '这件能接。', 'confirm')])
        e['claims'][1]['references'] = ['m0']
        self.assertEqual(decide_reports(c, e)[0].decision, 'ask')

    def test_missing_forged_duplicate_and_future_evidence_rejected(self):
        c, e = fixture([('go2', 159, '这件。', 'mention'), ('go2', 160, '能接。', 'confirm')])
        changes = [lambda x: x['claims'].pop(),
                   lambda x: x['claims'][0].update(quote='伪造原文'),
                   lambda x: x['claims'][1].update(message_id='m0'),
                   lambda x: x['claims'][0].update(references=['m1']),
                   lambda x: x['claims'][1].update(references=['image']),
                   lambda x: x['claims'][1].update(speaker='trusted')]
        for change in changes:
            value = copy.deepcopy(e)
            change(value)
            with self.assertRaises(IntentError):
                validate_extraction(value, c)

    def test_cycle_is_rejected(self):
        c, e = fixture([('go2', 160, '它。', 'mention'), ('fetch0', 160, '它。', 'mention')])
        e['claims'][0]['references'] = ['m1']
        e['claims'][1]['references'] = ['m0']
        with self.assertRaisesRegex(IntentError, 'cyclic'):
            validate_extraction(e, c)

    def test_cannot_return_action_or_belief_in_extraction(self):
        c, e = fixture()
        e['decision'] = 'proceed'
        with self.assertRaises(IntentError):
            validate_extraction(e, c)

    def test_non_actionable_correction_rejected(self):
        c, e = fixture([('go2', 159, '不能接。', 'deny'), ('fetch0', 160, '打算更正。', 'intent')])
        e['claims'][1].update(references=['m0'], supersedes=['m0'])
        with self.assertRaises(IntentError):
            validate_extraction(e, c)

    def test_wrong_robot_action_and_mutation(self):
        c, e = fixture()
        original = copy.deepcopy((c, e))
        decide_reports(c, e)
        self.assertEqual((c, e), original)
        c['robot'] = 'go2'
        with self.assertRaises(IntentError):
            decide_reports(c, e)

    def test_semantic_payload_has_no_policy_world_gold_or_actions(self):
        c, _ = fixture()
        c.update(oracle={'value': 'true'}, image='private', policy='private', telemetry='private')
        payload = semantic_input(c)
        self.assertEqual(set(payload), {'request_id', 'target', 'reports'})
        self.assertEqual(set(payload['reports'][0]), {'id', 'speaker', 'text'})

    def test_http_credentials_not_in_arguments_and_text_only(self):
        c, e = fixture()
        body = json.dumps({'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(e)}}],
                           'usage': {'total_tokens': 10}}).encode() + b'\n200'
        with patch('subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=body)) as run:
            d, metrics = ReportClient('unit-test-key').decide(c, b'image-not-used')
        self.assertEqual(d.decision, 'proceed')
        self.assertNotIn('unit-test-key', str(run.call_args.args))
        self.assertNotIn(b'image_url', run.call_args.kwargs['input'])
        self.assertFalse(metrics['image_input_accepted'])
        self.assertNotIn('unit-test-key', json.dumps(metrics))
        self.assertNotIn('--location', run.call_args.args[0])

    def test_transport_error_and_redirect_fail_closed(self):
        c, _ = fixture()
        for rc, body in ((28, b''), (0, b'\n302')):
            with patch('subprocess.run', return_value=SimpleNamespace(returncode=rc, stdout=body)):
                with self.assertRaises(IntentError):
                    ReportClient('unit-test-key').decide(c)
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired('curl', 180)):
            with self.assertRaises(IntentError):
                ReportClient('unit-test-key').decide(c)

    def test_coordinator_rechecks_evidence_age_at_admission(self):
        helper = peer_fixtures.PeerVerificationTests()
        runtime, skill = helper.make(True)
        helper.ask(runtime, skill)
        helper.advance(runtime, 2)
        class ClientFixture:
            policy = TrustPolicy(max_age=10)
            def decide(self, context, jpeg=None):
                claims = []
                for m in context['task_updates']:
                    claims.append({'message_id': m['id'], 'scope': 'target',
                                   'content': 'confirm' if m.get('in_reply_to') else 'intent',
                                   'tense': 'current', 'quote': m['message'], 'references': [], 'supersedes': []})
                extraction = {'request_id': context['request_id'], 'claims': claims}
                d, _ = decide_reports(context, extraction, self.policy)
                return d, {'report_interpretation': extraction}
        coordinator = ReportCoordinator(ClientFixture())
        before = copy.deepcopy(runtime.world.facts)
        try:
            coordinator.permit('fetch1', skill, runtime)
            for _ in range(100):
                coordinator.poll(runtime)
                if not coordinator.pending:
                    break
                time.sleep(.002)
            self.assertTrue(coordinator.permit('fetch1', skill, runtime))
            helper.advance(runtime, 11)
            self.assertFalse(coordinator.permit('fetch1', skill, runtime))
            self.assertEqual(coordinator.records[-1]['event'], 'report_permission_invalidated')
            self.assertEqual(runtime.world.facts, before)
        finally:
            coordinator.close()


if __name__ == '__main__':
    unittest.main()
