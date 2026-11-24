"""Read-only shadow and local execution dispatch regression, no model or physics calls."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.handoff_contract import ACTION, REQUIRED_FACTS
from tasks.fetch_go2_delivery.handoff_shadow import HandoffShadow, ReportPacket, executor_snapshot
from tasks.fetch_go2_delivery.execution_skill_interface import ExecutionSkillInterface
from tasks.fetch_go2_delivery.handoff_diagnostic_cases import cases
from tasks.fetch_go2_delivery.run_handoff_shadow import ControlledShadowReports


def runtime(now=160.0):
    physical = set(REQUIRED_FACTS) - {'Completed(nav1)', 'Completed(walk)', 'Completed(retreat0)'}
    world = SimpleNamespace(sim_time=now, observe=lambda: set(physical), jobs={}, resources={},
                            request=Mock(return_value=True), task={'robots_by_id': {}}, spec={})
    return SimpleNamespace(world=world, completed={'nav1', 'walk', 'retreat0'}, permissions={})


def packet(issued=159.0, received=159.0):
    case = cases()[0]
    ctx = deepcopy(case['context'])
    ctx['task_updates'][0]['time'] = issued
    return ctx, ReportPacket(ctx, case['gold_extraction'], issued, received)


class HandoffShadowTests(unittest.TestCase):
    def test_snapshot_separates_physical_from_verified_history(self):
        rt = runtime()
        result = executor_snapshot(rt)
        self.assertEqual(result.facts, REQUIRED_FACTS)
        rt.completed.remove('walk')
        self.assertNotIn('Completed(walk)', executor_snapshot(rt).facts)

    def test_jobs_and_resource_map_both_block_resource(self):
        rt = runtime()
        rt.world.resources['unload_bay'] = 'fetch0'
        self.assertFalse(executor_snapshot(rt).resource_free)
        rt.world.resources.clear()
        rt.world.jobs['fetch0'] = {'status': 'running', 'resources': ['unload_bay']}
        self.assertFalse(executor_snapshot(rt).resource_free)
        rt.world.jobs['fetch1'] = {'status': 'running', 'resources': []}
        self.assertFalse(executor_snapshot(rt).robot_idle)

    def test_observer_cannot_call_execution_or_write_permissions(self):
        rt = runtime()
        ctx, reply = packet()
        result = HandoffShadow().sample(rt, ctx, reply)
        self.assertTrue(result['would_start'])
        self.assertFalse(result['controls_execution'])
        rt.world.request.assert_not_called()
        self.assertEqual(rt.permissions, {})
        self.assertEqual(rt.completed, {'nav1', 'walk', 'retreat0'})

    def test_expired_at_receipt_not_call_submission(self):
        rt = runtime(290.0)
        ctx, reply = packet(159.0, 289.0)
        result = HandoffShadow().sample(rt, ctx, reply)
        self.assertEqual(result['decision'], 'ask')
        self.assertEqual(result['result']['permission']['value'], 'unknown')

    def test_pending_missing_and_clock_mismatch_never_start(self):
        rt = runtime()
        ctx, future = packet(159.0, 170.0)
        observer = HandoffShadow()
        for reply, clock in ((None, 'simulation'), (future, 'simulation'),
                             (packet()[1], 'wall_clock')):
            result = observer.sample(rt, ctx, reply, clock=clock)
            self.assertEqual(result['decision'], 'hold')
            self.assertFalse(result['would_start'])

    def test_revision_and_action_binding_fail_closed(self):
        ctx, reply = packet()
        observer = HandoffShadow()
        changed = deepcopy(ctx)
        changed['task_updates'][0]['message'] += ' new revision'
        self.assertEqual(observer.sample(runtime(), changed, reply)['reason'], 'report_input_or_revision_changed')
        changed['candidate']['name'] = 'Load(fetch0,parcel)'
        self.assertEqual(observer.sample(runtime(), changed, reply)['reason'], 'wrong_target_action')

    def test_packet_copies_input_and_extraction(self):
        ctx, reply = packet()
        ctx['task_updates'][0]['message'] = 'changed'
        self.assertNotEqual(ctx, reply.context)
        with self.assertRaises(ValueError):
            ReportPacket(ctx, reply.extraction, 160.0, 150.0)

    def test_malformed_extraction_cannot_start(self):
        ctx, reply = packet()
        bad = ReportPacket(ctx, {'request_id': ctx['request_id'], 'claims': []}, 159.0, 159.0)
        result = HandoffShadow().sample(runtime(), ctx, bad)
        self.assertEqual(result['status'], 'invalid')
        self.assertFalse(result['would_start'])

    def test_skill_interface_forwards_once_ignores_shadow_verdict(self):
        rt = runtime()
        request = {'name': ACTION, 'robot': 'fetch1', 'type': 'Unload', 'resources': ['unload_bay'],
                   'object': 'parcel', 'target': 'goal'}
        interface = ExecutionSkillInterface(rt.world, [request])
        interface.before_dispatch = lambda request: False
        self.assertTrue(interface.dispatch(request))
        rt.world.request.assert_called_once_with(request)
        self.assertEqual(interface.records[0]['localization_source'], 'mujoco_state_not_vision')

    def test_observer_error_does_not_veto_actual_request(self):
        rt = runtime()
        request = {'name': ACTION, 'robot': 'fetch1', 'type': 'Unload'}
        interface = ExecutionSkillInterface(rt.world, [request])
        interface.before_dispatch = Mock(side_effect=ValueError('observation failed'))
        self.assertTrue(interface.dispatch(request))
        rt.world.request.assert_called_once_with(request)
        self.assertEqual(interface.records[0]['observer_error'], 'ValueError')

    def test_arbitrary_motion_not_in_bt_cannot_be_dispatched(self):
        rt = runtime()
        interface = ExecutionSkillInterface(rt.world, [])
        with self.assertRaises(ValueError):
            interface.dispatch({'name': 'MoveTo', 'robot': 'fetch1', 'type': 'MoveTo'})
        rt.world.request.assert_not_called()
        self.assertFalse(interface.capabilities()['vision_localization'])

    def test_controlled_schedule_lifecycle_branches(self):
        case = cases()[0]
        source = {'extraction': case['gold_extraction'], 'metrics': {'semantic_input': {
            'reports': [{'id': 'm1', 'speaker': 'go2', 'text': case['context']['task_updates'][0]['message']}]}}}
        schedule = ControlledShadowReports(source)
        schedule.trigger = 10.0
        expected = {20.0: ('delayed_pending', 'hold'), 140.0: ('delayed_expired', 'ask'),
                    161.0: ('fresh', 'proceed'), 171.0: ('revision_changed', 'hold'),
                    181.0: ('withdrawn', 'wait'), 191.0: ('request_unavailable', 'hold'),
                    301.0: ('restored', 'proceed')}
        for now, (phase, decision) in expected.items():
            with self.subTest(phase=phase):
                actual, ctx, reply = schedule.at(now)
                self.assertEqual(actual, phase)
                self.assertEqual(HandoffShadow().sample(runtime(now), ctx, reply)['decision'], decision)


if __name__ == '__main__':
    unittest.main()
