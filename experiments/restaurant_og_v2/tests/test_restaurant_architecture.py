"""独立餐厅架构回归：四场景短作业、冻结控制对照和真实长程证据。

python -B tests/test_restaurant_architecture.py --full-run
短跑 100 个作业周期不是完整任务成功；完整验证仅三臂 Panda（上限 100s）。
"""
from __future__ import annotations

import argparse
import ast
from copy import deepcopy
import hashlib
import inspect
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from planning.legacy import load_module
from scenes.base import OUTPUT_ROOT, sha256
from scenes.restaurant_brunch import RestaurantBrunchScene, TASK_IDS
from sim.base_world import ControlWorld
from sim.restaurant_world import RestaurantWorld
from tasks.restaurant_runner import A, load_task, run, scripts, source_hashes

OLD = load_module('concurrent_world.py')
OUTPUT = OUTPUT_ROOT / 'architecture_smoke'
FROZEN_CLOSURE = 'fd41378e88c2a7b5fb5a051f0d5c063dd92dd9b5bc13bcd08e6ab9be44548958'
REPORT = {'mode': 'native_restaurant_architecture', 'scenes': [],
          'max_control_difference': 0., 'short_run_complete_task_success_claimed': False,
          'main_state_guard_calls': 0, 'full_run': None,
          'limitations': ['四场景 100 个 20ms 作业周期只验证架构和短物理执行，不代表四任务全长成功。',
                          'Go2 50 周期仅验证第一步态导航动作的基座运动，不代表送餐完成。',
                          '只读 legacy 建景/初始化仍被场景 provider 使用，不是 legacy 执行代理。']}
FIELDS = ('qpos', 'qvel', 'qacc', 'qacc_warmstart', 'ctrl', 'act', 'act_dot',
          'qfrc_applied', 'xfrc_applied', 'qfrc_bias', 'qfrc_constraint', 'efc_force',
          'mocap_pos', 'mocap_quat', 'eq_active', 'userdata', 'plugin_state',
          'xpos', 'xmat', 'site_xpos', 'site_xmat', 'geom_xpos', 'geom_xmat')


def state_bytes(data):
    return tuple(getattr(data, name).tobytes() for name in FIELDS) + (
        np.float64(data.time).tobytes(), data.contact.geom.tobytes(), data.contact.dist.tobytes())


def frozen_hashes():
    # Only original signed sources are frozen. Newly added robots modules may
    # legitimately evolve; compare them against this test's own before state.
    paths = [p for p in (ROOT / 'baseline').rglob('*')
             if p.is_file() and p.suffix != '.pyc']
    paths += [ROOT / n for n in ('build.py', 'runtime.py', 'concurrent_world.py',
                                'navigation.py', 'og_assets.py', 'scenes/tasks.json')]
    return {str(p.relative_to(ROOT)): sha256(p) for p in sorted(set(paths))}


def legacy_reference(world):
    """测试专用旧计算参考；不调用其构造/step/run，也不驱动物理状态。"""
    ref = object.__new__(OLD.ConcurrentWorld)
    ref.__dict__ = world.__dict__.copy()
    ref.data = mujoco.MjData(world.model)
    mujoco.mj_copyData(ref.data, world.model, world.data)
    for field in ('jobs', 'events', 'resources', 'metrics', 'last_positions', 'snapshots'):
        setattr(ref, field, deepcopy(getattr(world, field)))
    ref.controllers, ref.bases = {}, {}
    terrain = {'ground_z': world.spec.get('ground_z', 0.), 'boxes': [
        dict(x0=o['pos'][0]-o['half'][0], x1=o['pos'][0]+o['half'][0],
             y0=o['pos'][1]-o['half'][1], y1=o['pos'][1]+o['half'][1],
             height=o['pos'][2]+o['half'][2]) for o in world.spec.get('obstacles', [])]}
    for r in world.spec['robots']:
        rid, kind = r['id'], r['kind']; prefix = rid + '_'
        if kind == 'fetch':
            c = OLD.FetchController(world.model, ref.data, prefix)
            ref.bases[rid] = OLD.DiffDriveBase(world.model, ref.data, prefix)
        elif kind == 'panda':
            c = OLD.PandaController(world.model, r)
            c.reset(ref.data)
        elif kind == 'drone':
            c = OLD.DroneController(world.model, ref.data, prefix)
            p = c.base_position(ref.data); p[2] -= .002
            c.command(p, r.get('yaw', 0))
        else:
            c = OLD.LeggedController(world.model, ref.data, prefix, kind, terrain)
        ref.controllers[rid] = c
    ref.cctrl = ref.controllers[ref.carrier] if ref.carrier else None
    return ref


class SameStateOracle:
    def __init__(self, world):
        self.world = world
        self.ref = legacy_reference(world)
        self.substep = 0
        self.maxdiff = 0.
        self.samples = 0
        self.held = {}

    def begin_tick(self):
        w, ref = self.world, self.ref
        mujoco.mj_copyData(ref.data, w.model, w.data)
        ref._read_contacts()
        for job in list(ref.jobs.values()):
            ref.advance_job(job)
        for rid, c in ref.controllers.items():
            if ref.kind[rid] == 'fetch':
                c.update(ref.data, .02)
                ref.bases[rid].update(ref.data, .02)
                self.held[rid] = ref.data.ctrl[w.controllers[rid].owned_indices].copy()
            elif ref.kind[rid] == 'panda':
                job = ref.jobs.get(rid)
                grip = job.get('grip', 255.) if job and job['status'] == 'running' else 255.
                c.update(ref.data, grip, .02)
        self.substep = 0

    def compute(self, real_compute, dt=None):
        w, ref = self.world, self.ref
        mujoco.mj_copyData(ref.data, w.model, w.data)
        for rid, c in ref.controllers.items():
            if ref.kind[rid] == 'fetch':
                ref.data.ctrl[w.controllers[rid].owned_indices] = self.held[rid]
            elif ref.kind[rid] == 'panda':
                c.write_ctrl(ref.data, (self.substep + 1) / 10.)
            else:
                c.update(ref.data, .002)
        before = state_bytes(w.data)
        commands = real_compute(dt)
        assert before == state_bytes(w.data), 'compute_control 修改主物理状态'
        REPORT['main_state_guard_calls'] += 1
        for command in commands:
            diff = float(np.max(np.abs(command.value - ref.data.ctrl[command.index])))
            self.maxdiff = max(self.maxdiff, diff)
            np.testing.assert_allclose(command.value, ref.data.ctrl[command.index], atol=1e-12, rtol=0.)
        self.samples += 1
        self.substep += 1
        return commands


class RestaurantArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen_before = frozen_hashes()
        cls.scenes = {tid: RestaurantBrunchScene(tid).build() for tid in TASK_IDS}

    def test_01_only_native_execution_and_copied_intents(self):
        self.assertIsNot(RestaurantWorld, OLD.ConcurrentWorld)
        self.assertNotIn(OLD.ConcurrentWorld, RestaurantWorld.__mro__)
        self.assertNotIn('mj_step', inspect.getsource(RestaurantWorld.step))
        for tid in TASK_IDS:
            self.assertEqual(scripts(load_task(tid)), load_module('runtime.py').scripts(load_task(tid)))
        with patch.object(OLD.ConcurrentWorld, '__init__', side_effect=AssertionError('旧构造禁止')), \
             patch.object(load_module('runtime.py'), 'run', side_effect=AssertionError('旧运行禁止')):
            world = RestaurantWorld(self.scenes['og_triple_franka'], settle_steps=0)
            world.step()
            self.assertEqual(world.control_world.physics_steps, 10)

    def test_02_scene_initialization_retained(self):
        for tid, scene_spec in self.scenes.items():
            scene = RestaurantBrunchScene(tid)
            expected = scene.initialize(scene_spec)
            world = RestaurantWorld(scene_spec, scene=scene, settle_steps=0)
            np.testing.assert_array_equal(world.data.qpos, expected.qpos)
            np.testing.assert_array_equal(world.data.qvel, expected.qvel)
            self.assertEqual(world.model.nu, len(world.control_world.ownership))
            if 'spot' in world.controllers:
                self.assertFalse(world.controllers['spot'].full_arm)
            for rid in world.bases:
                self.assertIs(world.bases[rid], world.controllers[rid].base_controller)

    def test_03_all_four_short_jobs_same_state_control(self):
        for tid, scene_spec in self.scenes.items():
            with self.subTest(task=tid):
                world = RestaurantWorld(scene_spec, settle_steps=0)
                oracle = SameStateOracle(world)
                compute = world.control_world.compute
                integration = world.control_world.integrate
                action_phase = scripts(load_task(tid))[0]
                with patch.object(world.control_world, 'compute', side_effect=lambda dt=None: oracle.compute(compute, dt)), \
                     patch.object(world.control_world, 'integrate', wraps=integration) as integrate:
                    # 原始初始化后同状态对照稳定 5s，保留腿/Panda 缓存。
                    for _ in range(250):
                        oracle.begin_tick()
                        world.step()
                        self.assertIsNone(world.failure_reason)
                    world.settling = False
                    world.initial = world.observe()
                    self.assertTrue(set(world.spec['initial']) <= world.initial)
                    for action in action_phase:
                        before = state_bytes(world.data)
                        self.assertTrue(world.request(action))
                        self.assertEqual(before, state_bytes(world.data))
                        self.assertTrue(oracle.ref.request(deepcopy(action)))
                    start_steps = world.control_world.physics_steps
                    for _ in range(100):
                        oracle.begin_tick()
                        before = state_bytes(world.data)
                        # 提前检查作业发命令不改主 data，再由 step 正常推进。
                        for job in list(world.jobs.values()):
                            world.advance_job(job)
                        self.assertEqual(before, state_bytes(world.data))
                        world.step()
                        self.assertIsNone(world.failure_reason)
                    self.assertEqual(world.control_world.physics_steps - start_steps, 1000)
                    self.assertEqual(integrate.call_count, 3500)
                self.assertFalse(world.data.qpos.flags.writeable)
                self.assertFalse(world.data.qvel.flags.writeable)
                self.assertTrue(np.isfinite(world.data.qpos).all())
                for c in world.controllers.values():
                    self.assertEqual(c.generation, 3500)
                    self.assertTrue(type(c.impl).__module__.startswith('robots.components.'))
                REPORT['max_control_difference'] = max(REPORT['max_control_difference'], oracle.maxdiff)
                REPORT['scenes'].append({'task': tid, 'status': 'PASS', 'job_ticks': 100,
                    'physics_steps_with_jobs': 1000, 'same_state_control_samples': oracle.samples,
                    'max_control_difference': oracle.maxdiff, 'sim_time': world.sim_time,
                    'full_success': False, 'runtime_qpos_readonly': True,
                    'compute_control_calls': {r: c.generation for r, c in world.controllers.items()},
                    'job_phases': {r: j['phase'] for r, j in world.jobs.items()}})

    def test_04_panda_grip_cache_tracks_job_target(self):
        world = RestaurantWorld(self.scenes['og_triple_franka'])
        action = scripts(load_task('og_triple_franka'))[0][0]
        world.request(action)
        world.step()
        world.jobs['arm0']['grip'] = 0.
        world.jobs['arm0']['phase'] = 'close'
        world.step()
        c = world.controllers['arm0']
        self.assertEqual(c.grip_target, 0.)
        self.assertLess(c.grip_cmd, 255.)
        self.assertEqual(c.impl.grip_cmd, c.grip_cmd)
        world.jobs['arm0']['grip'] = 255.
        world.jobs['arm0']['phase'] = 'open_release'
        world.step()
        self.assertEqual(c.grip_target, 255.)

    def test_05_resource_ownership_and_failure_stop(self):
        world = RestaurantWorld(self.scenes['og_triple_franka'])
        a0 = scripts(load_task('og_triple_franka'))[0][0]
        self.assertTrue(world.request(a0))
        blocked = A('arm1', 'PickPlace', ('handoff0',), object='parcel', src='handoff0', dst='handoff1')
        self.assertFalse(world.request(blocked))
        world.fail('测试主动停止')
        before = state_bytes(world.data)
        with patch.object(world.control_world, 'step', side_effect=AssertionError('失败后不能推进物理')):
            world.step()
        self.assertEqual(before, state_bytes(world.data))
        self.assertEqual(world.jobs['arm0']['status'], 'failure')
        with self.assertRaises(ValueError):
            world.control_world.register(world.controllers['arm0'])

    def test_06_go2_first_navigation_50_ticks_real_base(self):
        world = RestaurantWorld(self.scenes['og_fetch_go2'])
        c = world.controllers['go2']
        self.assertEqual(world.model.jnt_type[c.free], mujoco.mjtJoint.mjJNT_FREE)
        self.assertFalse(any(int(j) == c.free for j in world.model.actuator_trnid[:, 0]))
        before_pos = world.data.xpos[c.base].copy()
        before_qpos = world.data.qpos[c.qa:c.qa+7].copy()
        # 原送餐脚本 Go2 首个动作需先装货；这里单独导航空载，不伪造 On(parcel,go2)。
        action = A('go2', 'WalkEmpty', ('ground_lane',), dock='delivery')
        world.request(action)
        real_compute = world.control_world.compute
        guard_calls = 0

        def guarded_compute(dt=None):
            nonlocal guard_calls
            before = state_bytes(world.data)
            commands = real_compute(dt)
            self.assertEqual(before, state_bytes(world.data))
            guard_calls += 1
            return commands

        with patch.object(world.control_world, 'compute', side_effect=guarded_compute):
            for _ in range(50):
                before = state_bytes(world.data)
                world.advance_job(world.jobs['go2'])
                self.assertEqual(before, state_bytes(world.data))
                world.step()
                self.assertIsNone(world.failure_reason)
        delta = world.data.xpos[c.base] - before_pos
        self.assertGreater(float(np.linalg.norm(delta[:2])), 1e-6)
        self.assertEqual(guard_calls, 500)
        REPORT['go2_navigation'] = {'status': 'PASS', 'job': action, 'job_ticks': 50,
            'physics_steps': 500, 'compute_guard_calls': guard_calls,
            'base_displacement_xyz_m': delta.tolist(),
            'base_displacement_xy_m': float(np.linalg.norm(delta[:2])),
            'free_joint_qpos_delta': (world.data.qpos[c.qa:c.qa+7] - before_qpos).tolist(),
            'runtime_qpos_readonly': not world.data.qpos.flags.writeable,
            'main_state_writes_by_commands_or_compute': 0,
            'root_actuator_count': 0, 'full_navigation_success_claimed': False,
            'navigation_plan': next(e for e in world.events if e['event'] == 'navigation_plan')}

    def test_07_explicit_output_limit_and_honest_timeout(self):
        with self.assertRaises(TypeError):
            run('og_triple_franka')
        with self.assertRaises(ValueError):
            run('og_triple_franka', ROOT / 'outputs/og_triple_franka')
        with self.assertRaises(ValueError):
            run('og_triple_franka', OUTPUT / 'invalid', seconds=float('nan'))
        import tempfile
        out = Path(tempfile.mkdtemp(prefix='limit_probe_', dir=OUTPUT))
        result = run('og_triple_franka', out, seconds=5.04)
        self.assertFalse(result['success'])
        self.assertEqual(result['failure_reason'], 'Task simulation timeout')
        self.assertLessEqual(result['sim_time'], 5.061)
        self.assertEqual(result['backend'], 'native_restaurant_control_world')
        for path, digest in result['evidence_sha256'].items():
            self.assertEqual(sha256(out / path), digest)
        with self.assertRaises(FileExistsError):
            run('og_triple_franka', out, seconds=5.04)

    def test_08_hash_closure_and_frozen_sources(self):
        groups, hashes = source_hashes()
        for name in ('sim/restaurant_world.py', 'tasks/restaurant_runner.py', 'sim/base_world.py',
                     'robots/components/panda.py', 'robots/components/legged.py'):
            self.assertIn(name, hashes)
        self.assertIn('readonly_scene_build_initialization_imports', groups)
        self.assertFalse(any(name.endswith(('.mp4', '.html')) for name in hashes))
        after = frozen_hashes()
        self.assertEqual(after, self.frozen_before)
        closure = hashlib.sha256(json.dumps(after, sort_keys=True).encode()).hexdigest()
        before_closure = hashlib.sha256(json.dumps(self.frozen_before, sort_keys=True).encode()).hexdigest()
        self.assertEqual(closure, before_closure)
        REPORT['frozen_sources'] = {'status': 'PASS', 'count': len(after),
            'before_sha256': before_closure, 'after_sha256': closure, 'unchanged': True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--full-run', action='store_true')
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    outcome = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RestaurantArchitectureTests))
    REPORT['tests_run'] = outcome.testsRun
    REPORT['tests_passed'] = outcome.wasSuccessful()
    if args.full_run and outcome.wasSuccessful():
        import tempfile
        result = run('og_triple_franka', Path(tempfile.mkdtemp(prefix='full_franka_',dir=OUTPUT)), seconds=120.)
        REPORT['full_run'] = {key: result[key] for key in ('task', 'status', 'success', 'sim_time',
                              'goal_stable_seconds', 'failure_reason', 'control_architecture', 'metrics')}
    REPORT['status'] = 'PASS' if outcome.wasSuccessful() and (not args.full_run or REPORT['full_run']['success']) else 'FAIL'
    (OUTPUT / 'restaurant_architecture_report.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2))
    print(json.dumps({'status': REPORT['status'], 'tests_run': REPORT['tests_run'],
                      'max_control_difference': REPORT['max_control_difference'],
                      'report': str(OUTPUT / 'restaurant_architecture_report.json')}, ensure_ascii=False, indent=2))
    raise SystemExit(0 if REPORT['status'] == 'PASS' else 1)


if __name__ == '__main__':
    main()
