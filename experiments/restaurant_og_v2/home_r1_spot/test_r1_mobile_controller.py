"""独立、无 GPU 的真实 MuJoCo 回归测试。仅向 r1_controller_test 写产物。

运行：指定 mujoco 环境的 python -B test_r1_mobile_controller.py
轨迹 result 为每步实际 [world_x, world_y, yaw]，不是目标或插值轨迹。
qpos/qvel/time 是采样时状态，ctrl 是随后一个物理步应用的控制。
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path
import subprocess
import traceback
import xml.etree.ElementTree as ET
from unittest.mock import patch

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from r1_mobile_controller import R1MobileController

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "r1pro_demo" / "r1pro_scene.xml"
OUT = HERE / "r1_controller_test"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_scene():
    # 每次创建产物前明确核验父目录；源 XML 从不覆盖。
    subprocess.run(["ls", "-ld", str(HERE)], check=True)
    OUT.mkdir(exist_ok=True)
    root = ET.parse(SOURCE).getroot()
    world = root.find("worldbody")
    removed = []
    for child in list(world):
        if child.get("name") in ("left_object", "right_object", "left_shelf", "right_shelf"):
            removed.append(child.get("name"))
            world.remove(child)
    for asset in root.findall("./asset/*"):
        if asset.get("file"):
            asset.set("file", str((SOURCE.parent / asset.get("file")).resolve()))
    target = OUT / "r1pro_free_test.xml"
    ET.indent(root)
    ET.ElementTree(root).write(target, encoding="unicode")
    return target, removed


class Harness:
    def __init__(self, model, summary):
        self.model = model
        self.data = mujoco.MjData(model)
        mujoco.mj_forward(model, self.data)
        self.controller = R1MobileController(model, self.data)
        self.summary = summary
        self.rows = {k: [] for k in ("result", "qpos", "qvel", "ctrl", "time", "stage", "phase",
                                    "left_tcp", "right_tcp", "base_state", "base_goal", "base_dwell")}
        self.guard_calls = 0
        self.max_command_lateral = 0.0
        self.max_command_speed = 0.0
        self.max_command_yaw_rate = 0.0
        self.max_arm_ctrl_rate = 0.0
        self.max_gripper_ctrl_rate = 0.0
        self.translation_in_turn = 0.0

    def guarded(self, fn, *args, **kwargs):
        d = self.data
        arrays = ("qpos", "qvel", "qacc", "qacc_warmstart", "act", "xfrc_applied", "qfrc_applied", "mocap_pos", "mocap_quat")
        before = {k: getattr(d, k).copy() for k in arrays}
        old_time = d.time
        # 即便未来有人把 mj_step 藏入辅助函数，也不能由控制器调用。
        with patch.object(mujoco, "mj_step", side_effect=AssertionError("控制器不能拥有物理钟")):
            result = fn(*args, **kwargs)
        require(d.time == old_time, "控制器改写了物理时间")
        for key in arrays:
            require(np.array_equal(getattr(d, key), before[key]), f"控制器改写主 data.{key}")
        self.guard_calls += 1
        return result

    def tick(self, stage):
        c, d, m = self.controller, self.data, self.model
        old_ctrl, old_phase, yaw = d.ctrl.copy(), c.base_phase, c.yaw
        elapsed = min(max(float(d.time) - c._last_time, 0), 0.02)
        self.guarded(c.update)
        if elapsed > 0 and old_phase not in ("hold",) and c.base_phase != "hold":
            delta = c._xy_axes @ (d.ctrl[c._base_a[:2]] - old_ctrl[c._base_a[:2]])
            self.max_command_speed = max(self.max_command_speed, float(np.linalg.norm(delta) / elapsed))
            self.max_command_yaw_rate = max(self.max_command_yaw_rate,
                abs(float(d.ctrl[c._base_a[2]] - old_ctrl[c._base_a[2]])) / elapsed)
            if old_phase == "drive":
                lateral = abs(float(delta @ np.array([-math.sin(yaw), math.cos(yaw)])))
                self.max_command_lateral = max(self.max_command_lateral, lateral / elapsed)
            else:
                self.translation_in_turn = max(self.translation_in_turn, float(np.linalg.norm(delta)))
        if elapsed > 0:
            for arm in c._arms.values():
                self.max_arm_ctrl_rate = max(self.max_arm_ctrl_rate,
                    float(np.max(np.abs(d.ctrl[arm["a"]] - old_ctrl[arm["a"]]))) / elapsed)
            for grip in c._grips.values():
                self.max_gripper_ctrl_rate = max(self.max_gripper_ctrl_rate,
                    float(np.max(np.abs(d.ctrl[grip["a"]] - old_ctrl[grip["a"]]))) / elapsed)
        status = c.status()
        self.rows["result"].append(np.r_[c.world_xy, c.yaw])
        for key in ("qpos", "qvel", "ctrl"):
            self.rows[key].append(getattr(d, key).copy())
        self.rows["time"].append(float(d.time))
        self.rows["stage"].append(stage)
        self.rows["phase"].append(c.base_phase)
        self.rows["base_state"].append(status["base"]["state"])
        self.rows["base_goal"].append(np.r_[c._goal_xy, c._goal_yaw])
        since = status["base"]["settled_since"]
        self.rows["base_dwell"].append(0.0 if since is None else float(d.time) - since)
        for side in ("left", "right"):
            tcp = d.site(f"{side}_gripper_tcp")
            self.rows[f"{side}_tcp"].append(np.r_[tcp.xpos, tcp.xmat])
        # 整个测试只有此处推进物理；forward 仅刷新采样时刻的实际派生状态。
        mujoco.mj_step(m, d)
        mujoco.mj_forward(m, d)
        require(np.isfinite(d.qpos).all() and np.isfinite(d.qvel).all(), "物理状态出现非有限值")
        require(not np.any(d.warning.number), f"MuJoCo 警告 {d.warning.number}")
        for grip in c._grips.values():
            require(c._actual_opening(grip) > -0.0002, "指垫发生穿越而非正常开合")

    def run_seconds(self, stage, seconds):
        end = self.data.time + seconds
        while self.data.time < end - 1e-9:
            self.tick(stage)

    def run_until(self, stage, component="base", limit=40.0):
        start_index = len(self.rows["time"])
        start_time = float(self.data.time)
        while self.data.time - start_time < limit:
            self.tick(stage)
            if self.controller.at_target(component):
                self.summary["segments"][stage] = dict(
                    start_index=start_index, end_index=len(self.rows["time"]) - 1,
                    duration=float(self.data.time) - start_time,
                    status=self.controller.status())
                print(f"通过 {stage}，仿真时刻 {self.data.time:.3f}s", flush=True)
                return
            status = self.controller.status()[component]
            if status["state"] in ("timeout", "ik_failed", "stopped"):
                break
        self.summary["segments"][stage] = dict(start_index=start_index,
            end_index=len(self.rows["time"]) - 1, status=self.controller.status())
        raise AssertionError(f"{stage}/{component} 未到位：{self.controller.status()}")

    def motion_metrics(self, stage):
        indices = np.flatnonzero(np.asarray(self.rows["stage"]) == stage)
        pose = np.asarray(self.rows["result"])[indices]
        qvel = np.asarray(self.rows["qvel"])[indices]
        c = self.controller
        velocity = qvel[:, c._base_v[:2]] @ c._xy_axes.T
        heading = np.c_[np.cos(pose[:, 2]), np.sin(pose[:, 2])]
        lateral = np.sum(velocity * np.c_[-heading[:, 1], heading[:, 0]], axis=1)
        forward = np.sum(velocity * heading, axis=1)
        speed = np.linalg.norm(velocity, axis=1)
        moving = speed > 0.02
        ratio = float(np.linalg.norm(lateral[moving]) / max(np.linalg.norm(forward[moving]), 1e-12))
        angles = np.degrees(np.arctan2(np.abs(lateral[moving]), np.abs(forward[moving])))
        delta = pose[-1, :2] - pose[0, :2]
        ideal = heading[0]
        # 同时从实际路径差分计算，不只相信广义速度映射。
        diff = np.diff(pose[:, :2], axis=0)
        path_angles = np.degrees(np.arctan2(np.abs(np.sum(diff * np.c_[-heading[:-1, 1], heading[:-1, 0]], axis=1)),
                                         np.abs(np.sum(diff * heading[:-1], axis=1))))
        path_moving = np.linalg.norm(diff, axis=1) > 0.02 * self.model.opt.timestep
        return dict(displacement=delta.tolist(), actual_heading_start=float(pose[0, 2]),
                    path_heading=float(math.atan2(delta[1], delta[0])),
                    net_lateral_displacement_m=abs(float(delta @ np.array([-ideal[1], ideal[0]]))),
                    lateral_velocity_rms_ratio=ratio,
                    velocity_alignment_p95_deg=float(np.percentile(angles, 95)) if len(angles) else 0,
                    path_alignment_p95_deg=float(np.percentile(path_angles[path_moving], 95)) if np.any(path_moving) else 0,
                    max_speed=float(speed.max()), max_yaw_rate=float(np.max(np.abs(qvel[:, c._base_v[2]]))))

    def save(self):
        arrays = {key: np.asarray(value) for key, value in self.rows.items()}
        arrays["result_columns"] = np.array(["world_x", "world_y", "actual_yaw"])
        arrays["model_path"] = np.array(str(OUT / "r1pro_free_test.xml"))
        arrays["joint_names"] = np.array([self.model.joint(i).name for i in range(self.model.njnt)])
        arrays["actuator_names"] = np.array([self.model.actuator(i).name for i in range(self.model.nu)])
        np.savez_compressed(OUT / "trajectory.npz", **arrays)


def compatibility_checks(summary):
    reports = {}
    for path in (HERE / "house.xml", HERE / "expanded_garden.xml"):
        model = mujoco.MjModel.from_xml_path(str(path))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        before_q, before_v, before_x = data.qpos.copy(), data.qvel.copy(), data.xfrc_applied.copy()
        ctrl_before = data.ctrl.copy()
        c = R1MobileController(model, data)
        require(np.allclose(c.world_xy, model.body("base_link").pos[:2]), "未读取模型初始 world 偏移")
        require(np.allclose(c.world_to_joint_xy(c.world_xy), [0, 0]), "world→joint 偏移错误")
        test_joint = np.array([0.24, -0.13])
        require(np.allclose(c.world_to_joint_xy(c.joint_to_world_xy(test_joint)), test_joint), "偏移逆变换不一致")
        c.turn_to(0.1)
        c.update()
        other = np.setdiff1d(np.arange(model.nu), c._owned)
        require(np.array_equal(data.ctrl[other], ctrl_before[other]), "写到了 Spot 或非 R1 执行器")
        require(np.array_equal(data.qpos, before_q) and np.array_equal(data.qvel, before_v)
                and np.array_equal(data.xfrc_applied, before_x) and data.time == 0, "兼容性检查写入了主状态")
        reports[path.name] = dict(world_origin=c._world_origin.tolist(), actuator_count=len(c._owned),
                                 untouched_other_actuators=len(other), physics_stepped=False,
                                 base_joint_names=[model.joint(j).name for j in [c._joint[n] for n in ("base_x", "base_y", "base_rz")]],
                                 base_actuator_names=[model.actuator(a).name for a in c._base_a],
                                 world_to_joint_verified=True)
    summary["model_compatibility"] = reports


def run_physics(h):
    c, d = h.controller, h.data
    # 确认重复时钟不能假造停留时间或命令进度。
    h.guarded(c.turn_to, 0.0)
    for _ in range(110):
        h.guarded(c.update)
    require(not c.at_target(), "零物理时间重复 update 却宣称到位")
    h.run_until("initial_settle", limit=8)
    h.run_seconds("initial_settle", 0.8)

    h.guarded(c.move_forward, 0.40)
    target1 = c._goal_xy.copy()
    h.run_until("forward_1")
    h.summary["forward_1"] = h.motion_metrics("forward_1")
    h.summary["forward_1"]["position_error_m"] = float(np.linalg.norm(c.world_xy - target1))
    h.summary["forward_1"]["yaw_error_rad"] = c.status()["base"]["yaw_error"]

    before_turn = c.world_xy.copy()
    h.guarded(c.turn_to, math.pi / 2)
    h.run_until("turn_90")
    h.summary["turn_90"] = dict(position_drift_m=float(np.linalg.norm(c.world_xy - before_turn)),
        actual_yaw=c.yaw, yaw_error_rad=abs(c.yaw - math.pi / 2))
    require(abs(c.yaw - math.pi / 2) <= c.YAW_TOL, "90度转向实际反馈错误")

    h.guarded(c.move_forward, 0.35)
    target2 = c._goal_xy.copy()
    h.run_until("forward_2")
    h.summary["forward_2"] = h.motion_metrics("forward_2")
    h.summary["forward_2"]["position_error_m"] = float(np.linalg.norm(c.world_xy - target2))
    h.summary["forward_2"]["yaw_error_rad"] = c.status()["base"]["yaw_error"]
    for stage in ("forward_1", "forward_2"):
        metrics = h.summary[stage]
        require(metrics["lateral_velocity_rms_ratio"] < 0.02, f"{stage} 实际横向滑移过大")
        require(metrics["path_alignment_p95_deg"] < 2.0, f"{stage} 路径和朝向不一致")
        require(metrics["position_error_m"] <= c.POSITION_TOL, f"{stage} 实际位置未到位")
    require(h.summary["forward_2"]["displacement"][1] > 0.34, "转90度之后未沿新朝向前进")
    require(abs(h.summary["forward_2"]["displacement"][0]) < 0.006, "第二段仍在沿旧世界 x 轴滑动")

    # 转向后明确指定姿态为 base-local I，而不是拿 IK 结果反过来充当目标。
    for side, y in (("left", 0.37), ("right", -0.37)):
        root = d.body("base_link")
        base_rotation = root.xmat.reshape(3, 3).copy()
        local_xyz = np.array([0.25, y, 0.85])
        world_xyz = root.xpos + base_rotation @ local_xyz
        target_rotation = base_rotation @ np.eye(3)
        info = h.guarded(c.arm_target, side, world_xyz, target_rotation)
        h.summary[f"{side}_ik"] = dict(initial_solver=info, target_base_local=local_xyz.tolist(),
            target_world_xyz=world_xyz.tolist(), target_world_rotation=target_rotation.tolist())
        require(info["success"], f"{side} 转向后 6D IK 无解：{info}")
        require(not c.at_target(f"{side}_arm"), "IK 有解不能直接当成物理到位")
        h.run_until(f"{side}_arm", component=f"{side}_arm", limit=22)
        tcp = d.site(f"{side}_gripper_tcp")
        actual_local = base_rotation.T @ (tcp.xpos - root.xpos)
        rotation_error = np.linalg.norm(Rotation.from_matrix(target_rotation @ tcp.xmat.reshape(3, 3).T).as_rotvec())
        h.summary[f"{side}_ik"].update(actual_base_local=actual_local.tolist(),
            actual_world_xyz=tcp.xpos.tolist(), position_error_m=float(np.linalg.norm(tcp.xpos - world_xyz)),
            rotation_error_rad=float(rotation_error), final_status=c.status()[f"{side}_arm"])
        require(np.linalg.norm(tcp.xpos - world_xyz) <= c.ARM_POSITION_TOL, "真实 TCP 位置不满足阈值")
        require(rotation_error <= c.ARM_ROTATION_TOL, "真实 TCP 姿态不满足阈值")
        require(d.time - c.status()[f"{side}_arm"]["settled_since"] >= c.SETTLE_TIME,
                "手臂实际反馈到位未持续0.2秒")

    h.summary["native_gripper_limits_m"] = {s: c.gripper_limits(s) for s in ("left", "right")}
    for opening, label in ((0.004, "open"), (0.0, "close")):
        for side in ("left", "right"):
            h.guarded(c.gripper, side, opening)
        h.run_until(f"grippers_{label}", component="left_gripper", limit=7)
        if not c.at_target("right_gripper"):
            h.run_until(f"right_gripper_{label}", component="right_gripper", limit=7)
        h.summary[f"grippers_{label}"] = {side: c.status()[f"{side}_gripper"] for side in ("left", "right")}
        require(c.at_target("right_gripper"), "右夹爪未到位")

    arm_q_before = {s: d.qpos[a["q"]].copy() for s, a in c._arms.items()}
    start = c.world_xy
    path = start + np.array([[0, 0], [0.20, 0], [0.20, -0.20]])
    h.guarded(c.navigate, path, 0.0, timeout=65)
    require(all(c.status()[f"{s}_arm"]["state"] == "holding" for s in ("left", "right")), "基座运动未暂停世界 TCP 目标")
    h.run_until("navigate", limit=66)
    h.summary["navigate"] = dict(path=path.tolist(), actual_xy=c.world_xy.tolist(),
        position_error_m=float(np.linalg.norm(c.world_xy - path[-1])), yaw_error_rad=abs(c.yaw),
        arm_joint_hold_error_rad={s: float(np.max(np.abs(d.qpos[a["q"]] - arm_q_before[s]))) for s, a in c._arms.items()})
    require(np.linalg.norm(c.world_xy - path[-1]) <= c.POSITION_TOL, "navigate 最终路径点错误")
    require(abs(c.yaw) <= c.YAW_TOL, "navigate 最终姿态错误")
    require(max(h.summary["navigate"]["arm_joint_hold_error_rad"].values()) < 0.01, "基座运动时未保持手臂关节")

    # 超时和 stop 均需真实动态制动，不能改写速度来通过断言。
    h.guarded(c.move_forward, 0.30, timeout=0.9)
    h.run_seconds("timeout_motion", 1.0)
    require(c.status()["base"]["state"] == "timeout", "超时未终止命令")
    require(not c.at_target(), "超时被错误标记到位")
    timeout_pose = c.world_xy
    h.run_seconds("timeout_brake", 1.5)
    h.summary["timeout"] = dict(state=c.status()["base"]["state"],
        braking_displacement_m=float(np.linalg.norm(c.world_xy - timeout_pose)), speed=c.status()["base"]["speed"])
    require(c.status()["base"]["speed"] < 0.008, "超时后基座未制动")

    h.guarded(c.move_forward, 0.30)
    h.run_seconds("before_stop", 1.5)
    stop_velocity = d.qvel.copy()
    stop_pose = c.world_xy
    h.guarded(c.stop)
    require(np.array_equal(d.qvel, stop_velocity), "stop 直接清零了物理速度")
    h.run_seconds("after_stop", 1.5)
    brake_path = np.asarray(h.rows["result"])[np.asarray(h.rows["stage"]) == "after_stop", :2]
    h.summary["stop"] = dict(state=c.status()["base"]["state"],
        initial_speed=float(np.linalg.norm(stop_velocity[c._base_v[:2]])),
        final_speed=c.status()["base"]["speed"], braking_displacement_m=float(np.linalg.norm(c.world_xy - stop_pose)),
        max_braking_excursion_m=float(np.linalg.norm(brake_path - stop_pose, axis=1).max()))
    require(h.summary["stop"]["max_braking_excursion_m"] < 0.05, "stop 制动距离过大")
    require(c.status()["base"]["speed"] < 0.008, "stop 后基座未制动")
    require(not c.at_target(), "stop 后错误标记旧任务到位")

    h.guarded(c.move_forward, -0.10)
    h.run_until("reverse")
    h.summary["reverse"] = h.motion_metrics("reverse")
    require(h.summary["reverse"]["displacement"][0] < -0.094, "有符号距离倒退失败")

    tcp = d.site("left_gripper_tcp")
    info = h.guarded(c.arm_target, "left", tcp.xpos + [0.04, 0, 0],
                     tcp.xmat.reshape(3, 3).copy(), timeout=0.05)
    require(info["success"], "手臂超时测试目标不可达")
    h.run_seconds("arm_timeout", 0.8)
    require(c.status()["left_arm"]["state"] == "timeout", "手臂超时未终止")
    arm_speed = float(np.max(np.abs(d.qvel[c._arms["left"]["v"]])))
    require(arm_speed < 0.025, "手臂超时后未制动保持")
    h.guarded(c.gripper, "left", c.gripper_limits("left")[1], timeout=0.01)
    h.run_seconds("gripper_timeout", 0.6)
    require(c.status()["left_gripper"]["state"] == "timeout", "夹爪超时未终止")
    h.summary["channel_timeouts"] = dict(left_arm=c.status()["left_arm"],
        left_gripper=c.status()["left_gripper"], arm_final_joint_speed=arm_speed)

    # 不可达 IK 与输入验证不能改主状态或推进物理。
    unreachable = h.guarded(c.arm_target, "left", d.body("base_link").xpos + [8, 0, 8], np.eye(3))
    require(not unreachable["success"] and not c.at_target("left_arm"), "不可达 IK 被错误宣称成功")
    h.summary["unreachable_ik"] = unreachable
    for fn, args in ((c.gripper, ("left", 0.04)), (c.arm_target, ("left", [0, 0, 1], np.zeros((3, 3)))),
                     (c.navigate, ([[np.nan, 0]],)), (c.turn_to, (np.nan,)), (c.move_forward, (20.0,))):
        try:
            h.guarded(fn, *args)
        except ValueError:
            pass
        else:
            raise AssertionError(f"未拒绝无效输入：{fn.__name__}")
    h.summary["invalid_inputs_rejected"] = 5
    h.guarded(c.navigate, [], None)
    h.run_until("empty_path")
    h.summary["empty_path_verified"] = True
    h.guarded(c.turn_to, math.pi)
    h.run_until("turn_pi_boundary")
    west_target = c.world_xy + [-0.10, 0]
    h.guarded(c.navigate, [west_target], math.pi)
    h.run_until("navigate_west")
    h.summary["pi_boundary"] = dict(actual_yaw=c.yaw,
        yaw_error_rad=abs(math.atan2(math.sin(c.yaw - math.pi), math.cos(c.yaw - math.pi))),
        position_error_m=float(np.linalg.norm(c.world_xy - west_target)))
    require(h.summary["pi_boundary"]["yaw_error_rad"] <= c.YAW_TOL, "±pi 姿态边界错误")
    require(h.summary["pi_boundary"]["position_error_m"] <= c.POSITION_TOL, "正西路径未到位")

    qvel = np.asarray(h.rows["qvel"])
    max_speed = float(np.linalg.norm(qvel[:, c._base_v[:2]], axis=1).max())
    max_yaw = float(np.abs(qvel[:, c._base_v[2]]).max())
    h.summary["invariants"] = dict(guarded_calls=h.guard_calls,
        no_main_state_writes=True, controller_physics_steps=0,
        max_actual_base_speed_m_s=max_speed, max_actual_yaw_rate_rad_s=max_yaw,
        max_ctrl_translation_speed_m_s=h.max_command_speed,
        max_ctrl_yaw_rate_rad_s=h.max_command_yaw_rate,
        max_ctrl_lateral_speed_m_s=h.max_command_lateral,
        max_translation_increment_during_turn_m=h.translation_in_turn,
        max_arm_ctrl_rate_rad_s=h.max_arm_ctrl_rate,
        max_gripper_ctrl_rate_m_s=h.max_gripper_ctrl_rate)
    require(max_speed <= c.MAX_SPEED, f"实际基座超速 {max_speed}")
    require(max_yaw <= c.MAX_YAW_RATE, f"实际基座转向超速 {max_yaw}")
    require(h.max_command_speed <= c.MAX_SPEED + 1e-8, "平移参考超速")
    require(h.max_command_yaw_rate <= c.MAX_YAW_RATE + 1e-8, "转向参考超速")
    require(h.max_command_lateral < 1e-9, "平移参考含横向增量")
    require(h.translation_in_turn < 1e-12, "尚在转向就开始平移参考")
    require(h.max_arm_ctrl_rate <= c.ARM_CTRL_RATE + 1e-8, "手臂 ctrl 未限速")
    require(h.max_gripper_ctrl_rate <= c.GRIPPER_CTRL_RATE + 1e-8, "夹爪 ctrl 未限速")
    completed = np.asarray(h.rows["base_state"]) == "at_target"
    require(np.all(np.asarray(h.rows["base_dwell"])[completed] >= c.SETTLE_TIME - 1e-8), "未持续反馈0.2秒就标记到位")
    h.summary["settle_duration_verified"] = True


def main():
    watched = [SOURCE, HERE / "house.xml", HERE / "expanded_garden.xml"]
    hashes = {str(p): digest(p) for p in watched}
    summary = dict(success=False, source_model=str(SOURCE), segments={}, contact_grasp_verified=False,
                   note="平面位置伺服验证，不是轮子动力学；未验证实际抓物。")
    h = None
    failure = None
    try:
        model_path, removed = make_scene()
        summary.update(test_model=str(model_path), removed_only=removed, model_sha256=hashes,
                       timestep=0.002, rotation_target="base-local I，世界目标 R_base @ I",
                       trajectory_schema=dict(result="N×3 实际 world_x/world_y/yaw", qpos="N×nq",
                           qvel="N×nv", ctrl="N×nu，采样后下一物理步使用", time="N 仿真秒",
                           tcp="left_tcp/right_tcp: N×12，世界xyz + 展平3×3旋转矩阵"))
        tree = ast.parse((HERE / "r1_mobile_controller.py").read_text())
        require(not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr in ("mj_step", "mj_step1", "mj_step2", "mj_resetData")
                        for node in ast.walk(tree)), "控制器源码包含推进或重置物理调用")
        compatibility_checks(summary)
        model = mujoco.MjModel.from_xml_path(str(model_path))
        h = Harness(model, summary)
        run_physics(h)
        summary["success"] = True
    except Exception as error:
        failure = error
        summary["error"] = str(error)
        summary["traceback"] = traceback.format_exc()
    finally:
        summary["original_models_unchanged"] = all(digest(Path(p)) == sha for p, sha in hashes.items())
        if not summary["original_models_unchanged"]:
            summary["success"] = False
            failure = AssertionError("源模型被改写")
        if h is not None:
            h.save()
            summary.update(samples=len(h.rows["time"]), simulated_seconds=float(h.data.time),
                           trajectory_file=str(OUT / "trajectory.npz"))
        (OUT / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({k: v for k, v in summary.items() if k not in ("segments", "traceback", "model_sha256")},
                         ensure_ascii=False, indent=2), flush=True)
    if failure is not None:
        raise failure


if __name__ == "__main__":
    main()
