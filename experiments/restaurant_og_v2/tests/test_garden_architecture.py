"""原生花园短回归；历史模块仅在此隔离对照中按 AST 加载，不调用旧 builder。

python -B tests/test_garden_architecture.py；产物落在 outputs/reorganized 新目录。
录制帧不含控制缓存，因此比较同帧重建控制器，不声称复现完整历史轨迹。
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import traceback
import types
import unittest
from unittest.mock import patch

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from tasks.garden_delivery import runner
from robots.types import Observation
from scenes.base import SceneSpec, OUTPUT_ROOT

OLD = ROOT / 'home_r1_spot'
TRAJECTORY = OLD / 'armed_delivery/trajectory.npz'
REPORT = dict(success=False, new_native_fullrun_validated=False, old_fullpass_used_as_new_success=False,
              physics_period=.002, legacy_observation_period=.05, new_observation_period=.002,
              trajectory_record_period=.05, comparison_steps=300, tests=[],
              limitations=['历史0.05秒录制帧无控制器缓存；对照从同帧重新初始化两侧控制器。',
                           'paired-state 对照验证控制计算；自由运行差异单列，不冒充逐步旧轨迹复现。',
                           '2秒原生限时未完成必须保存 success=false；历史全程 PASS 单独保留。'])


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def extract_class(path, name, namespace):
    tree = ast.parse(path.read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace[name]


def legacy_types():
    # 只执行已读源码的计算定义；过滤全部 import/build/__main__，不进入旧运行路径。
    common = dict(mujoco=mujoco, np=np, math=__import__('math'), Rotation=Rotation,
                  deque=__import__('collections').deque)
    leg = dict(common)
    tree = ast.parse((OLD.parent/'baseline/backends/mujoco_hetero/legged.py').read_text())
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))
             and getattr(n, 'name', '') not in ('append_legged', '_section')]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'legacy_legged_calculation', 'exec'), leg)
    from robots.components.legged import HOME_LEGS, ARM_HOME
    leg.update(HOME_LEGS=HOME_LEGS, ARM_HOME=ARM_HOME)
    spot = dict(common, LeggedController=leg['LeggedController'], ARM_NAMES=['sh0','sh1','el0','el1','wr0','wr1'])
    wrap = next(n for n in ast.parse((OLD/'spot_mobile_controller.py').read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == 'wrap')
    exec(compile(ast.Module(body=[wrap], type_ignores=[]), 'legacy_spot_wrap', 'exec'), spot)
    spot_cls = extract_class(OLD/'spot_mobile_controller.py', 'SpotMobileController', spot)
    r1 = dict(common)
    funcs = [n for n in ast.parse((OLD/'r1_mobile_controller.py').read_text()).body if isinstance(n, ast.FunctionDef)]
    exec(compile(ast.Module(body=funcs, type_ignores=[]), 'legacy_r1_helpers', 'exec'), r1)
    r1_cls = extract_class(OLD/'r1_mobile_controller.py', 'R1MobileController', r1)
    relay = dict(common)
    cls = extract_class(OLD/'armed_delivery.py', 'Relay', relay)
    return cls, spot_cls, r1_cls


LegacyRelay, LegacySpot, LegacyR1 = legacy_types()


def cloned(model, data):
    d = mujoco.MjData(model)
    mujoco.mj_copyData(d, model, data)
    return d


def historical_frame():
    model = mujoco.MjModel.from_xml_path(str(runner.SNAPSHOT))
    d = mujoco.MjData(model)
    with np.load(TRAJECTORY, allow_pickle=False) as rows:
        index = int(np.argmin(np.abs(rows['time']-.05)))
        d.qpos[:] = rows['qpos'][index]
        d.qvel[:] = rows['qvel'][index]
        d.ctrl[:] = rows['ctrl'][index]
        d.time = float(rows['time'][index])
    mujoco.mj_forward(model, d)
    spec = SceneSpec(runner.SNAPSHOT.read_text(), {}, {'runner_scene_provider': 'isolated_recorded_snapshot'}, model=model)
    return spec, d, index


def legacy_relay(model, data):
    relay = LegacyRelay.__new__(LegacyRelay)
    relay.model, relay.data = model, data
    relay.spot = LegacySpot(model, data)
    relay.r1 = LegacyR1(model, data)
    relay.r1.gripper('left', .060, timeout=3600)
    relay.dt = float(model.opt.timestep)
    relay.limit = 10000.
    relay.indices = {'spot': 0, 'r1': 0}
    relay.phases = {'spot': 'settle', 'r1': 'wait'}
    relay.trees = {'spot': runner.SPOT_NODES, 'r1': runner.R1_NODES}
    relay.events, relay.bt, relay.paths = [], [], {}
    relay.states = {k: [] for k in ('time','qpos','qvel','ctrl','spot','r1','box')}
    relay.stats = {k: 0 for k in ('spot_hold_samples','r1_hold_samples','door_supported_samples',
                                 'living_supported_samples','state_guard_steps')}
    relay.stats['max_static_penetration_m'] = 0.
    relay.force = np.zeros(6)
    relay.step, relay.last_print = 0, float(data.time)
    relay.cargo = model.body('parcel').id
    relay.bar = model.geom('parcel_bar').id
    relay.fixed = model.body('spot_arm_link_wr1').id
    relay.moving = model.body('spot_arm_link_fngr').id
    relay.pads = [model.geom('left_gripper_finger_link'+str(i)+'_pad').id for i in (1, 2)]
    relay.tables = {name: model.geom(name+'_table').id for name in ('source','door','living')}
    relay.spot_root = model.body('spot_body').id
    relay.r1_root = model.body('base_link').id
    return relay


def probe_commands(new, old):
    # 短段覆盖 native adapter 的臂、单铰链夹爪、腿步态与双臂/物理开口。
    xyz = new.spot.shadow.site_xpos[new.spot.site].copy() + [0., 0., .003]
    rotation = new.spot.shadow.site_xmat[new.spot.site].reshape(3,3).copy()
    runner.guarded_command(new.data, lambda: new.spot.arm_target(xyz, rotation))
    old.spot.arm_target(xyz, rotation)
    runner.guarded_command(new.data, lambda: new.spot.gripper(-.8))
    old.spot.gripper(-.8)
    point = new.spot.shadow.xpos[new.spot.base,:2].copy() + [.015,0.]
    runner.guarded_command(new.data, lambda: new.spot.gait.command(point, new.spot.yaw))
    old.spot.gait.command(point, old.spot.yaw)
    runner.guarded_command(new.data, lambda: new.r1.gripper('right', .060))
    old.r1.gripper('right', .060)
    for side in ('left','right'):
        xyz = new.r1.shadow.site(side+'_gripper_tcp').xpos.copy()
        rotation = new.r1.shadow.site(side+'_gripper_tcp').xmat.reshape(3,3).copy()
        info = runner.guarded_command(new.data, lambda: new.r1.arm_target(side, xyz, rotation))
        reference = old.r1.arm_target(side, xyz, rotation)
        assert info == reference


class GardenArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        cls.output = Path(tempfile.mkdtemp(prefix='garden_architecture_', dir=OUTPUT_ROOT))
        cls.frozen = list((ROOT/'robots').rglob('*.py')) + list((ROOT/'sim').rglob('*.py'))
        cls.frozen += list(OLD.rglob('*.py')) + list(OLD.rglob('*.mp4'))
        cls.frozen += [runner.SNAPSHOT, TRAJECTORY, OLD/'armed_delivery/result.json']
        cls.before = {str(p): sha(p) for p in cls.frozen}
        REPORT['output'] = str(cls.output)

    @classmethod
    def tearDownClass(cls):
        REPORT['frozen_files_checked'] = len(cls.before)
        REPORT['frozen_files_unchanged'] = all(sha(p) == value for p, value in cls.before.items())
        REPORT['active_runner_sha256'] = sha(Path(runner.__file__))
        if not REPORT['frozen_files_unchanged']:
            raise AssertionError('回归修改了冻结 robots/sim/old 文件')

    def test_01_native_two_seconds_is_incomplete(self):
        out = self.output/'native_2s'
        result = runner.run(output=out, seconds=2.)
        self.assertFalse(result['success'])
        self.assertEqual(result['label'], 'NATIVE INCOMPLETE')
        self.assertEqual(result['error_type'], 'TimeoutError')
        self.assertEqual(result['physics_steps'], 1000)
        self.assertAlmostEqual(result['elapsed_simulation_seconds'], 2.)
        self.assertEqual(result['stats']['state_guard_steps'], 1000)
        self.assertEqual(result['stats']['execution_state_write_count'], 0)
        self.assertEqual(result['stats']['solver_warnings'], 0)
        self.assertEqual(result['sample_period'], .05)
        self.assertFalse(result['task_nodes_complete'])
        self.assertTrue((out/'result.json').exists())
        self.assertTrue((out/'trajectory.npz').exists())
        for path, signature in result['source_sha256'].items():
            self.assertEqual(sha(ROOT/path), signature)
            self.assertFalse(path.startswith('home_r1_spot/'))
            self.assertNotIn('test_', path)
        self.assertIn('tasks/garden_delivery/runner.py', result['source_sha256'])
        self.assertEqual(result['continuation_config']['seconds'], 4000.)
        REPORT['native_short_run'] = {k: result[k] for k in ('success','label','physics_steps','simulated_seconds',
            'stats','scene_provider','initializer_source','calibration_source')}
        with self.assertRaises(FileExistsError):
            runner.run(output=out, seconds=2.)

    def test_02_recorded_frame_paired_controls_exact_300(self):
        spec, d, index = historical_frame()
        new = runner.Relay(self.output/'paired_300', seconds=2., scene_spec=spec, initial_data=d)
        old = legacy_relay(new.model, cloned(new.model, d))
        probe_commands(new, old)
        maxima = {'spot': 0., 'r1': 0.}
        main_guard_steps = 0
        for _ in range(300):
            mujoco.mj_copyData(old.data, new.model, d)
            before = runner.state_bytes(d)
            # 真实 legacy Relay.tick 计算，仅把其物理步隔离掉；不调用旧 init/build/save。
            with patch.object(mujoco, 'mj_step', return_value=None):
                old.tick()
                commands = new.world.compute()
            self.assertEqual(before, runner.state_bytes(d))
            main_guard_steps += 1
            for command in commands:
                difference = float(np.max(np.abs(command.value-old.data.ctrl[command.index])))
                maxima[command.robot_id] = max(maxima[command.robot_id], difference)
                np.testing.assert_array_equal(command.value, old.data.ctrl[command.index])
            new.world.apply(commands)
            new.world.integrate()
            self.assertTrue(np.isfinite(d.qpos).all())
        self.assertEqual(new.world.physics_steps, 300)
        REPORT['paired_controls'] = dict(frame_index=index, recorded_time=.05, steps=300,
            control_max_abs_difference=maxima, exact=True, main_guard_steps=main_guard_steps,
            full_dynamics_contact_copy=True, cache_reinitialized_from_recorded_frame=True,
            compared_callable='legacy Relay.tick: Spot.update(dt)+R1.update()',
            new_callable='ControlWorld.compute: SpotController+R1ProController')

    def test_03_free_rollout_300_observation_period_difference(self):
        spec, d, _ = historical_frame()
        new = runner.Relay(self.output/'rollout_300', seconds=2., scene_spec=spec, initial_data=d)
        old = legacy_relay(new.model, cloned(new.model, d))
        probe_commands(new, old)
        delta_q, delta_ctrl = [], []
        for _ in range(300):
            old.tick()
            new.tick()
            delta_q.append(new.data.qpos-old.data.qpos)
            delta_ctrl.append(new.data.ctrl-old.data.ctrl)
            self.assertTrue(np.isfinite(old.data.qpos).all())
            self.assertTrue(np.isfinite(new.data.qpos).all())
            self.assertEqual(new.spot.shadow.qpos.tobytes(), new.data.qpos.tobytes())
            self.assertEqual(new.r1.shadow.efc_force.tobytes(), new.data.efc_force.tobytes())
        q = np.asarray(delta_q)
        ctrl = np.asarray(delta_ctrl)
        rms = float(np.sqrt(np.mean(q*q)))
        self.assertLess(rms, .005, '短回归状态差异超过已限定的5mm/5mrad全坐标RMS诊断门槛')
        self.assertEqual(new.world.physics_steps, 300)
        self.assertFalse(new.result['success'])
        REPORT['free_rollout'] = dict(steps=300, duration=.6, start_time=.05, end_time=float(new.data.time),
            qpos_rms_all_coordinates=rms, qpos_max_abs=float(np.max(np.abs(q))),
            control_rms=float(np.sqrt(np.mean(ctrl*ctrl))), control_max_abs=float(np.max(np.abs(ctrl))),
            legacy_forward_period=.05, new_forward_period=.002,
            explanation='计算实现相同；旧tick每25步forward，新world每步forward改变下一步观测时刻。')

    def test_04_command_shadow_and_tick_clock_owner(self):
        spec, d, _ = historical_frame()
        relay = runner.Relay(self.output/'clock_guard', seconds=1., scene_spec=spec, initial_data=d)
        before = runner.state_bytes(d)
        with patch.object(mujoco, 'mj_step', side_effect=AssertionError('命令不能步进')):
            relay.spot.hold_arm()
            relay.r1.stop()
            relay.r1.turn_to(relay.r1.yaw+.01)
            relay.spot.gait.command(relay.spot.shadow.xpos[relay.spot.base,:2], relay.spot.yaw)
        self.assertEqual(before, runner.state_bytes(d))
        relay.r1.impl.TURN_POSITION_TOL = .015
        self.assertEqual(relay.r1.impl.TURN_POSITION_TOL, .015)
        self.assertNotIn('TURN_POSITION_TOL', relay.r1.__dict__)
        real_step = mujoco.mj_step
        calls = []
        def only_world(model, data):
            stack = traceback.extract_stack()
            self.assertTrue(any(f.name == 'integrate' and f.filename.endswith('sim/base_world.py') for f in stack))
            calls.append(float(data.time))
            return real_step(model, data)
        with patch.object(mujoco, 'mj_step', side_effect=only_world):
            relay.tick()
        self.assertEqual(len(calls), 1)
        self.assertEqual(relay.spot.generation, 1)
        self.assertEqual(relay.r1.generation, 1)
        self.assertEqual(relay.spot.shadow.time, relay.data.time)
        tree = ast.parse(Path(runner.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module = node.module if isinstance(node, ast.ImportFrom) else ','.join(n.name for n in node.names)
                self.assertNotIn('home_r1_spot', module)
                self.assertNotIn('test_', module)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                self.assertNotEqual(node.func.attr, 'mj_step')
        self.assertNotIn('sys.path', Path(runner.__file__).read_text())

    def test_05_calibration_and_copied_behavior(self):
        model = mujoco.MjModel.from_xml_path(str(runner.SNAPSHOT))
        namespace = dict(np=np, mujoco=mujoco)
        old_tree = ast.parse((OLD/'test_r1_handle.py').read_text())
        funcs = [n for n in old_tree.body if isinstance(n, ast.FunctionDef)
                 and n.name in ('calibrate_gripper','handle_tcp_target')]
        exec(compile(ast.Module(body=funcs, type_ignores=[]), 'legacy_mechanical_reference', 'exec'), namespace)
        old = namespace['calibrate_gripper'](model)
        new = runner._calibrate_gripper(model)
        self.assertEqual(old, new)
        calibration, target, source = runner.mechanical_tools()
        np.testing.assert_array_equal(target([1.,2.,3.], np.eye(3), calibration(model)),
            namespace['handle_tcp_target']([1.,2.,3.], np.eye(3), old))
        def comparable(node):
            # 仅忽略已明确迁移的 self.data→shadow、工具绑定与容差代理路径。
            class Normalize(ast.NodeTransformer):
                def visit_Constant(self, n):
                    if n.value == 'NATIVE PHYSICS PASS':
                        return ast.Constant(value='PHYSICS PASS')
                    return n
                def visit_Attribute(self, n):
                    n = self.generic_visit(n)
                    if n.attr == 'shadow' and isinstance(n.value, ast.Attribute) and n.value.attr in ('spot','r1'):
                        return ast.Attribute(value=ast.Name(id='self', ctx=ast.Load()), attr='data', ctx=n.ctx)
                    if n.attr == 'impl' and isinstance(n.value, ast.Attribute) and n.value.attr == 'r1':
                        return n.value
                    if n.attr == 'handle_tcp_target' and isinstance(n.value, ast.Name) and n.value.id == 'self':
                        return ast.Name(id='handle_tcp_target', ctx=n.ctx)
                    return n
            node = Normalize().visit(node)
            return ast.dump(node, include_attributes=False)
        old_cls = next(n for n in ast.parse((OLD/'armed_delivery.py').read_text()).body if isinstance(n, ast.ClassDef))
        new_cls = next(n for n in ast.parse(Path(runner.__file__).read_text()).body if isinstance(n, ast.ClassDef) and n.name=='Relay')
        old_defs = {n.name: n for n in old_cls.body if isinstance(n, ast.FunctionDef)}
        new_defs = {n.name: n for n in new_cls.body if isinstance(n, ast.FunctionDef)}
        names = ['contacts','record','finish','spot_arm','spot_nav','r1_arm','r1_cartesian','plan','r1_compact_arm',
                 'execute','execute_r1']
        for name in names:
            self.assertEqual(comparable(old_defs[name]), comparable(new_defs[name]), name)
        REPORT['copied_behavior_definitions_ast_equivalent'] = len(names)
        REPORT['mechanical_offset_exact'] = True
        REPORT['calibration_provider'] = str(source)

    def test_06_scene_api_when_available(self):
        scene = runner.scene
        if not hasattr(scene, 'ArmedGardenScene'):
            REPORT['scene_api'] = dict(provider='compiled_snapshot_fallback',
                pending='ArmedGardenScene；目前已存在 GardenScene，runner 不调用旧 builder')
        else:
            spec = runner.build_scene(self.output/'new_scene_api')
            self.assertIsInstance(spec, SceneSpec)
            data, source = runner.initialize_scene(spec)
            self.assertEqual(data.qpos.shape, (spec.compile().nq,))
            REPORT['scene_api'] = dict(provider='scenes.garden.ArmedGardenScene', initializer=source,
                                      dimensions=spec.dimensions)
        # 契约夹具覆盖两种约定：ArmedGardenScene(output).build() 与 build(output)。
        class OutputConstructor:
            def __init__(self, output):
                self.output = output
            def build(self):
                return SceneSpec(runner.SNAPSHOT.read_text(), {}, {})
        class OutputBuild:
            def build(self, output):
                return SceneSpec(runner.SNAPSHOT.read_text(), {}, {})
        for i, cls in enumerate((OutputConstructor, OutputBuild)):
            with patch.object(scene, 'ArmedGardenScene', cls, create=True):
                spec = runner.build_scene(self.output/f'scene_contract_{i}')
                self.assertTrue(spec.xml_path.is_file())
                self.assertEqual(spec.manifest['runner_scene_provider'], 'scenes.garden.ArmedGardenScene')
        REPORT['scene_contract_variants_tested'] = 2


class JsonResult(unittest.TextTestResult):
    def addSuccess(self, test):
        super().addSuccess(test)
        REPORT['tests'].append(dict(name=test.id(), passed=True))
    def addFailure(self, test, err):
        super().addFailure(test, err)
        REPORT['tests'].append(dict(name=test.id(), passed=False, error=self._exc_info_to_string(err,test)))
    def addError(self, test, err):
        super().addError(test, err)
        REPORT['tests'].append(dict(name=test.id(), passed=False, error=self._exc_info_to_string(err,test)))


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GardenArchitectureTests)
    result = unittest.TextTestRunner(verbosity=2, resultclass=JsonResult).run(suite)
    REPORT.update(success=result.wasSuccessful(), test_count=result.testsRun,
                  failure_count=len(result.failures)+len(result.errors))
    out = GardenArchitectureTests.output/'architecture_garden_tests.json'
    out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    print(f'花园架构测试报告：{out}')
    raise SystemExit(0 if result.wasSuccessful() else 1)
