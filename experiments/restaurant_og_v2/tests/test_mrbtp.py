"""MRBTP adapter regressions; --outputs audits newly recorded physics evidence."""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
from pathlib import Path
import sys
import unittest

import numpy as np
from py_trees.common import Status

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from planning.mrbtp import RestaurantBackend, RestaurantAction, PROJECT_ROOT, completed
from tasks.restaurant_runner import load_task
from scenes.restaurant_brunch import TASK_IDS

NAMES = {'og_fetch_go2': 'fetch_go2_delivery', 'og_triple_franka': 'triple_franka_relay',
         'og_spot_fetch': 'spot_fetch_return', 'og_fetch_x2': 'fetch_x2_delivery'}


class ModelWorld:
    """Unit-only state fixture, not a simulation or physics success claim."""
    def __init__(self, task):
        self.facts = set(task['initial'])
        self.facts.add('Clear(goal)')
        for robot in task['robots']:
            rid = robot['id']
            if robot['kind'] == 'panda':
                self.facts.add(f'Home({rid})')
            elif robot['kind'] == 'fetch':
                self.facts.add(f'HandEmpty({rid})')
        if task['kind'] == 'go2':
            self.facts.add('Docked(go2,pickup)')
        self.failure_reason = None
        self.jobs = {}
        self.events = []
        self.requests = []
        self.sim_time = 0.

    def observe(self):
        return self.facts.copy()

    def fail(self, reason):
        self.failure_reason = reason

    def request(self, action):
        self.requests.append(action['name'])
        return True


def leaf(env, name, robot):
    action = env.models[name][0]
    cls = type(action['type'], (RestaurantAction,), {})
    node = cls(*name.split('(', 1)[1][:-1].split(','))
    node.bind_agent(next(a for a in env.agents if a.robot_id == robot))
    return node


class AdapterTests(unittest.TestCase):
    def env(self, tid):
        task = load_task(tid)
        return RestaurantBackend(ModelWorld(task), task)

    def test_current_planner_and_all_grounded_models(self):
        for tid in TASK_IDS:
            with self.subTest(task=tid):
                env = self.env(tid)
                planner = env.plan()
                self.assertEqual(Path(inspect.getfile(type(planner))).resolve(),
                                 PROJECT_ROOT / 'core/btp/multi_robot.py')
                self.assertTrue(planner.build_scheduler().run_symbolic(env.state).success)
                self.assertEqual(len(env.agents), len(planner.bt_ls))
                for agent in env.agents:
                    for node in agent.bt.root.iterate():
                        if isinstance(node, RestaurantAction):
                            self.assertEqual(env.models[node.name][0]['robot'], agent.robot_id)

    def test_missing_physical_precondition_never_dispatches(self):
        env = self.env('og_fetch_go2')
        node = leaf(env, 'Load(fetch0,parcel)', 'fetch0')
        self.assertEqual(node.update(), Status.FAILURE)
        self.assertFalse(env.world.requests)
        self.assertFalse(env.milestones)

    def test_cross_robot_control_is_rejected(self):
        env = self.env('og_fetch_go2')
        node = leaf(env, 'NavigateDock(fetch0)', 'fetch1')
        self.assertEqual(node.update(), Status.FAILURE)
        self.assertEqual(env.world.failure_reason, 'Tree tried to control another robot')
        self.assertFalse(env.world.requests)

    def test_running_leaf_keeps_own_permission_without_rechecking_consumed_pre(self):
        env = self.env('og_fetch_go2')
        name = 'Load(fetch0,parcel)'
        env.world.jobs['fetch0'] = {'key': name, 'status': 'running'}
        env.world.facts.clear()
        node = leaf(env, name, 'fetch0')
        self.assertEqual(node.update(), Status.RUNNING)
        self.assertEqual(env.permissions, {'fetch0': name})
        self.assertFalse(env.milestones)

    def test_active_job_loses_tree_permission(self):
        env = self.env('og_fetch_go2')
        env.plan()
        env.world.jobs['fetch0'] = {'key': 'Load(fetch0,parcel)', 'status': 'running'}
        for agent in env.agents:
            agent.bt.tick = lambda: None
        env.world.step = lambda: None
        env.step()
        self.assertEqual(env.world.failure_reason,
                         'Active action no longer requested by its own tree: fetch0')

    def test_success_event_does_not_fabricate_postconditions(self):
        env = self.env('og_fetch_go2')
        env.plan()
        for agent in env.agents:
            agent.bt.tick = lambda: None
        env.world.step = lambda: None
        env.world.events.append({'event': 'success', 'action': 'Load(fetch0,parcel)'})
        env.step()
        self.assertIn('physical postconditions not satisfied', env.world.failure_reason)
        self.assertNotIn(completed(env.models['Load(fetch0,parcel)'][0]), env.milestones)


def audit_outputs(directory):
    directory = Path(directory)
    reports = []
    for tid, name in NAMES.items():
        out = directory / name
        if name == 'fetch_x2_delivery' and not (out / 'result.json').exists():
            out = directory / 'fetch_x2_delivery_retry'
        result = json.loads((out / 'result.json').read_text())
        plan = json.loads((out / 'task_and_actions.json').read_text())
        events = json.loads((out / 'events.json').read_text())
        trace = json.loads((out / 'bt_trace.json').read_text())
        assert result['task'] == tid and result['success'] is True, name
        assert result['failure_reason'] is None and result['goal_stable_seconds'] >= 1., name
        assert set(result['goal']) <= set(result['final']), name
        assert result['planner'] == 'core.btp.MRBTP / MABTP', name
        assert result['task_scripts_called'] is False, name
        assert result['sources_unchanged_during_run'] is True, name
        assert result['runtime_qpos_readonly'] and result['runtime_qvel_readonly'], name
        assert result['metrics']['object_welds'] == 0, name
        assert result['metrics']['forbidden_contacts'] == [], name
        for filename, digest in result['evidence_sha256'].items():
            assert hashlib.sha256((out / filename).read_bytes()).hexdigest() == digest, filename
        models = {model['name']: robot for robot, models in plan['actions'].items() for model in models}
        started = [event for event in events if event['event'] == 'start']
        finished = [event for event in events if event['event'] == 'success']
        assert sorted(e['action'] for e in started) == sorted(e['action'] for e in finished), name
        for event in started:
            assert models[event['action']] == event['robot'], name
        for row in trace:
            for robot, action in row['permissions'].items():
                assert models[action] == robot, name
            for action in row['actions']:
                assert row['permissions'].get(models[action]) == action, name
        with np.load(out / 'trajectory.npz', allow_pickle=False) as trajectory:
            assert len(trajectory['time']) > len(trace), name
            assert np.all(np.diff(trajectory['time']) > 0), name
            for field in ('qpos', 'qvel', 'ctrl'):
                assert np.isfinite(trajectory[field]).all(), (name, field)
            assert abs(trajectory['time'][-1] - result['sim_time']) < 1e-9, name
        reports.append({'name': name, 'task': tid, 'success': True, 'output': str(out),
                        'sim_time': result['sim_time'], 'wall_seconds': result['wall_seconds'],
                        'planning_seconds': plan['planning_seconds'],
                        'bt_ticks': result['bt_ticks'], 'actions_completed': len(finished),
                        'max_concurrent_jobs': result['concurrency']['max_concurrent_jobs'],
                        'goal_stable_seconds': result['goal_stable_seconds']})
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--outputs', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    outcome = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AdapterTests))
    if not outcome.wasSuccessful():
        return 1
    reports = audit_outputs(args.outputs) if args.outputs else []
    summary = {'success': True, 'unit_tests': outcome.testsRun,
               'physics_runs_audited': len(reports), 'scenes': reports,
               'limitations': ['Unit fixtures do not constitute physics evidence.',
                               'Shared observed-state coordination; no distributed communication claim.',
                               'Fixed Franka relay is serial; heterogeneous tasks may run resource-independent jobs concurrently.']}
    if args.report:
        with args.report.open('x', encoding='utf-8') as stream:
            json.dump(summary, stream, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
