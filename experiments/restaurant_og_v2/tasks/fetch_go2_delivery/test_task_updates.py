"""Regression tests for recipient updates; these fixtures are not physical experiments."""
from pathlib import Path
from concurrent.futures import Future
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
from tasks.fetch_go2_delivery.task_updates import HandoffScenario, RuleCoordinator
from tasks.fetch_go2_delivery.test_neuro import FakeWorld, FakeClient, response


class TaskUpdateTests(unittest.TestCase):
    def runtime(self, coordinator=None, duration=.2):
        runtime = FetchGo2Runtime(FakeWorld(), coordinator=coordinator,
                                 scenario=HandoffScenario('handoff_hold', duration))
        runtime.plan()
        return runtime

    def eligible(self):
        runtime = self.runtime()
        skill = next(s for s in runtime.models.values() if s.key == 'unload')
        runtime._facts.update(skill.model.pre)
        runtime.scenario.update(runtime)
        return runtime, skill

    def poll(self, coordinator, runtime):
        for _ in range(200):
            coordinator.poll(runtime)
            if not coordinator.pending:
                return
            time.sleep(.001)
        self.fail('Fixture did not respond')

    def test_original_bt_attempt_is_recorded_not_automatically_delayed(self):
        runtime = self.runtime()
        for _ in range(30):
            runtime.step()
            if runtime.world.failure_reason:
                break
        self.assertEqual(len(runtime.scenario.violations), 1)
        self.assertNotIn('Unload(fetch1,parcel,goal)', runtime.world.requests)
        self.assertFalse(runtime.success())

    def test_rule_waits_then_completes_without_physics_changes(self):
        rule = RuleCoordinator()
        runtime = self.runtime(rule)
        for _ in range(100):
            runtime.step()
            runtime.refresh()
            if runtime.success():
                break
        self.assertTrue(runtime.success(), runtime.world.failure_reason)
        self.assertEqual(len(runtime.world.requests), 7)
        self.assertFalse(runtime.scenario.violations)
        self.assertEqual([r['decision'] for r in rule.records if r['action'].startswith('Unload(')], ['wait', 'proceed'])
        self.assertGreaterEqual(runtime.scenario.released_at - runtime.scenario.started_at, .2)

    def test_scenario_never_modifies_physical_facts(self):
        runtime = self.runtime()
        skill = next(s for s in runtime.models.values() if s.key == 'unload')
        runtime._facts.update(skill.model.pre)
        before = set(runtime.world.facts)
        runtime.scenario.update(runtime)
        self.assertEqual(runtime.world.facts, before)
        self.assertFalse(any('Recipient' in p for p in runtime.state))

    def test_release_is_clock_based_not_controller_based(self):
        runtime, skill = self.eligible()
        start = runtime.scenario.started_at
        runtime.world.sim_time = start + .19
        runtime.scenario.update(runtime)
        self.assertIsNone(runtime.scenario.released_at)
        runtime.world.sim_time = start + .21
        runtime.scenario.update(runtime)
        self.assertIsNotNone(runtime.scenario.released_at)
        self.assertEqual(runtime.scenario.revision('fetch1', skill), 2)

    def test_context_cannot_see_future_release_time(self):
        runtime, skill = self.eligible()
        coordinator = IntentCoordinator(FakeClient(), scope='task-updates')
        try:
            context = coordinator.context('fetch1', skill, runtime, 'test')
            encoded = json.dumps(context)
            self.assertNotIn('hold_seconds', encoded)
            self.assertNotIn('released_at', encoded)
            self.assertEqual(len(context['task_updates']), 1)
            self.assertEqual(context['task_updates'], runtime.scenario.messages('fetch1', skill))
            self.assertIn('recipient-1', context['evidence_ids'])
        finally:
            coordinator.close()

    def test_event_scope_does_not_call_model_for_unaffected_skill(self):
        runtime, _ = self.eligible()
        coordinator = IntentCoordinator(FakeClient(), scope='task-updates')
        try:
            skill = next(s for s in runtime.models.values() if s.key == 'retreat0')
            self.assertTrue(coordinator.permit('fetch0', skill, runtime))
            self.assertEqual(coordinator.calls, 0)
        finally:
            coordinator.close()

    def test_model_wait_latches_until_new_message_then_requeries(self):
        runtime, skill = self.eligible()
        coordinator = IntentCoordinator(FakeClient(('wait', 'proceed')), scope='task-updates')
        try:
            self.assertFalse(coordinator.permit('fetch1', skill, runtime))
            self.poll(coordinator, runtime)
            for _ in range(10):
                self.assertFalse(coordinator.permit('fetch1', skill, runtime))
            self.assertEqual(coordinator.calls, 1)
            runtime.world.sim_time += .21
            runtime.scenario.update(runtime)
            self.assertFalse(coordinator.permit('fetch1', skill, runtime))
            self.poll(coordinator, runtime)
            self.assertTrue(coordinator.permit('fetch1', skill, runtime))
            self.assertEqual(coordinator.calls, 2)
        finally:
            coordinator.close()

    def test_model_proceed_is_not_silently_replaced_by_rule_wait(self):
        runtime, skill = self.eligible()
        coordinator = IntentCoordinator(FakeClient(), scope='task-updates')
        try:
            coordinator.permit('fetch1', skill, runtime)
            self.poll(coordinator, runtime)
            self.assertTrue(coordinator.permit('fetch1', skill, runtime))
            self.assertFalse(runtime.scenario.before_start(runtime, 'fetch1', skill))
            self.assertEqual(len(runtime.scenario.violations), 1)
        finally:
            coordinator.close()

    def test_pending_response_invalidated_by_new_message(self):
        runtime, skill = self.eligible()
        coordinator = IntentCoordinator(FakeClient())
        try:
            context = coordinator.context('fetch1', skill, runtime, 'old')
            future = Future()
            coordinator.pending['fetch1'] = (future, skill, context)
            runtime.world.sim_time += .21
            runtime.scenario.update(runtime)
            decision = parse_decision(json.dumps(response(context)), context)
            future.set_result((decision, {}))
            coordinator.poll(runtime)
            self.assertFalse(coordinator.accepted)
            self.assertEqual(coordinator.records[-1]['event'], 'stale_response')
        finally:
            coordinator.close()

    def test_accepted_permission_invalidated_by_revision(self):
        runtime, skill = self.eligible()
        coordinator = IntentCoordinator(FakeClient())
        try:
            coordinator.accepted[('fetch1', skill.key)] = runtime.world.sim_time
            coordinator.accepted_revision[('fetch1', skill.key)] = 0
            self.assertFalse(coordinator.permit('fetch1', skill, runtime))
        finally:
            coordinator.close()

    def test_expired_permission_cannot_bypass_exhausted_budget(self):
        runtime, skill = self.eligible()
        coordinator = IntentCoordinator(FakeClient(), max_calls=1)
        try:
            coordinator.calls = 1
            coordinator.accepted[('fetch1', skill.key)] = runtime.world.sim_time - 121
            self.assertFalse(coordinator.permit('fetch1', skill, runtime))
            self.assertIsNotNone(runtime.world.failure_reason)
        finally:
            coordinator.close()

    def test_stale_error_cannot_grant_new_revision_permission(self):
        from tasks.fetch_go2_delivery.intent_client import IntentError
        runtime, skill = self.eligible()
        coordinator = IntentCoordinator(FakeClient(), on_error='bt')
        try:
            context = coordinator.context('fetch1', skill, runtime, 'old-error')
            future = Future()
            coordinator.pending['fetch1'] = (future, skill, context)
            runtime.world.sim_time += .21
            runtime.scenario.update(runtime)
            future.set_exception(IntentError('invalid_json'))
            coordinator.poll(runtime)
            self.assertFalse(coordinator.accepted)
            self.assertFalse(coordinator.degraded)
            self.assertIsNone(runtime.world.failure_reason)
        finally:
            coordinator.close()

    def test_unknown_success_receipt_is_rejected(self):
        runtime = self.runtime()
        runtime.world.jobs['fetch0'] = {'key': 'Unknown(fetch0)', 'status': 'success'}
        runtime.refresh()
        self.assertIsNotNone(runtime.world.failure_reason)

    def test_wrong_owner_success_receipt_is_rejected(self):
        runtime = self.runtime()
        skill = next(s for s in runtime.models.values() if s.key == 'nav0')
        runtime.started.add(skill.key)
        runtime.world.jobs['fetch1'] = {'key': skill.model.name, 'status': 'success'}
        runtime.refresh()
        self.assertIsNotNone(runtime.world.failure_reason)
        self.assertNotIn(skill.key, runtime.completed)

    def test_latency_only_wait_fails_adaptation_check(self):
        from tasks.fetch_go2_delivery.task_updates import validate_adaptation
        runtime, skill = self.eligible()
        runtime.world.sim_time += .21
        runtime.scenario.update(runtime)
        coordinator = IntentCoordinator(FakeClient())
        try:
            context = coordinator.context('fetch1', skill, runtime, 'release-only')
            records = [{'event': 'request', 'context': context},
                       {'event': 'response', 'time': runtime.world.sim_time,
                        'decision': response(context)}]
            report = validate_adaptation(records, runtime.scenario)
            self.assertTrue(report['valid_release_proceed'])
            self.assertFalse(report['valid_hold_wait'])
            self.assertFalse(report['model_wait_then_resume'])
        finally:
            coordinator.close()

    def test_no_release_never_counts_as_success(self):
        runtime = self.runtime(RuleCoordinator(), duration=1000)
        for _ in range(100):
            runtime.step()
            runtime.refresh()
        self.assertFalse(runtime.success())
        self.assertNotIn('unload', runtime.completed)
        self.assertIsNone(runtime.scenario.released_at)


if __name__ == '__main__':
    unittest.main()
