"""独立无焊接载货飞行测试；只在场景初始化时放置货箱，不模拟 Fetch 装卸。"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

from drone import (DroneController, SOURCE_DIR, SOURCE_XML, TRAY_DESCRIPTION,
                   TRAY_INNER_HALF, TRAY_SURFACE_Z, append_drone)

OUTPUT_DIR = Path("/Users/yishuaicai/mywork/mrbtp-demo/outputs/mujoco_hetero/dev_drone")
DT = 0.002
CARGO_HALF = 0.020
CARGO_MASS = 0.040
CORNERS = np.array(list(itertools.product((-CARGO_HALF, CARGO_HALF), repeat=3)))


def make_scene(pad_height=0.20, distance=1.0, yaw=0.0, initial="pad", cargo_offset=(0, 0)):
    root = ET.Element("mujoco", model="改装托盘无焊接载货测试")
    ET.SubElement(root, "compiler", angle="radian", autolimits="true")
    ET.SubElement(root, "option", timestep=str(DT), gravity="0 0 -9.81", integrator="implicitfast",
                  cone="elliptic", iterations="80", tolerance="1e-10")
    world = ET.SubElement(root, "worldbody")
    ET.SubElement(world, "geom", name="ground", type="plane", size="3 3 0.1", rgba="0.2 0.23 0.27 1")
    destination = np.array([distance * np.cos(yaw), distance * np.sin(yaw)])
    for name, xy in (("pad_a", [0, 0]), ("pad_b", destination)):
        ET.SubElement(world, "geom", name=name, type="box",
                      pos=f"{xy[0]} {xy[1]} {pad_height / 2}", size=f"0.34 0.36 {pad_height / 2}",
                      friction="0.9 0.005 0.0001", rgba="0.45 0.5 0.58 1")
    z = pad_height + 0.0004 if initial == "pad" else 0.65
    names = append_drone(root, "drone_", [0, 0, z], yaw)
    c, s = np.cos(yaw), np.sin(yaw)
    dx, dy = cargo_offset
    cargo = ET.SubElement(world, "body", name="cargo",
                          pos=f"{c * dx - s * dy} {s * dx + c * dy} {z + TRAY_SURFACE_Z + CARGO_HALF + 0.0002}",
                          quat=f"{np.cos(yaw / 2)} 0 0 {np.sin(yaw / 2)}")
    ET.SubElement(cargo, "freejoint", name="cargo_free")
    ET.SubElement(cargo, "geom", name="cargo_box", type="box", size="0.02 0.02 0.02", mass=str(CARGO_MASS),
                  friction="0.9 0.005 0.0001", condim="4", rgba="0.94 0.55 0.13 1")
    xml = ET.tostring(root, encoding="unicode")
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return root, xml, model, data, names, destination


def contact_metrics(model, data, controller, cargo_geom):
    support_a = support_b = cargo_support = 0.0
    forbidden = []
    floor_and_walls = {model.geom(controller.prefix + name).id for name in
                       ("tray_floor", "tray_wall_xp", "tray_wall_xn", "tray_wall_yp", "tray_wall_yn")}
    pads = {model.geom("pad_a").id, model.geom("pad_b").id}
    force = np.zeros(6)
    for index in range(data.ncon):
        con = data.contact[index]
        a, b = int(con.geom1), int(con.geom2)
        mujoco.mj_contactForce(model, data, index, force)
        if force[0] < 1e-5:
            continue
        pair = {a, b}
        if cargo_geom in pair and (pair - {cargo_geom}).intersection(floor_and_walls):
            if controller.floor_id in pair:
                world_force = con.frame.reshape(3, 3).T @ force[:3]
                cargo_support += max(0.0, world_force[2] * (1 if b == cargo_geom else -1))
            continue
        if pair.intersection(pads) and pair.intersection(controller.landing_geom_ids):
            world_force = con.frame.reshape(3, 3).T @ force[:3]
            load = max(0.0, world_force[2] * (1 if b in controller.landing_geom_ids else -1))
            if model.geom("pad_a").id in pair:
                support_a += load
            else:
                support_b += load
            continue
        forbidden.append([model.geom(a).name, model.geom(b).name, float(force[0])])
    return support_a, support_b, cargo_support, forbidden


def immutable_snapshot(model, data):
    arrays = ("qpos", "qvel", "qacc", "qfrc_applied", "xfrc_applied", "eq_active",
              "mocap_pos", "mocap_quat", "qacc_warmstart")
    return {name: getattr(data, name).copy() for name in arrays}


class DroneAPITests(unittest.TestCase):
    def test_merge_prefix_assets_and_source_motors(self):
        root, _, model, data, _, _ = make_scene()
        append_drone(root, "second_", [2, 1, 0.6], yaw=0.7)
        merged = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        self.assertEqual(merged.nu, 8)
        self.assertEqual(merged.nkey, 0)
        self.assertEqual(merged.neq, 0)
        for section in ("asset", "default", "sensor", "actuator"):
            for e in root.find(section).iter():
                if "name" in e.attrib:
                    self.assertTrue(e.get("name").startswith(("drone_", "second_")))
                if "file" in e.attrib:
                    self.assertTrue(Path(e.get("file")).is_absolute())
                    self.assertTrue(Path(e.get("file")).is_file())
        self.assertEqual(len(root.findall(".//body[@name='drone_tray']/geom")), 6)
        self.assertEqual(len(root.findall("actuator/motor")), 8)
        self.assertIsNone(root.find("equality"))
        np.testing.assert_allclose(merged.body("second_x2").pos, [2, 1, 0.6])
        np.testing.assert_allclose(merged.body("second_x2").quat, [np.cos(.35), 0, 0, np.sin(.35)])
        for i in range(1, 5):
            aid = model.actuator(f"drone_thrust{i}").id
            self.assertEqual(model.actuator_trntype[aid], mujoco.mjtTrn.mjTRN_SITE)
            np.testing.assert_allclose(model.actuator_gear[aid], [0, 0, 1, 0, 0, (-1 if i % 2 else 1) * .0201])
            np.testing.assert_allclose(model.actuator_ctrlrange[aid], [0, 13])
        np.testing.assert_allclose(model.body_gravcomp, 0)
        self.assertTrue(np.isfinite(data.qpos).all())

    def test_update_reset_only_own_ctrl_and_actual_at_target(self):
        root, _, _, _, _, _ = make_scene(initial="hover")
        append_drone(root, "other_", [2, 0, 0.6])
        model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        controller = DroneController(model, data, "drone_")
        other_ids = [model.actuator(f"other_thrust{i}").id for i in range(1, 5)]
        data.ctrl[other_ids] = [1, 2, 3, 4]
        snap = immutable_snapshot(model, data)
        controller.reset(data)
        controller.command(controller.base_position(data), 0)
        self.assertTrue(controller.at_target(data))
        controller.command([1, 0, 1], 0)
        self.assertFalse(controller.at_target(data))
        for _ in range(5):
            controller.update(data)
        for name, value in snap.items():
            np.testing.assert_array_equal(getattr(data, name), value, err_msg=name)
        np.testing.assert_array_equal(data.ctrl[other_ids], [1, 2, 3, 4])
        self.assertAlmostEqual(controller.dry_mass, 1.375)
        self.assertLess(controller.position_pid.m, 1.5)
        # 仅本单元测试初始化速度：近目标但高速时不得误报到达。
        controller.command(controller.base_position(data), 0)
        data.qvel[controller.dof_adr] = 0.1
        self.assertFalse(controller.at_target(data))
        with self.assertRaises(ValueError):
            controller.command([np.nan, 0, 0])
        with self.assertRaises(ValueError):
            controller.update(data, 0.01)

    def test_rotor_clearance(self):
        _, _, model, data, _, _ = make_scene()
        tray_body = model.body("drone_tray").id
        tray_geoms = np.flatnonzero(model.geom_bodyid == tray_body)
        for i in range(1, 5):
            rotor = model.geom(f"drone_rotor{i}").id
            for tray_geom in tray_geoms:
                distance = mujoco.mj_geomDistance(model, data, rotor, int(tray_geom), 1.0, None)
                self.assertGreater(distance, .01, (i, model.geom(int(tray_geom)).name, distance))

    def test_cargo_mass_ignores_unrelated_subtrees(self):
        root, _, _, _, _, _ = make_scene()
        unrelated = ET.SubElement(root.find("worldbody"), "body", name="unrelated_robot", pos="3 0 .2")
        ET.SubElement(unrelated, "freejoint", name="unrelated_free")
        ET.SubElement(unrelated, "geom", name="unrelated_geom", type="box", size=".1 .1 .1", mass="100")
        model = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        controller = DroneController(model, data, "drone_")
        controller.command([0, 0, .199])
        for _ in range(400):
            controller.update(data)
            mujoco.mj_step(model, data)
            mujoco.mj_forward(model, data)
        self.assertGreater(model.body_subtreemass[0], 100)
        self.assertAlmostEqual(controller.cargo_mass, CARGO_MASS)
        self.assertAlmostEqual(controller.position_pid.m, 1.415)

    def test_without_thrust_drone_falls(self):
        _, _, model, data, _, _ = make_scene(initial="hover")
        controller = DroneController(model, data, "drone_")
        start = controller.base_position(data)[2]
        for _ in range(50):
            mujoco.mj_step(model, data)
        mujoco.mj_forward(model, data)
        self.assertLess(controller.base_position(data)[2], start - .04)
        self.assertLess(data.qvel[controller.dof_adr + 2], -.9)
        np.testing.assert_array_equal(data.ctrl, 0)


def run_flight(case, output_dir):
    root, xml, model, data, _, destination = make_scene(**case["scene"])
    name = case["name"]
    (output_dir / f"{name}.xml").write_text(xml, encoding="utf-8")
    controller = DroneController(model, data, "drone_")
    cargo_body, cargo_geom = model.body("cargo").id, model.geom("cargo_box").id
    initial_rel = data.xmat[controller.body_id].reshape(3, 3).T @ (data.xpos[cargo_body] - controller.tray_position(data))
    pad_z = case["scene"].get("pad_height", .2)
    yaw = case["scene"].get("yaw", 0)
    phases = []
    if case["scene"].get("initial") == "hover":
        phases += [("initial_hover", [0, 0, .65], 8, 1.0, False),
                   ("initial_land", [0, 0, pad_z - .001], 16, 1.0, True)]
    phases += [("pad_settle", [0, 0, pad_z - .001], 6, 1.5, True),
               ("climb", [0, 0, 1.0], 16, 1.0, False),
               ("translate", [*destination, 1.0], 20, 1.0, False),
               ("descend", [*destination, pad_z - .001], 22, 1.0, True),
               ("supported_hold", [*destination, pad_z - .001], 5, 2.0, True)]
    records, phase_results = [], []
    max_rp = max_slip = max_err = max_speed = max_angular = max_z = 0.0
    min_cargo_margin = 1.0
    forbidden_samples, cargo_dropped = [], False
    free_flight_time = 0.0
    hold_support_min = hold_cargo_support_min = float("inf")
    hold_speed_max = hold_angular_max = hold_ctrl_max = hold_error_max = 0.0
    ctrl_min, ctrl_max = np.full(4, np.inf), np.zeros(4)
    step = 0
    for phase_index, (label, target, timeout, settle_time, require_support) in enumerate(phases):
        controller.command(target, yaw)
        phase_start = float(data.time)
        continuous = 0.0
        passed = False
        while data.time - phase_start < timeout:
            controller.update(data, DT)
            mujoco.mj_step(model, data)
            mujoco.mj_forward(model, data)
            state = controller.state(data)
            position = controller.base_position(data)
            rotation = data.xmat[controller.body_id].reshape(3, 3)
            relative = rotation.T @ (data.xpos[cargo_body] - controller.tray_position(data))
            cargo_world_corners = CORNERS @ data.xmat[cargo_body].reshape(3, 3).T + data.xpos[cargo_body]
            local_corners = (cargo_world_corners - controller.tray_position(data)) @ rotation
            margin = TRAY_INNER_HALF - float(np.max(np.abs(local_corners[:, :2])))
            slip = float(np.linalg.norm(relative[:2] - initial_rel[:2]))
            a, b, cargo_force, forbidden = contact_metrics(model, data, controller, cargo_geom)
            if forbidden and len(forbidden_samples) < 10:
                forbidden_samples.append({"time": float(data.time), "phase": label, "contacts": forbidden})
            cargo_dropped |= bool(np.max(np.abs(relative[:2])) > .058 or relative[2] < .005)
            rp = float(np.max(np.abs(state["euler_rpy"][:2])))
            max_rp, max_slip = max(max_rp, rp), max(max_slip, slip)
            max_err, max_speed = max(max_err, state["position_error_m"]), max(max_speed, state["speed_m_s"])
            angular_speed = float(np.linalg.norm(state["body_angular_velocity"]))
            max_angular, max_z = max(max_angular, angular_speed), max(max_z, position[2])
            min_cargo_margin = min(min_cargo_margin, margin)
            ctrl_min = np.minimum(ctrl_min, data.ctrl[controller.motor_ids])
            ctrl_max = np.maximum(ctrl_max, data.ctrl[controller.motor_ids])
            if position[2] > .8 and a + b < .01:
                free_flight_time += DT
            correct_pad = b > 1.0 if label in ("descend", "supported_hold") else a > 1.0
            supported = state["supported"] and state["mode"] == "supported" and correct_pad
            good = state["at_target"] and (not require_support or supported) and cargo_force > .05
            continuous = continuous + DT if good else 0.0
            if label == "supported_hold":
                hold_support_min = min(hold_support_min, b)
                hold_cargo_support_min = min(hold_cargo_support_min, cargo_force)
                hold_speed_max = max(hold_speed_max, state["speed_m_s"])
                hold_angular_max = max(hold_angular_max, angular_speed)
                hold_ctrl_max = max(hold_ctrl_max, float(np.max(data.ctrl[controller.motor_ids])))
                hold_error_max = max(hold_error_max, state["position_error_m"])
            if step % 10 == 0:
                records.append([float(data.time), phase_index, *position, *target, *state["euler_rpy"],
                                *state["linear_velocity"], *data.xpos[cargo_body], *relative,
                                a, b, cargo_force, slip, *data.ctrl[controller.motor_ids]])
            step += 1
            if continuous >= settle_time:
                passed = True
                break
            if cargo_dropped or forbidden or not np.isfinite(data.qpos).all():
                break
        phase_results.append({"phase": label, "passed": passed, "elapsed_s": float(data.time - phase_start),
                              "continuous_stable_s": continuous, "state": controller.state(data)})
        if not passed:
            break
    final_state = controller.state(data)
    cargo_final = data.xpos[cargo_body].copy()
    cargo_destination_error = float(np.linalg.norm(cargo_final[:2] - destination))
    finite_hold = lambda x: float(x) if np.isfinite(x) else None
    checks = {
        "all_phases_passed": len(phase_results) == len(phases) and all(p["passed"] for p in phase_results),
        "roll_pitch_under_6deg": max_rp < np.deg2rad(6),
        "cargo_retained": not cargo_dropped and min_cargo_margin > -.002,
        "cargo_slip_under_12mm": max_slip < .012,
        "no_forbidden_collision": not forbidden_samples,
        "no_equality_or_weld": model.neq == 0,
        "no_external_applied_force": not np.any(data.xfrc_applied) and not np.any(data.qfrc_applied),
        "flight_altitude_reached": .975 < max_z < 1.08 and free_flight_time > 2,
        "delivered_horizontal_distance": cargo_destination_error < .035,
        "finally_supported": final_state["supported"] and final_state["mode"] == "supported",
        "motors_off_on_pad": hold_ctrl_max < 1e-10 and len(phase_results) == len(phases),
        "supported_stable_window": hold_support_min > 12.0 and hold_cargo_support_min > .30
                                   and hold_speed_max < .01 and hold_angular_max < .02
                                   and hold_error_max < .025 and len(phase_results) == len(phases),
        "cargo_mass_not_world_mass": abs(final_state["cargo_mass_kg"] - CARGO_MASS) < 1e-8,
        "no_simulation_warning": all(w.number == 0 for w in data.warning),
    }
    result = {"name": name, "passed": bool(all(checks.values())), "configuration": case["scene"],
              "checks": {key: bool(value) for key, value in checks.items()}, "phases": phase_results,
              "metrics": {"simulation_time_s": float(data.time), "max_roll_pitch_deg": float(np.rad2deg(max_rp)),
                          "max_position_error_including_waypoint_steps_m": max_err,
                          "final_position_error_m": final_state["position_error_m"],
                          "max_speed_m_s": max_speed, "max_angular_speed_rad_s": max_angular,
                          "max_cargo_slip_m": max_slip, "min_cargo_wall_clearance_m": min_cargo_margin,
                          "cargo_dropped": bool(cargo_dropped), "max_base_height_m": max_z,
                          "free_flight_above_0_8m_s": free_flight_time,
                          "cargo_destination_xy_error_m": cargo_destination_error,
                          "final_support_min_N": finite_hold(hold_support_min),
                          "final_cargo_support_min_N": finite_hold(hold_cargo_support_min),
                          "final_hold_max_speed_m_s": hold_speed_max,
                          "final_hold_max_angular_speed_rad_s": hold_angular_max,
                          "final_hold_max_motor_ctrl_N": hold_ctrl_max,
                          "motor_ctrl_min_N": ctrl_min.tolist(), "motor_ctrl_max_N": ctrl_max.tolist()},
              "forbidden_collision_samples": forbidden_samples, "final_state": final_state,
              "final_cargo_position": cargo_final.tolist()}
    columns = ["time_s", "phase", "base_x", "base_y", "base_z", "target_x", "target_y", "target_z",
               "roll", "pitch", "yaw", "vx", "vy", "vz", "cargo_x", "cargo_y", "cargo_z",
               "cargo_tray_x", "cargo_tray_y", "cargo_tray_z", "pad_a_support_N", "pad_b_support_N",
               "cargo_support_N", "cargo_slip_m", "motor1_N", "motor2_N", "motor3_N", "motor4_N"]
    np.savez_compressed(output_dir / f"{name}_trajectory.npz", samples=np.asarray(records),
                        columns=np.array(columns), phases=np.array([p[0] for p in phases]))
    (output_dir / f"{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"name": name, "passed": result["passed"], "metrics": result["metrics"],
                      "failed_checks": [k for k, v in checks.items() if not v]}, ensure_ascii=False), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description="四 motor 真实推进、无 weld 改装托盘载货回归")
    parser.add_argument("--quick", action="store_true", help="仅执行中间高度的一次完整飞行")
    args = parser.parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DroneAPITests)
    unit = unittest.TextTestRunner(verbosity=2).run(suite)
    cases = [{"name": "pad_020_distance_100", "scene": {"pad_height": .20, "distance": 1.0}}]
    if not args.quick:
        cases += [
            {"name": "pad_012_distance_080_yaw", "scene": {"pad_height": .12, "distance": .8,
                                                           "yaw": .6, "cargo_offset": (.003, -.002)}},
            {"name": "pad_030_distance_120_yaw", "scene": {"pad_height": .30, "distance": 1.2,
                                                           "yaw": -.8, "cargo_offset": (-.003, .002)}},
            {"name": "hover_init_distance_100", "scene": {"pad_height": .20, "distance": 1.0,
                                                          "initial": "hover", "yaw": 1.2}},
        ]
    flights = [run_flight(case, OUTPUT_DIR) for case in cases]
    sources = [Path(__file__).resolve(), Path(__file__).with_name("drone.py").resolve(), SOURCE_XML,
               SOURCE_DIR / "drone_delivery/main.py", SOURCE_DIR / "drone_delivery/controllers/pid.py",
               SOURCE_DIR / "drone_delivery/controllers/mixer.py"]
    summary = {"passed": unit.wasSuccessful() and all(f["passed"] for f in flights),
               "python_executable": sys.executable, "mujoco_version": mujoco.__version__, "timestep_s": DT,
               "tray_description": TRAY_DESCRIPTION, "cargo_side_m": .04, "cargo_mass_kg": CARGO_MASS,
               "cargo_placement": "仅在 MJCF 初始化中放入托盘；未执行 Fetch 装卸",
               "propulsion": "源 x2.xml 的四个 site motor，复用源 PID 与 mixer，仅写自己的 ctrl",
               "collision_policy": "允许货箱-托盘和机身落台接触；转子、货箱落台/地面等其余接触均失败",
               "limitations": ["水平站台高度 0.12–0.30 m；飞行目标高度 1.0 m，水平运输 0.8–1.2 m",
                               "静风、4 cm/0.04 kg 单层轻货、慢速近水平运动；未验证重载、避障及动态装卸",
                               "源四 motor 为直接推力模型，不含电机转速动态或空气下洗",
                               "货物滑移和禁碰撞按每个 0.002 s 物理步检查；轨迹按 0.02 s 采样"],
               "unit_tests": {"run": unit.testsRun, "failures": len(unit.failures), "errors": len(unit.errors)},
               "sources_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
               "flights": flights}
    (OUTPUT_DIR / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(f"总结果：{'通过' if summary['passed'] else '失败'}；{OUTPUT_DIR / 'results.json'}", flush=True)
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
