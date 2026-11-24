"""Fast isolated contract tests; fake physics/model tests are never research runs."""
from pathlib import Path
from types import SimpleNamespace
import copy
import json
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parents[1]))
sys.path.insert(0, str(ROOT))

from tasks.fetch_go2_delivery.bt_runtime import FetchGo2Runtime, skills, RestaurantAction
from tasks.fetch_go2_delivery.intent_client import IntentError, TokenLinkClient, parse_decision
from tasks.fetch_go2_delivery.coordination import IntentCoordinator


class FakeWorld:
    def __init__(self):
        self.task = {'goal': ['At(parcel,goal)', 'TrayEmpty(go2)', 'AtBase(fetch0,retreat)',
                              'AtBase(fetch1,retreat)', 'AtBase(go2,retreat)']}
        self.facts = {'At(parcel,source)', 'Clear(goal)', 'TrayEmpty(go2)', 'Docked(go2,pickup)',
                      'AtBase(go2,start)', 'AtBase(go2,initial)', 'HandEmpty(fetch0)', 'HandEmpty(fetch1)'}
        self.facts |= {f'AtBase({r},{p})' for r in ('fetch0', 'fetch1') for p in ('start', 'initial', 'retreat')}
        self.jobs = {}
        self.resources = {}
        self.failure_reason = None
        self.sim_time = 5.0
        self.models = {s.model.name: s for s in skills()}
        self.requests = []

    def observe(self):
        return set(self.facts)

    def request(self, action):
        for j in self.jobs.values():
            if j['status'] == 'running' and set(j['resources']) & set(action['resources']):
                return False
        self.jobs[action['robot']] = {'key': action['name'], 'status': 'running',
                                     'phase': 'unit_fixture', 'resources': action['resources']}
        self.requests.append(action['name'])
        return True

    def step(self):
        if self.failure_reason:
            return
        for job in self.jobs.values():
            if job['status'] == 'running':
                model = self.models[job['key']].model
                self.facts -= model.del_set
                self.facts |= {p for p in model.add if not p.startswith('Completed(')}
                job['status'] = 'success'
        self.sim_time += .02

    def fail(self, reason):
        self.failure_reason = self.failure_reason or reason


def response(context, decision='proceed'):
    return dict(request_id=context['request_id'], robot=context['robot'],
                action=context['candidate']['name'], decision=decision,
                message='仅测试模型接口', ask_peer='go2' if decision == 'ask' else None,
                estimates=[dict(predicate='On(parcel,go2)', value='unknown', evidence_ids=[])])


class FakeClient:
    def __init__(self, decisions=('proceed',)):
        self.decisions = list(decisions)
        self.contexts = []

    def decide(self, context, jpeg=None):
        self.contexts.append(context)
        decision = self.decisions.pop(0) if len(self.decisions) > 1 else self.decisions[0]
        if decision == 'error':
            raise IntentError('test_transport_error')
        value = parse_decision(json.dumps(response(context, decision)), context)
        return value, {'image_input_accepted': jpeg is not None, 'unit_test_fixture': True}


class RuntimeTests(unittest.TestCase):
    def runtime(self):
        runtime = FetchGo2Runtime(FakeWorld())
        runtime.plan()
        return runtime

    def test_actual_mrbpt_trees_complete_fixture(self):
        runtime = self.runtime()
        for _ in range(30):
            runtime.step()
            runtime.refresh()
            if runtime.success():
                break
        self.assertTrue(runtime.success(), runtime.world.failure_reason)
        self.assertEqual(len(runtime.world.requests), 7)
        self.assertEqual(len(runtime.completed), 7)
        self.assertEqual(len(runtime.agents), 3)
        self.assertTrue(all(a.generated_tree.btml is not None for a in runtime.agents))

    def test_load_receipt_required_before_walk(self):
        runtime = FetchGo2Runtime(FakeWorld())
        runtime.world.facts |= {'On(parcel,go2)'}
        runtime.refresh()
        walk = next(s for s in skills() if s.key == 'walk')
        self.assertFalse(walk.model.pre <= runtime.state)
        self.assertNotIn('Completed(load)', runtime.state)

    def test_unload_waits_for_real_navigation_and_retreat_receipts(self):
        skill = next(s for s in skills() if s.key == 'unload')
        self.assertTrue({'Completed(walk)', 'Completed(retreat0)'} <= skill.model.pre)

    def test_physical_postcondition_mismatch_fails(self):
        runtime = FetchGo2Runtime(FakeWorld())
        skill = next(s for s in skills() if s.key == 'load')
        runtime.started.add(skill.key)
        runtime.world.jobs['fetch0'] = {'key': skill.model.name, 'status': 'success'}
        runtime.refresh()
        self.assertIsNotNone(runtime.world.failure_reason)
        self.assertNotIn('load', runtime.completed)

    def test_unknown_running_job_cannot_be_authorized(self):
        runtime = self.runtime()
        runtime.world.jobs['fetch0'] = {'key': 'Injected(fetch0)', 'status': 'running', 'resources': []}
        runtime.step()
        self.assertIsNotNone(runtime.world.failure_reason)

    def test_running_job_is_reticked_without_restart(self):
        runtime = self.runtime()
        runtime.world.step = lambda: None
        runtime.step()
        first = list(runtime.world.requests)
        runtime.step()
        self.assertEqual(runtime.world.requests, first)
        self.assertEqual(set(runtime.permissions), {'fetch0', 'fetch1'})
        self.assertIsNone(runtime.world.failure_reason)

    def test_cross_robot_leaf_rejected(self):
        runtime = FetchGo2Runtime(FakeWorld())
        node = type('NavigateDock', (RestaurantAction,), {})('fetch0')
        node.bind_agent(SimpleNamespace(robot_id='fetch1', env=runtime))
        node.update()
        self.assertIn('another robot', runtime.world.failure_reason)

    def test_resource_conflict_waits_without_second_start(self):
        world = FakeWorld()
        action = next(s.request for s in skills() if s.key == 'nav0')
        self.assertTrue(world.request(action))
        other = dict(action, robot='fetch1', name='unit_conflict')
        self.assertFalse(world.request(other))

    def test_location_aliases_removed_by_navigation(self):
        nav = next(s for s in skills() if s.key == 'nav0')
        self.assertTrue({f'AtBase(fetch0,{p})' for p in ('start', 'initial', 'retreat')} <= nav.model.del_set)


class IntentTests(unittest.TestCase):
    def setUp(self):
        self.runtime = FetchGo2Runtime(FakeWorld())
        self.skill = next(s for s in skills() if s.key == 'nav0')
        self.coordinator = IntentCoordinator(FakeClient())
        self.context = self.coordinator.context('fetch0', self.skill, self.runtime, 'unit-request')

    def tearDown(self):
        self.coordinator.close()

    def parse(self, value):
        return parse_decision(json.dumps(value), self.context)

    def test_valid_response(self):
        self.assertEqual(self.parse(response(self.context)).decision, 'proceed')

    def test_identity_and_action_whitelist(self):
        for field, value in [('request_id', 'old'), ('robot', 'fetch1'), ('action', 'Unload(fetch1,parcel,goal)')]:
            payload = response(self.context)
            payload[field] = value
            with self.assertRaises(IntentError):
                self.parse(payload)

    def test_extra_fields_cannot_write_world(self):
        payload = response(self.context)
        payload['world_state'] = ['At(parcel,goal)']
        with self.assertRaises(IntentError):
            self.parse(payload)

    def test_unknown_evidence_rejected(self):
        payload = response(self.context)
        payload['estimates'][0].update(value='true', evidence_ids=['invented'])
        with self.assertRaises(IntentError):
            self.parse(payload)

    def test_claim_requires_evidence(self):
        payload = response(self.context)
        payload['estimates'][0]['value'] = 'true'
        with self.assertRaises(IntentError):
            self.parse(payload)

    def test_json_boolean_normalized_without_promoting_evidence(self):
        payload = response(self.context)
        payload['estimates'][0].update(value=True, evidence_ids=['telemetry'])
        self.assertEqual(self.parse(payload).estimates[0]['value'], 'true')
        payload['estimates'][0]['evidence_ids'] = []
        with self.assertRaises(IntentError):
            self.parse(payload)

    def test_invalid_json_and_types(self):
        for text in ('[]', 'not json', '```json\n{}\n```'):
            with self.assertRaises(IntentError):
                parse_decision(text, self.context)

    def test_no_credential_required_for_bt(self):
        with patch.dict('os.environ', {}, clear=True):
            with self.assertRaises(IntentError):
                TokenLinkClient()
            FetchGo2Runtime(FakeWorld())

    def wait_response(self):
        for _ in range(100):
            self.coordinator.poll(self.runtime)
            if not self.coordinator.pending:
                return
            time.sleep(.002)
        self.fail('unit client did not finish')

    def test_async_decision_does_not_mutate_facts(self):
        before = copy.deepcopy(self.runtime.world.facts)
        self.assertFalse(self.coordinator.permit('fetch0', self.skill, self.runtime))
        self.wait_response()
        self.assertTrue(self.coordinator.permit('fetch0', self.skill, self.runtime))
        self.assertEqual(before, self.runtime.world.facts)
        self.assertTrue(self.coordinator.beliefs['fetch0'])
        self.assertFalse(self.coordinator.beliefs['fetch1'])

    def test_wait_then_reobserve(self):
        self.coordinator.client = FakeClient(('wait', 'proceed'))
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.wait_response()
        self.assertFalse(self.coordinator.permit('fetch0', self.skill, self.runtime))
        self.runtime.world.sim_time += 3
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.wait_response()
        self.assertTrue(self.coordinator.permit('fetch0', self.skill, self.runtime))

    def test_ask_has_executor_reply_not_fabricated_model(self):
        self.coordinator.client = FakeClient(('ask',))
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.wait_response()
        self.assertEqual(self.coordinator.messages[-1]['kind'], 'executor_status_reply')

    def test_expired_reply_not_applied(self):
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.runtime.world.sim_time += 121
        self.wait_response()
        self.assertFalse(self.coordinator.accepted)
        self.assertEqual(self.coordinator.valid_responses, 0)

    def test_missing_precondition_invalidates_reply(self):
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.runtime._facts.discard('HandEmpty(fetch0)')
        self.wait_response()
        self.assertFalse(self.coordinator.accepted)

    def test_error_is_fail_closed_by_default(self):
        self.coordinator.client = FakeClient(('error',))
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.wait_response()
        self.assertIsNotNone(self.runtime.world.failure_reason)

    def test_transient_retry_never_authorizes_action(self):
        def timeout(*args):
            raise IntentError('transport_exit_28')
        self.coordinator.client = SimpleNamespace(decide=timeout)
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.wait_response()
        self.assertIsNone(self.runtime.world.failure_reason)
        self.assertFalse(self.coordinator.accepted)
        self.assertEqual(self.coordinator.records[-1]['event'], 'request_retry')
        self.coordinator.max_attempts = 1
        self.runtime.world.sim_time += 3
        self.assertFalse(self.coordinator.permit('fetch0', self.skill, self.runtime))
        self.assertIsNotNone(self.runtime.world.failure_reason)
        self.assertFalse(self.coordinator.degraded)

    def test_fallback_explicitly_degraded(self):
        self.coordinator.on_error = 'bt'
        self.coordinator.client = FakeClient(('error',))
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        self.wait_response()
        self.assertTrue(self.coordinator.degraded)
        self.assertTrue(self.coordinator.permit('fetch0', self.skill, self.runtime))

    def test_redirect_refused(self):
        reply = SimpleNamespace(returncode=0, stdout=b'\n302')
        with patch('subprocess.run', return_value=reply):
            with self.assertRaisesRegex(IntentError, 'http_status_302'):
                TokenLinkClient('unit-test-key').decide(self.context)

    def test_http_payload_contains_image_but_does_not_log_secret(self):
        body = json.dumps({'choices': [{'finish_reason': 'stop', 'message': {
            'content': json.dumps(response(self.context))}}], 'usage': {'total_tokens': 20}}).encode()
        reply = SimpleNamespace(returncode=0, stdout=body + b'\n200')
        with patch('subprocess.run', return_value=reply) as request:
            decision, metrics = TokenLinkClient('unit-test-key').decide(self.context, b'\xff\xd8unit-fixture')
        self.assertTrue(metrics['image_input_accepted'])
        self.assertNotIn('unit-test-key', json.dumps(metrics))
        self.assertNotIn('unit-test-key', str(request.call_args.args))
        self.assertIn(b'image_url', request.call_args.kwargs['input'])
        self.assertNotIn('--location', request.call_args.args[0])
        self.assertEqual(decision.robot, 'fetch0')

    def test_request_has_hard_deadline(self):
        import subprocess
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired('curl', 50)):
            with self.assertRaisesRegex(IntentError, 'deadline'):
                TokenLinkClient('unit-test-key').decide(self.context)

    def test_authorization_uses_observation_time(self):
        self.coordinator.permit('fetch0', self.skill, self.runtime)
        observed = self.runtime.world.sim_time
        self.runtime.world.sim_time += 100
        self.wait_response()
        self.assertEqual(self.coordinator.accepted[('fetch0', self.skill.key)], observed)
        self.runtime.world.sim_time += 21
        self.assertFalse(self.coordinator.permit('fetch0', self.skill, self.runtime))


if __name__ == '__main__':
    unittest.main()
