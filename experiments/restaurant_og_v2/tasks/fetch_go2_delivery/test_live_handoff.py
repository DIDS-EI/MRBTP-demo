"""Live async boundaries with mocked network; no API or physics requests."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import threading
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.live_handoff import LiveExtraction, LimitedUnloadCoordinator, report_context, live_start_check
from tasks.fetch_go2_delivery.handoff_contract import REQUIRED_FACTS, TrustPolicy
from tasks.fetch_go2_delivery.handoff_frontends import rule_extract
from tasks.fetch_go2_delivery.report_policy import semantic_input
from tasks.fetch_go2_delivery.intent_client import IntentError


def runtime():
    world = SimpleNamespace(sim_time=200.0, observe=lambda: set(REQUIRED_FACTS), jobs={}, resources={})
    return SimpleNamespace(world=world, completed=set())


def finished_task(ctx, now=20.0):
    report = ctx['task_updates'][0]
    extraction = {'request_id': ctx['request_id'], 'claims': [
        {'message_id': report['id'], 'scope': 'target', 'references': [],
         **{d: {'content': 'confirm', 'tense': 'current', 'quote': report['message'], 'supersedes': []}
            for d in ('permission', 'readiness')}}]}
    return SimpleNamespace(request={'context': deepcopy(ctx), 'submitted_at': 0.0},
                           outcome={'status': 'valid', 'extraction': extraction, 'completed_at': now})


class LiveHandoffTests(unittest.TestCase):
    def test_async_thread_does_not_block_main_or_retry(self):
        release, started = threading.Event(), threading.Event()
        ctx = report_context('test', 0.0)
        def extract(context, visible):
            started.set()
            release.wait(2)
            return rule_extract(visible, 'lexical'), {'wall_seconds': 1}
        task = LiveExtraction(SimpleNamespace(extract=Mock(side_effect=extract)), clock=lambda: 1.0)
        try:
            task.submit(ctx, 10.0)
            self.assertTrue(started.wait(1))
            self.assertIsNone(task.poll(20.0))
            ctx['task_updates'][0]['message'] = 'changed'
            self.assertNotEqual(ctx, task.request['context'])
            with self.assertRaises(RuntimeError):
                task.submit(ctx, 30.0)
            release.set()
            task.future.result(timeout=2)
            self.assertEqual(task.poll(50.0)['status'], 'valid')
            self.assertEqual(task.outcome['observed_sim_time'], 50.0)
            self.assertEqual(task.client.extract.call_count, 1)
        finally:
            release.set()
            task.close()

    def test_transport_error_retained_once(self):
        ctx = report_context('test', 0.0)
        task = LiveExtraction(SimpleNamespace(extract=Mock(side_effect=IntentError('transport_exit_28'))), clock=lambda: 1.0)
        try:
            task.submit(ctx, 10.0)
            task.future.result(timeout=2)
            self.assertEqual(task.poll(30.0)['reason'], 'transport_exit_28')
            self.assertEqual(task.client.extract.call_count, 1)
            self.assertFalse(live_start_check(runtime(), ctx, task, now=2)['start_allowed'])
        finally:
            task.close()

    def test_wall_clock_not_simulation_clock_controls_ttl(self):
        ctx = report_context('test', 0.0)
        task = finished_task(ctx, 130.0)
        result = live_start_check(runtime(), ctx, task, now=131.0)
        self.assertEqual(result['result']['permission']['value'], 'unknown')
        self.assertFalse(result['start_allowed'])
        fresh = live_start_check(runtime(), ctx, finished_task(ctx, 10.0), now=11.0)
        self.assertTrue(fresh['start_allowed'])
        self.assertEqual(fresh['snapshot']['observed_at'], 11.0)
        self.assertEqual(fresh['sim_time'], 200.0)

    def test_explicit_stress_ttl_does_not_change_primary_policy(self):
        ctx = report_context('test', 0.0)
        task = finished_task(ctx, 20.0)
        self.assertTrue(live_start_check(runtime(), ctx, task, now=21.0)['start_allowed'])
        self.assertFalse(live_start_check(runtime(), ctx, task, now=21.0, policy=TrustPolicy(max_age=5))['start_allowed'])

    def test_revision_and_pending_block(self):
        ctx = report_context('test', 0.0)
        task = finished_task(ctx)
        newer = report_context('test', 5.0, withdrawn=True)
        result = live_start_check(runtime(), newer, task, now=21.0)
        self.assertEqual(result['reason'], 'input_revision_changed')
        task.outcome = None
        self.assertFalse(live_start_check(runtime(), ctx, task, now=21.0)['start_allowed'])

    def test_unload_requires_both_base_and_new_gate_once_each(self):
        ctx = report_context('test', 0.0)
        task = finished_task(ctx)
        base = SimpleNamespace(permit=Mock(return_value=False))
        proxy = LimitedUnloadCoordinator(base, task, ctx, lambda: 21.0)
        skill = SimpleNamespace(key='unload')
        self.assertFalse(proxy.permit('fetch1', skill, runtime()))
        base.permit.assert_called_once()
        base.permit.return_value = True
        self.assertTrue(proxy.permit('fetch1', skill, runtime()))
        self.assertEqual(base.permit.call_count, 2)

    def test_other_skills_forward_unchanged_no_new_gate(self):
        base = SimpleNamespace(permit=Mock(return_value=True))
        proxy = LimitedUnloadCoordinator(base, None, None, lambda: 0.0)
        self.assertTrue(proxy.permit('go2', SimpleNamespace(key='walk'), runtime()))
        base.permit.assert_called_once()
        self.assertEqual(proxy.records, [])

    def test_current_resource_and_facts_can_block_fresh_report(self):
        ctx = report_context('test', 0.0)
        rt = runtime()
        self.assertTrue(live_start_check(rt, ctx, finished_task(ctx), now=21.0)['start_allowed'])
        rt.world.resources['unload_bay'] = 'fetch0'
        self.assertFalse(live_start_check(rt, ctx, finished_task(ctx), now=21.0)['start_allowed'])
        rt.world.resources.clear()
        rt.world.observe = lambda: set(REQUIRED_FACTS) - {'Clear(goal)'}
        self.assertFalse(live_start_check(rt, ctx, finished_task(ctx), now=21.0)['start_allowed'])

    def test_response_timestamp_after_now_cannot_authorize(self):
        ctx = report_context('test', 0.0)
        result = live_start_check(runtime(), ctx, finished_task(ctx, 30.0), now=21.0)
        self.assertEqual(result['reason'], 'invalid_response_clock')


if __name__ == '__main__':
    unittest.main()
