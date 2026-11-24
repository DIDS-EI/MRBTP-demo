"""独立架构回归：冻结计算等价、主状态隔离、原子所有权与短物理运行。

运行指定 MuJoCo 环境 python -B tests/test_robot_interface.py；仅写测试 JSON。
200 步验证接口与物理有限性，不代表完整导航、抓持或任务成功。
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import traceback
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "baseline"))
sys.dont_write_bytecode = True

from robots import (ControlCommand, Feedback, FetchController, FrankaController,
                    Go2Controller, Observation, R1ProController, RobotController,
                    RobotTarget, SpotController, X2Controller)
from sim import ControlWorld
from build import initialize, make_spec
from baseline.backends.mujoco_hetero.fetch import FetchController as OldFetch
from baseline.backends.mujoco_hetero.legged import LeggedController as OldLegged
from baseline.backends.mujoco_hetero.drone import DroneController as OldDrone
from baseline.backends.mujoco.controller import PandaController as OldPanda
from home_r1_spot.spot_mobile_controller import SpotMobileController as OldSpot, reset_scene
from home_r1_spot.r1_mobile_controller import R1MobileController as OldR1


METRICS = {"mode": "architecture_short_physics_regression", "mujoco_version": mujoco.__version__,
           "physics_steps_per_scene": 200, "scenes": [], "tests": [],
           "max_control_difference": 0., "main_state_guard_calls": 0,
           "complete_navigation_validated": False, "complete_grasp_validated": False,
           "limitations": ["200 步是短物理接口回归，不是完整导航或抓持成功。",
                           "R1 保留原平面位置伺服；不是轮动力学。",
                           "Spot 餐厅折叠臂与完整臂狗模式分别验证。"]}
GUARD_FIELDS = ("qpos", "qvel", "qacc", "qacc_warmstart", "act", "act_dot", "ctrl",
                "qfrc_applied", "xfrc_applied", "qfrc_bias", "qfrc_passive",
                "qfrc_actuator", "qfrc_constraint", "qfrc_smooth", "qacc_smooth",
                "cfrc_ext", "cfrc_int", "efc_force", "qM", "qLD", "mocap_pos",
                "mocap_quat", "eq_active", "userdata", "plugin_state", "sensordata",
                "xpos", "xmat", "site_xpos", "site_xmat", "geom_xpos", "geom_xmat")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(data):
    result = {name: getattr(data, name).tobytes() for name in GUARD_FIELDS}
    result["time"] = np.float64(data.time).tobytes()
    result["contact"] = data.contact.geom.tobytes() + data.contact.dist.tobytes() + data.contact.frame.tobytes()
    result["ncon"] = data.ncon
    return result


def guarded(data, function, *args, **kwargs):
    before = snapshot(data)
    real_forward = mujoco.mj_forward

    bound_controller = getattr(function, "__self__", None)
    forbidden_shadow = getattr(bound_controller, "shadow", None)

    def no_main_forward(model, target):
        if target is data or target is forbidden_shadow:
            raise AssertionError("控制阶段不能在主 data 或观测 shadow 调用 mj_forward")
        return real_forward(model, target)

    try:
        with patch.object(mujoco, "mj_step", side_effect=AssertionError("机器人不能持有物理钟")), \
             patch.object(mujoco, "mj_forward", side_effect=no_main_forward):
            result = function(*args, **kwargs)
        return result
    finally:
        after = snapshot(data)
        assert before == after, "构造、命令、状态或 compute 修改了主 data 字节"
        METRICS["main_state_guard_calls"] += 1


def copy_data(model, data):
    result = mujoco.MjData(model)
    mujoco.mj_copyData(result, model, data)
    return result


def old_diff_drive():
    # 精确提取冻结类，不导入 concurrent_world 的任务运行依赖。
    text = (ROOT / "concurrent_world.py").read_text()
    node = next(n for n in ast.parse(text).body if isinstance(n, ast.ClassDef) and n.name == "DiffDriveBase")
    namespace = {"math": __import__("math"), "np": np, "mujoco": mujoco}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(ROOT / "concurrent_world.py"), "exec"), namespace)
    return namespace["DiffDriveBase"]


OldBase = old_diff_drive()


class Reference:
    def __init__(self, model, data, robot, terrain=None, full=False):
        self.model, self.data, self.robot = model, data, robot
        self.kind = robot["kind"]
        self.phase = 0.
        self.full = full
        p = robot["id"] + "_"
        self.base = None
        if self.kind == "fetch":
            self.impl = OldFetch(model, data, p)
            self.base = OldBase(model, data, p)
        elif self.kind == "panda":
            self.impl = OldPanda(model, robot)
            self.impl.reset(data)
        elif self.kind in ("go2", "spot"):
            self.impl = OldSpot(model, data) if full else OldLegged(model, data, p, self.kind, terrain)
        elif self.kind == "r1":
            self.impl = OldR1(model, data)
        else:
            self.impl = OldDrone(model, data, p)
        self.grip = 255.

    def command_pair(self, new):
        c, d = self.impl, self.data
        if self.kind in ("fetch", "panda"):
            p = d.site_xpos[c.site].copy() + [0., 0., .005]
            guarded(new.observation.data, new.move, new.observation.data, p, .12)
            c.move(d, p, .12)
            if self.kind == "fetch":
                guarded(new.observation.data, new.set_grip, False)
                c.set_grip(False)
                target = d.xpos[self.base.body, :2].copy() + [.05, 0.]
                guarded(new.observation.data, new.command, target, 0.)
                self.base.command(target, 0.)
            else:
                guarded(new.observation.data, new.set_grip, 0.)
                self.grip = 0.
        elif self.kind == "spot" and self.full:
            guarded(new.observation.data, new.arm_target, c.target_xyz + [0., 0., .003], c.target_rotation)
            c.arm_target(c.target_xyz + [0., 0., .003], c.target_rotation)
            guarded(new.observation.data, new.gripper, -.8)
            c.gripper(-.8)
            guarded(new.observation.data, new.turn_to, c.yaw + .02)
            c.turn_to(c.yaw + .02)
        elif self.kind in ("go2", "spot"):
            p = d.xpos[c.base, :2].copy() + [.05, 0.]
            guarded(new.observation.data, new.command, p, c.yaw)
            c.command(p, c.yaw)
        elif self.kind == "r1":
            guarded(new.observation.data, new.move_forward, .04)
            c.move_forward(.04)
            lo, hi = c.gripper_limits("left")
            guarded(new.observation.data, new.gripper, "left", hi)
            c.gripper("left", hi)
        else:
            p = c.base_position(d) + [0., 0., .03]
            guarded(new.observation.data, new.command, p, c.target_yaw)
            c.command(p, c.target_yaw)

    def update(self, dt):
        c, d = self.impl, self.data
        if self.kind in ("fetch", "panda"):
            if self.phase < 1e-10:
                if self.kind == "fetch":
                    c.update(d, .02)
                    self.base.update(d, .02)
                else:
                    c.update(d, self.grip, .02)
                self.held = d.ctrl.copy()
            if self.kind == "panda":
                c.write_ctrl(d, min(1., (self.phase + dt) / .02))
            else:
                d.ctrl[:] = self.held
            self.phase = (self.phase + dt) % .02
            if .02 - self.phase < 1e-10:
                self.phase = 0.
        elif self.kind == "r1":
            c.update()
        elif self.kind == "spot" and self.full:
            c.update(dt)
        else:
            c.update(d, dt)


def terrain_for(spec):
    return {"ground_z": spec.get("ground_z", 0.), "boxes": [
        dict(x0=o["pos"][0]-o["half"][0], x1=o["pos"][0]+o["half"][0],
             y0=o["pos"][1]-o["half"][1], y1=o["pos"][1]+o["half"][1],
             height=o["pos"][2]+o["half"][2]) for o in spec.get("obstacles", [])]}


def fixtures(name):
    if name == "armed_delivery":
        path = ROOT / "home_r1_spot/armed_delivery/scene.xml"
        model = mujoco.MjModel.from_xml_path(str(path))
        data = mujoco.MjData(model)
        reset_scene(model, data)
        robots = [{"id": "spot", "kind": "spot"}, {"id": "r1", "kind": "r1"}]
        return model, data, robots, None, str(path)
    task = json.loads((ROOT / "outputs" / name / "task.json").read_text())
    spec = make_spec(task)
    path = ROOT / "outputs" / name / "scene.xml"
    model = mujoco.MjModel.from_xml_path(str(path))
    data = initialize(model, spec, task["kind"])
    return model, data, spec["robots"], terrain_for(spec), str(path)


def standalone_franka():
    # 原模型只在内存增加命名空间/TCP；不写 XML，不调用旧建景函数。
    source = ROOT / "baseline/backends/mujoco/scene_builder.py"
    module = importlib.util.spec_from_file_location("_original_franka_builder", source)
    loaded = importlib.util.module_from_spec(module)
    module.loader.exec_module(loaded)
    path = loaded.PANDA_XML
    root = ET.parse(path).getroot()
    compiler = root.find("compiler")
    compiler.set("meshdir", str(path.parent / "assets"))
    for key in list(root.findall("keyframe")):
        root.remove(key)
    refs = {"name", "class", "childclass", "joint", "joint1", "joint2", "body", "body1", "body2",
            "site", "site1", "site2", "tendon", "actuator", "mesh", "material", "texture"}
    for asset in root.findall("asset/*"):
        if asset.get("file") and not asset.get("name"):
            asset.set("name", Path(asset.get("file")).stem)
    for node in root.iter():
        for key in refs.intersection(node.attrib):
            node.set(key, "franka_" + node.get(key))
    hand = root.find(".//body[@name='franka_hand']")
    ET.SubElement(hand, "site", name="franka_tcp", pos="0 0 .103", size=".004")
    for body in root.findall(".//body"):
        body.set("gravcomp", "1")
    model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    robot = {"id": "franka", "kind": "panda", "yaw": 0.}
    data = initialize(model, {"robots": [robot]}, "panda")
    return model, data, [robot], None, str(path)


def make_controller(model, data, robot, terrain, full):
    classes = {"fetch": FetchController, "panda": FrankaController, "go2": Go2Controller,
               "spot": SpotController, "r1": R1ProController, "drone": X2Controller}
    kwargs = {}
    if robot["kind"] in ("go2", "spot"):
        kwargs["terrain"] = terrain
    if robot["kind"] == "panda":
        kwargs["robot"] = robot
    if robot["kind"] == "r1":
        prefix = ""
    else:
        prefix = robot["id"] + "_"
    return guarded(data, classes[robot["kind"]], model, data, prefix, **kwargs)


def run_scene(name, fixture):
    model, data, robots, terrain, source = fixture
    initial = snapshot(data)
    full = name == "armed_delivery"
    controllers = [make_controller(model, data, r, terrain, full) for r in robots]
    assert initial == snapshot(data)
    for c in controllers:
        assert isinstance(c, RobotController)
        assert isinstance(guarded(data, lambda: c.status), Feedback)
        assert not c.status.reached and c.status.state == "idle"
        assert c.impl.data is c.shadow and c.shadow is not data
    references = [Reference(model, copy_data(model, data), r, terrain, full and r["kind"] == "spot") for r in robots]
    for ref, new in zip(references, controllers):
        ref.command_pair(new)
        old = ref.impl
        if ref.kind == "fetch":
            expected_owned = [*old.act, *old.finger_act, *[ref.base.wheels[s]["act"] for s in ("l", "r")]]
            np.testing.assert_array_equal(new.impl.joints, old.joints)
        elif ref.kind == "panda":
            expected_owned = [*old.act, old.gripper]
            np.testing.assert_array_equal(new.impl.joints, old.joints)
        elif ref.kind == "r1":
            expected_owned = old._owned
            joint_pairs = [(new.impl._joint[n], old._joint[n]) for n in old._joint]
            assert all(a == b for a, b in joint_pairs)
        elif ref.kind == "spot" and ref.full:
            expected_owned = [*old.gait.aids, *old.aids, old.gaid]
            np.testing.assert_array_equal(new.impl.joints, old.joints)
            np.testing.assert_array_equal(new.impl.gait.joints, old.gait.joints)
        elif ref.kind in ("go2", "spot"):
            expected_owned = [*old.aids, *old.arm_aids]
            np.testing.assert_array_equal(new.impl.joints, old.joints)
        else:
            expected_owned = old.motor_ids
        np.testing.assert_array_equal(new.owned_indices, expected_owned)
    world = ControlWorld(model, data, controllers)
    owned = sorted(world.ownership)
    expected = list(range(model.nu))
    assert owned == expected, f"机器人 actuator 未完整归属：{set(expected)-set(owned)}"
    contacts = 0
    max_diff = 0.
    max_state_diff = 0.
    old_step = mujoco.mj_step
    step_calls = []

    def owned_step(m, d):
        assert any(frame.name == "integrate" and frame.filename.endswith("sim/base_world.py")
                   for frame in traceback.extract_stack()), "只有 ControlWorld.integrate 可调用 mj_step"
        step_calls.append(float(d.time))
        return old_step(m, d)

    with patch.object(mujoco, "mj_step", side_effect=owned_step):
        for i in range(200):
            # 参考实现与新接口读取同一份完整 dynamics/contact；各自持有控制缓存。
            for ref in references:
                mujoco.mj_copyData(ref.data, model, data)
                ref.update(model.opt.timestep)
            original_methods = [c.compute_control for c in controllers]
            for c, original_compute in zip(controllers, original_methods):
                def safe_compute(obs, dt, fn=original_compute):
                    return guarded(data, fn, obs, dt)
                c.compute_control = safe_compute
            try:
                # guard 内临时禁用 mj_step；只有 compute 返回后由 world 真正步进。
                commands = world.step()
            finally:
                for c, fn in zip(controllers, original_methods):
                    c.compute_control = fn
            for command, ref, c in zip(commands, references, controllers):
                difference = float(np.max(np.abs(command.value - ref.data.ctrl[command.index])))
                max_diff = max(max_diff, difference)
                assert difference <= 1e-12, f"{name}/{c.robot_id} 控制差异 {difference}"
                assert c.generation == i + 1
                assert c.shadow.time == data.time
                assert c.shadow.qpos.tobytes() == data.qpos.tobytes()
                assert c.shadow.qvel.tobytes() == data.qvel.tobytes()
                assert c.shadow.efc_force.tobytes() == data.efc_force.tobytes()
                state_diff = float(np.max(np.abs(c.shadow.qfrc_bias - data.qfrc_bias)))
                max_state_diff = max(max_state_diff, state_diff)
            assert np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all() and np.isfinite(data.ctrl).all()
            assert not np.any(data.warning.number), f"{name} 求解器警告 {data.warning.number}"
            contacts = max(contacts, int(data.ncon))
    assert len(step_calls) == world.physics_steps == 200
    assert abs(data.time - 200 * model.opt.timestep) < 1e-12
    for c in controllers:
        guarded(data, lambda: c.status)
    item = dict(scene=name, source=source, robots=[dict(id=c.robot_id, owned=c.owned_indices.tolist(),
                compute_generation=c.generation, target_generation=c.target_generation,
                feedback=c.status.as_dict()) for c in controllers], physics_steps=world.physics_steps,
                sim_time=float(data.time), max_contacts=contacts, max_control_difference=max_diff,
                max_shadow_bias_difference=max_state_diff, finite_state=True, solver_warnings=0,
                full_navigation_success_claimed=False)
    METRICS["scenes"].append(item)
    METRICS["max_control_difference"] = max(METRICS["max_control_difference"], max_diff)


class RobotInterfaceTests(unittest.TestCase):
    def test_01_contract_and_invalid_commands(self):
        for index, value in [([[0]], [1]), ([0.1], [1]), ([0, 0], [1, 2]), ([-1], [1]),
                             ([0], [np.nan]), ([0], [np.inf]), ([0, 1], [1]), ([], [])]:
            with self.assertRaises(ValueError):
                ControlCommand(index, value, "robot")
        with self.assertRaises(ValueError):
            RobotTarget("", {})
        model, data, robots, terrain, _ = fixtures("og_fetch_go2")
        c = make_controller(model, data, robots[0], terrain, False)
        for dt in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                guarded(data, c.compute_control, Observation(model, data), dt)
        for bad in ([0, np.nan], [0, 1, 2], [np.inf, 0]):
            with self.assertRaises(ValueError):
                guarded(data, c.command, bad)
        with self.assertRaises(ValueError):
            guarded(data, c.set_target, RobotTarget("unsupported", {}))
        other = mujoco.MjModel.from_xml_string('<mujoco><worldbody/></mujoco>')
        with self.assertRaises(ValueError):
            guarded(data, c.compute_control, Observation(other, mujoco.MjData(other)))
        guarded(data, c.set_target, RobotTarget("move", {"target_xyz": data.site_xpos[c.site].copy()}))
        self.assertEqual(c.target_generation, 1)

    def test_02_atomic_batch_ownership_and_legacy(self):
        m, d, robots, terrain, _ = fixtures("og_dual_franka")
        controllers = [make_controller(m, d, r, terrain, False) for r in robots]
        world = ControlWorld(m, d, controllers)
        with self.assertRaises(ValueError):
            world.register(controllers[0])
        second = FrankaController(m, d, robot=robots[0], robot_id="duplicate_actuators")
        with self.assertRaises(ValueError):
            world.register(second)
        class BadOwnership:
            robot_id = "bad"
            model = m
        bad = BadOwnership()
        for indices in ([m.nu], [0, 0], [-1], [[0]], [0.5]):
            bad.owned_indices = np.array(indices)
            with self.assertRaises(ValueError):
                world.register(bad)
        before = d.ctrl.tobytes()
        batch = guarded(d, world.compute)
        cases = [batch[:1], [batch[0], batch[0]],
                 [batch[0], ControlCommand(batch[1].index[:-1], batch[1].value[:-1], batch[1].robot_id)],
                 [batch[0], ControlCommand([m.nu], [1.], batch[1].robot_id)],
                 [batch[0], ControlCommand(batch[1].index, batch[1].value, "foreign")]]
        for commands in cases:
            with self.assertRaises(ValueError):
                world.apply(commands)
            self.assertEqual(before, d.ctrl.tobytes())
        mutated = ControlCommand(batch[1].index, batch[1].value, batch[1].robot_id)
        mutated.value.flags.writeable = True
        mutated.value[0] = np.nan
        with self.assertRaises(ValueError):
            world.apply([batch[0], mutated])
        self.assertEqual(before, d.ctrl.tobytes())
        last = controllers[-1].compute_control
        controllers[-1].compute_control = lambda obs, dt: ControlCommand([m.nu], [1.], controllers[-1].robot_id)
        try:
            with self.assertRaises(ValueError):
                guarded(d, world.compute)
            self.assertEqual(before, d.ctrl.tobytes())
        finally:
            controllers[-1].compute_control = last
        with self.assertRaises(ValueError):
            world.step(.02)
        self.assertEqual(world.physics_steps, 0)
        world.apply(batch)
        before_q = d.qpos.copy()
        world.integrate()
        self.assertEqual(world.physics_steps, 1)
        self.assertAlmostEqual(d.time, m.opt.timestep)
        self.assertTrue(all(c.shadow.qpos.tobytes() == d.qpos.tobytes() for c in controllers))
        # 单机器人 world 必须保留所有未归属控制值。
        isolated = ControlWorld(m, d, [controllers[0]])
        missing = np.setdiff1d(np.arange(m.nu), controllers[0].owned)
        keep = d.ctrl[missing].copy()
        isolated.apply(isolated.compute())
        np.testing.assert_array_equal(d.ctrl[missing], keep)

    def test_03_restaurant_four_scenes(self):
        for name in ("og_dual_franka", "og_fetch_go2", "og_spot_fetch", "og_fetch_x2"):
            with self.subTest(scene=name):
                run_scene(name, fixtures(name))

    def test_04_full_spot_r1_same_world(self):
        run_scene("armed_delivery", fixtures("armed_delivery"))

    def test_05_standalone_original_franka(self):
        run_scene("standalone_original_franka", standalone_franka())

    def test_06_prefix_commands_and_fresh_shadow(self):
        m, d, robots, _, _ = fixtures("armed_delivery")
        with self.assertRaises(ValueError):
            SpotController(m, d, "other_")
        with self.assertRaises(ValueError):
            R1ProController(m, d, "r1_")
        spot = SpotController(m, d)
        r1 = R1ProController(m, d)
        self.assertTrue(spot.full_arm)
        # fixture 显式修改物理状态，再 forward；命令必须在新实际朝向/位置上建立目标。
        q = m.jnt_qposadr[m.joint("base_x").id]
        d.qpos[q] += .01
        d.time = .1
        mujoco.mj_forward(m, d)
        guarded(d, r1.move_forward, .02)
        np.testing.assert_array_equal(r1.impl.data.qpos, d.qpos)
        self.assertAlmostEqual(r1.impl._deadline, d.time + 30.)
        guarded(d, r1.stop)
        for side in ("left", "right"):
            xyz = d.site(side + "_gripper_tcp").xpos.copy()
            rot = d.site(side + "_gripper_tcp").xmat.reshape(3, 3).copy()
            info = guarded(d, r1.arm_target, side, xyz, rot)
            self.assertTrue(info["success"])
        guarded(d, spot.gait.command, d.xpos[spot.base, :2], spot.yaw)
        np.testing.assert_array_equal(spot.shadow.qpos, d.qpos)
        guarded(d, spot.hold_arm)
        np.testing.assert_array_equal(spot.impl.qgoal, d.qpos[spot.qids])
        # status 不可沿用缓存的成功状态；fixture 将实际姿态移出容差。
        r1.impl._base_state = "at_target"
        r1._requested = {"base"}
        r1.impl._goal_xy = r1.world_xy.copy()
        r1.impl._goal_yaw = r1.yaw
        d.qpos[q] += .03
        mujoco.mj_forward(m, d)
        feedback = guarded(d, lambda: r1.status)
        self.assertFalse(feedback.reached)
        guarded(d, spot.compute_control, Observation(m, d))
        guarded(d, r1.compute_control, Observation(m, d))
        for fn, args in [(spot.arm_target, ([np.nan, 0, 0], np.eye(3))),
                         (spot.gripper, (1,)), (spot.navigate, ([],)),
                         (r1.gripper, ("left", float("inf"))),
                         (r1.arm_target, ("left", [0, 0, 0], np.ones((3, 3)))),
                         (r1.turn_to, (float("nan"),))]:
            with self.assertRaises(ValueError):
                guarded(d, fn, *args)
        m, d, robots, terrain, _ = fixtures("og_dual_franka")
        franka = make_controller(m, d, robots[0], terrain, False)
        for value in (True, 1, -1, np.nan, 256):
            with self.assertRaises(ValueError):
                guarded(d, franka.set_grip, value)
        with self.assertRaises(ValueError):
            guarded(d, franka.move, [np.inf, 0, 0])

    def test_07_frozen_calculation_provenance(self):
        records = json.loads((ROOT / "robots/components/copied_sources.json").read_text())
        verified = 0
        for record in records:
            path = Path(record["source"])
            self.assertEqual(digest(path), record["source_sha256"])
            old = ast.parse(path.read_text())
            new = ast.parse((ROOT / "robots/components" / record["destination"]).read_text())
            old_defs = {n.name: ast.dump(n, include_attributes=False) for n in old.body
                        if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
            for node in new.body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    self.assertEqual(ast.dump(node, include_attributes=False), old_defs[node.name])
                    verified += 1
            for node in ast.walk(new):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    self.assertNotEqual(node.func.attr, "mj_step")
        component = ast.parse((ROOT / "robots/components/spot_mobile_controller.py").read_text())
        self.assertFalse(any(isinstance(n, ast.FunctionDef) and n.name in ("build_scene", "reset_scene") for n in component.body))
        for path in (ROOT / "robots").rglob("*.py"):
            text = path.read_text()
            self.assertNotIn("from baseline", text)
            self.assertNotIn("from backends", text)
        METRICS["canonical_definitions_ast_exact"] = verified
        METRICS["frozen_sources_verified"] = len(records)


class JsonResult(unittest.TextTestResult):
    def addSuccess(self, test):
        super().addSuccess(test)
        METRICS["tests"].append({"name": test.id(), "passed": True})

    def addFailure(self, test, err):
        super().addFailure(test, err)
        METRICS["tests"].append({"name": test.id(), "passed": False, "error": self._exc_info_to_string(err, test)})

    def addError(self, test, err):
        super().addError(test, err)
        METRICS["tests"].append({"name": test.id(), "passed": False, "error": self._exc_info_to_string(err, test)})

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            METRICS["tests"].append({"name": str(subtest), "passed": False, "error": self._exc_info_to_string(err, test)})


if __name__ == "__main__":
    preserved = [p for p in ROOT.rglob("*.mp4")]
    before = {str(p): digest(p) for p in preserved}
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RobotInterfaceTests)
    result = unittest.TextTestRunner(verbosity=2, resultclass=JsonResult).run(suite)
    METRICS["success"] = result.wasSuccessful()
    METRICS["test_count"] = result.testsRun
    METRICS["failure_count"] = len(result.failures) + len(result.errors)
    METRICS["unchanged_video_count"] = sum(digest(Path(p)) == sha for p, sha in before.items())
    METRICS["all_videos_unchanged"] = all(digest(Path(p)) == sha for p, sha in before.items())
    METRICS["total_physics_steps"] = sum(s["physics_steps"] for s in METRICS["scenes"])
    METRICS["tested_robot_instances"] = sum(len(s["robots"]) for s in METRICS["scenes"])
    out = ROOT / "outputs/architecture_robot_tests.json"
    out.write_text(json.dumps(METRICS, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(f"测试结果：{out}")
    raise SystemExit(0 if result.wasSuccessful() else 1)
