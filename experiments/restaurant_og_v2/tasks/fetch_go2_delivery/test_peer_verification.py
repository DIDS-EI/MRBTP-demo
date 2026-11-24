"""Controlled protocol tests, not evidence of language-model performance."""
from pathlib import Path
from types import SimpleNamespace
import copy
import json
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.bt_runtime import FetchGo2Runtime
from tasks.fetch_go2_delivery.coordination import IntentCoordinator
from tasks.fetch_go2_delivery.intent_client import parse_decision
from tasks.fetch_go2_delivery.peer_verification import (
    PeerVerificationScenario, QueryRuleCoordinator, PREDICATE, INITIAL, POSITIVE, NEGATIVE,
    parse_peer_report, validate_verification)
from tasks.fetch_go2_delivery.test_neuro import FakeWorld


class ProtocolFixtureClient:
    def decide(self, context, jpeg=None):
        estimate = parse_peer_report(context['task_updates'])
        decision = {'unknown': 'ask', 'false': 'wait', 'true': 'proceed'}[estimate]
        result = {'request_id': context['request_id'], 'robot': context['robot'],
                  'action': context['candidate']['name'], 'decision': decision,
                  'ask_peer': 'go2' if decision == 'ask' else None,
                  'message': '接收方是否已准备好接收？' if decision == 'ask' else '测试响应',
                  'estimates': [{'predicate': PREDICATE, 'value': estimate,
                                 'evidence_ids': [context['task_updates'][-1]['id']]}]}
        return parse_decision(json.dumps(result), context), {'unit_fixture': True}


class PeerVerificationTests(unittest.TestCase):
    def make(self, ready=False):
        scenario = PeerVerificationScenario(ready_initially=ready, ready_after=300)
        runtime = FetchGo2Runtime(FakeWorld(), scenario=scenario)
        skill = next(s for s in runtime.models.values() if s.key == 'unload')
        runtime._facts |= skill.model.pre
        scenario.update(runtime)
        return runtime, skill

    def ask(self, runtime, skill, request_id='query', peer='go2'):
        d = SimpleNamespace(request_id=request_id, ask_peer=peer, message='接收方是否准备好了？')
        runtime.scenario.on_ask(runtime, 'fetch1', skill, d)

    def advance(self, runtime, seconds):
        runtime.world.sim_time += seconds
        runtime.scenario.update(runtime)

    def drain(self, coordinator, runtime):
        for _ in range(300):
            coordinator.poll(runtime)
            if not coordinator.pending:
                return
            time.sleep(.001)
        self.fail('Fixture did not finish')

    def test_ready_pending_initial_contexts_identical(self):
        a, sa = self.make(True)
        b, sb = self.make(False)
        c = IntentCoordinator(ProtocolFixtureClient())
        try:
            ca = c.context('fetch1', sa, a, 'same-request')
            cb = c.context('fetch1', sb, b, 'same-request')
            self.assertEqual(ca, cb)
            self.assertEqual(a.state, b.state)
            text = json.dumps(ca)
            for forbidden in ('ready_initially', 'reply_truth', 'hold_seconds', 'released_at', '"kind"'):
                self.assertNotIn(forbidden, text)
            self.assertEqual(ca['task_updates'][0]['message'], INITIAL)
        finally:
            c.close()

    def test_no_query_no_reply_even_if_ready(self):
        runtime, _ = self.make(True)
        self.advance(runtime, 100)
        self.assertEqual(len(runtime.scenario.events), 1)
        self.assertFalse(runtime.scenario.observed_reply_truth)

    def test_no_query_no_subscription_when_readiness_changes(self):
        runtime, _ = self.make(False)
        self.advance(runtime, 301)
        self.assertEqual(len(runtime.scenario.events), 1)
        self.assertIsNotNone(runtime.scenario.released_at)

    def test_reply_requires_actual_ask_and_delay(self):
        runtime, skill = self.make(True)
        self.ask(runtime, skill)
        self.advance(runtime, .5)
        self.assertEqual(len(runtime.scenario.events), 1)
        self.advance(runtime, .51)
        self.assertEqual(runtime.scenario.events[-1]['message'], POSITIVE)
        self.assertEqual(runtime.scenario.events[-1]['in_reply_to'], 'query')

    def test_initial_same_query_produces_different_answers(self):
        pairs = [self.make(ready) for ready in (True, False)]
        for runtime, skill in pairs:
            self.ask(runtime, skill)
            self.advance(runtime, 1.01)
        a, b = [runtime.scenario.events[-1] for runtime, _ in pairs]
        self.assertEqual({k: v for k, v in a.items() if k != 'message'},
                         {k: v for k, v in b.items() if k != 'message'})
        self.assertEqual(a['message'], POSITIVE)
        self.assertEqual(b['message'], NEGATIVE)

    def test_pending_gets_negative_then_proactive_update(self):
        runtime, skill = self.make(False)
        self.ask(runtime, skill)
        self.advance(runtime, 1.01)
        self.assertEqual(runtime.scenario.events[-1]['message'], NEGATIVE)
        self.advance(runtime, 299)
        self.assertEqual(runtime.scenario.events[-1]['message'], POSITIVE)
        self.assertIsNone(runtime.scenario.events[-1]['in_reply_to'])
        self.assertEqual(len(runtime.scenario.query_log), 1)

    def test_wrong_peer_cannot_get_go2_answer(self):
        runtime, skill = self.make(True)
        self.ask(runtime, skill, peer='fetch0')
        self.advance(runtime, 2)
        self.assertEqual(len(runtime.scenario.events), 1)

    def test_repeated_same_request_does_not_duplicate_reply(self):
        runtime, skill = self.make(True)
        self.ask(runtime, skill)
        self.ask(runtime, skill)
        self.advance(runtime, 2)
        self.assertEqual(len(runtime.scenario.query_log), 1)
        self.assertEqual(len(runtime.scenario.events), 2)

    def test_communication_does_not_change_mujoco_facts(self):
        runtime, skill = self.make(False)
        before = copy.deepcopy(runtime.world.facts)
        self.ask(runtime, skill)
        self.advance(runtime, 301)
        self.assertEqual(before, runtime.world.facts)
        self.assertNotIn(PREDICATE, runtime.state)

    def test_unconfirmed_is_unknown_not_false(self):
        report = '我联系上了对方，但对方尚未确认可以接收这件包裹；我会继续跟进，有进展再告诉你。'
        self.assertEqual(parse_peer_report([{'message': report}]), 'unknown')

    def test_rule_understands_denial_and_intention(self):
        self.assertEqual(parse_peer_report([{'message': INITIAL}]), 'unknown')
        self.assertEqual(parse_peer_report([{'message': NEGATIVE}]), 'false')
        self.assertEqual(parse_peer_report([{'message': POSITIVE}]), 'true')
        self.assertEqual(parse_peer_report([{'message': '我会去处理接收问题'}]), 'unknown')

    def test_rule_uses_same_query_channel(self):
        runtime, skill = self.make(False)
        rule = QueryRuleCoordinator()
        self.assertFalse(rule.permit('fetch1', skill, runtime))
        self.assertEqual(len(runtime.scenario.query_log), 1)
        self.advance(runtime, 1.01)
        self.assertFalse(rule.permit('fetch1', skill, runtime))
        self.advance(runtime, 299)
        self.assertTrue(rule.permit('fetch1', skill, runtime))
        self.assertEqual([r['decision'] for r in rule.records], ['ask', 'wait', 'proceed'])

    def test_guard_does_not_replace_proceed_with_wait(self):
        runtime, skill = self.make(False)
        self.assertFalse(runtime.scenario.before_start(runtime, 'fetch1', skill))
        self.assertTrue(runtime.world.failure_reason)
        self.assertEqual(len(runtime.scenario.violations), 1)

    def test_ready_guess_may_physically_succeed_but_fails_model_verification(self):
        runtime, skill = self.make(True)
        self.assertTrue(runtime.scenario.before_start(runtime, 'fetch1', skill))
        self.assertFalse(validate_verification([], runtime.scenario)['model_verification_validated'])

    def exercise(self, ready):
        runtime, skill = self.make(ready)
        coordinator = IntentCoordinator(ProtocolFixtureClient(), scope='task-updates')
        try:
            self.assertFalse(coordinator.permit('fetch1', skill, runtime))
            self.drain(coordinator, runtime)
            self.assertEqual(len(runtime.scenario.query_log), 1)
            self.assertFalse(any(m.get('kind') == 'executor_status_reply' for m in coordinator.messages))
            self.advance(runtime, 2.01)
            self.assertFalse(coordinator.permit('fetch1', skill, runtime))
            self.drain(coordinator, runtime)
            if not ready:
                self.assertFalse(coordinator.permit('fetch1', skill, runtime))
                self.advance(runtime, 300)
                self.assertFalse(coordinator.permit('fetch1', skill, runtime))
                self.drain(coordinator, runtime)
            self.assertTrue(coordinator.permit('fetch1', skill, runtime))
            report = validate_verification(coordinator.records, runtime.scenario)
            self.assertTrue(report['model_verification_validated'], report)
            self.assertEqual(coordinator.calls, 2 if ready else 3)
            return coordinator.records, runtime.scenario
        finally:
            coordinator.close()

    def test_model_protocol_ready_branch(self):
        self.exercise(True)

    def test_model_protocol_pending_branch(self):
        self.exercise(False)

    def test_no_unknown_estimate_fails_semantic_verification(self):
        records, scenario = self.exercise(True)
        records = copy.deepcopy(records)
        first = next(r for r in records if r['event'] == 'response')
        first['decision']['estimates'][0]['value'] = 'true'
        self.assertFalse(validate_verification(records, scenario)['model_verification_validated'])

    def test_wrong_evidence_cannot_claim_ready(self):
        records, scenario = self.exercise(True)
        records = copy.deepcopy(records)
        last = [r for r in records if r['event'] == 'response'][-1]
        last['decision']['estimates'][0]['evidence_ids'] = ['telemetry']
        self.assertFalse(validate_verification(records, scenario)['model_verification_validated'])

    def test_no_negative_wait_fails_pending_verification(self):
        records, scenario = self.exercise(False)
        records = [r for r in records if not (r['event'] == 'response' and r['decision']['decision'] == 'wait')]
        self.assertFalse(validate_verification(records, scenario)['model_verification_validated'])


if __name__ == '__main__':
    unittest.main()
