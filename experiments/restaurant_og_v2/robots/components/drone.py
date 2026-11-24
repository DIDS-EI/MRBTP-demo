"""Skydio X2 四 motor 推力接口；中心托盘为改装件，不是原厂功能。

复用 drone_delivery/main.py 的位置环→姿态环→mixer 顺序，不导入其焊接载货任务。
目标是机身原点的世界坐标。仅验证水平站台、轻载、慢速、近水平飞行；
不包含避障或 Fetch 装卸。调用方负责 0.002 s 物理步长与向下的标准重力。
"""


from __future__ import annotations


import importlib.util


from pathlib import Path


import xml.etree.ElementTree as ET


import mujoco


import numpy as np


from . import drone_pid as _pid, drone_mixer as _mixer

SOURCE_DIR = Path("/Users/yishuaicai/mywork/mujoco-robotics-demos/drone_delivery")


SOURCE_XML = SOURCE_DIR / "assets/mujoco_menagerie/skydio_x2/x2.xml"


TRAY_SURFACE_Z = 0.116


TRAY_INNER_HALF = 0.032


TRAY_WALL_TOP_Z = 0.140


TRAY_DESCRIPTION = "机身中心上方改装载货盘（底板和四面短壁），非 Skydio 原厂功能"


def _numbers(values):
    return " ".join(f"{float(x):.12g}" for x in values)


class DroneController:
    """仅写自己四路 ctrl 的闭环控制；reset 仅重置控制器，不重置物理状态。

    xy 期望速度 ≤0.22 m/s，z 上升 ≤0.20、下降 ≤0.12 m/s，倾角命令 ≤6°。
    质量前馈来自自身 subtree 和托盘实际接触支撑的独立动态 subtree，绝不取全场质量。
    飞行中短暂失去货物接触时保留载荷估计；落台后持续无接触 0.5 s 才清除。
    只支持直接由托盘底板承载的轻货，不支持多层堆载、持续外力或飞行中装卸。
    落台目标的机身 z 设为平台顶面减 0.001 m，真实触台后退桨；到达不等于落台，
    外层任务须同时检查 state()['supported'] 和 mode == 'supported'。
    """

    def __init__(self, model, data, prefix):
        self.model = model
        self.prefix = prefix
        self.body_id = model.body(prefix + "x2").id
        self.tray_site_id = model.site(prefix + "tray_center").id
        self.floor_id = model.geom(prefix + "tray_floor").id
        self.motor_ids = np.array([model.actuator(prefix + f"thrust{i}").id for i in range(1, 5)])
        joint = model.body_jntadr[self.body_id]
        if joint < 0 or model.jnt_type[joint] != mujoco.mjtJoint.mjJNT_FREE:
            raise ValueError("无人机根节点必须有 freejoint")
        self.qpos_adr = int(model.jnt_qposadr[joint])
        self.dof_adr = int(model.jnt_dofadr[joint])
        self.body_ids = {self.body_id}
        for bid in range(self.body_id + 1, model.nbody):
            if int(model.body_parentid[bid]) in self.body_ids:
                self.body_ids.add(bid)
        self.geom_ids = {gid for gid in range(model.ngeom) if int(model.geom_bodyid[gid]) in self.body_ids}
        self.rotor_ids = {model.geom(prefix + f"rotor{i}").id for i in range(1, 5)}
        self.landing_geom_ids = {gid for gid in self.geom_ids
                                 if model.geom_bodyid[gid] == self.body_id
                                 and gid not in self.rotor_ids and model.geom_contype[gid] != 0}
        self.dry_mass = float(model.body_subtreemass[self.body_id])
        gravity = model.opt.gravity
        if not np.allclose(gravity, [0, 0, -9.81], atol=1e-5):
            raise ValueError("当前控制器限定 gravity='0 0 -9.81'")
        self.position_pid = _pid.PositionPID(self.dry_mass, kp_xy=1.4, kd_xy=2.4,
                                             kp_z=6, kd_z=4, ki_z=0.8, max_tilt_deg=6)
        self.attitude_pid = _pid.AttitudePID()
        self.reset(data)

    def reset(self, data):
        self.position_pid.reset()
        self.position_pid.update_mass(self.dry_mass)
        self.target = self.base_position(data)
        self.target_yaw = float(_pid.quat_to_euler_zyx(data.xquat[self.body_id])[2])
        self.cargo_mass = 0.0
        self._missing_load_time = 0.0
        self._support_time = 0.0
        self._motor_scale = 1.0
        self._attitude_integral = np.zeros(3)
        self._xy_integral = np.zeros(2)
        self.mode = "flying"

    def command(self, target_xyz, yaw=0):
        target = np.asarray(target_xyz, dtype=float)
        if target.shape != (3,) or not np.isfinite(target).all() or not np.isfinite(yaw):
            raise ValueError("目标必须是有限三维坐标及 yaw")
        self.target = target.copy()
        self.target_yaw = float(_pid.wrap_pi(yaw))

    def base_position(self, data):
        return data.xpos[self.body_id].copy()

    def tray_position(self, data):
        """返回托盘底板上表面中心的世界坐标，而不是货物中心。"""
        return data.site_xpos[self.tray_site_id].copy()

    def _velocity(self, data):
        return data.qvel[self.dof_adr:self.dof_adr + 6].copy()

    def _contacts(self, data):
        support = 0.0
        cargo_roots = set()
        force = np.zeros(6)
        for index in range(data.ncon):
            con = data.contact[index]
            g1, g2 = int(con.geom1), int(con.geom2)
            if g1 not in self.geom_ids and g2 not in self.geom_ids:
                continue
            mujoco.mj_contactForce(self.model, data, index, force)
            if force[0] <= 0:
                continue
            world_force = con.frame.reshape(3, 3).T @ force[:3]
            for own, other, sign in ((g1, g2, -1), (g2, g1, 1)):
                bid = int(self.model.geom_bodyid[other])
                if own in self.landing_geom_ids and self.model.body_weldid[bid] == 0:
                    support += max(0.0, sign * world_force[2])
                if own == self.floor_id and bid not in self.body_ids:
                    root = int(self.model.body_rootid[bid])
                    local = data.xmat[self.body_id].reshape(3, 3).T @ (data.xpos[bid] - self.tray_position(data))
                    if (self.model.body_dofnum[root] > 0 and -sign * world_force[2] > 0.001
                            and np.max(np.abs(local[:2])) < TRAY_INNER_HALF and 0 < local[2] < 0.08):
                        cargo_roots.add(root)
        mass = sum(float(self.model.body_subtreemass[bid]) for bid in cargo_roots)
        return support, mass

    def update(self, data, dt=0.002):
        if not np.isfinite(dt) or not 0 < dt <= 0.005:
            raise ValueError("控制周期必须在 (0, 0.005] s 内；验证周期为 0.002 s")
        pos = self.base_position(data)
        velocity = self._velocity(data)
        support, load = self._contacts(data)
        if load > 0:
            self.cargo_mass = load
            self._missing_load_time = 0.0
        else:
            self._missing_load_time += dt
            if support > 0.1 and self._missing_load_time > 0.5:
                self.cargo_mass = 0.0
        self.position_pid.update_mass(self.dry_mass + self.cargo_mass)
        error = self.target - pos
        # 首次触台时推力仍抵消几乎全部重力，微小但真实的向上接触力即可启动退桨。
        can_land = (support > 0.001 and error[2] < 0.015 and np.linalg.norm(error[:2]) < 0.025
                    and np.linalg.norm(velocity[:3]) < 0.05)
        self._support_time = self._support_time + dt if can_land else 0.0
        if self._support_time > 0.10:
            self.mode = "landing"
            self._motor_scale = max(0.0, self._motor_scale - dt / 0.5)
            self.position_pid.reset()
            self._attitude_integral[:] = 0
            self._xy_integral[:] = 0
            if self._motor_scale == 0:
                self.mode = "supported"
        elif error[2] > 0.025 or support <= 0.1:
            self.mode = "flying"
            self._motor_scale = min(1.0, self._motor_scale + dt / 0.35)
        # 将位置误差变为限速期望速度，再复用源 PositionPID 的阻尼和积分结构。
        v_xy = self.position_pid.kp_xy / self.position_pid.kd_xy * error[:2]
        v_xy *= min(1.0, 0.22 / max(np.linalg.norm(v_xy), 1e-12))
        v_z = np.clip(self.position_pid.kp_z / self.position_pid.kd_z * error[2], -0.12, 0.20)
        shaped = pos + np.r_[v_xy * self.position_pid.kd_xy / self.position_pid.kp_xy,
                             v_z * self.position_pid.kd_z / self.position_pid.kp_z]
        previous_iz = self.position_pid.iz
        thrust, roll, pitch = self.position_pid.step(pos, velocity[:3], shaped, self.target_yaw, dt)
        # 限速巡航的持续位置误差不是载荷偏差；只在目标附近积分，避免爬升后长时间过冲。
        if support > 0.1 or self._motor_scale < 1.0 or abs(error[2]) > 0.08:
            self.position_pid.iz = previous_iz if self.mode == "flying" else 0.0
        euler = _pid.quat_to_euler_zyx(data.xquat[self.body_id])
        if self.mode == "flying" and support < 0.1 and np.linalg.norm(error[:2]) < 0.08:
            self._xy_integral += np.clip(error[:2], -0.1, 0.1) * dt
            self._xy_integral = np.clip(self._xy_integral, -0.15, 0.15)
        cy, sy = np.cos(self.target_yaw), np.sin(self.target_yaw)
        ax, ay = 0.18 * self._xy_integral
        pitch += (cy * ax + sy * ay) / 9.81
        roll -= (-sy * ax + cy * ay) / 9.81
        desired = np.array([np.clip(roll, -np.deg2rad(6), np.deg2rad(6)),
                            np.clip(pitch, -np.deg2rad(6), np.deg2rad(6)), self.target_yaw])
        if self.mode == "flying" and support < 0.1:
            self._attitude_integral += _pid.wrap_pi(desired - euler) * dt
            self._attitude_integral = np.clip(self._attitude_integral, -0.08, 0.08)
        torque = self.attitude_pid.step(euler, velocity[3:], desired) + 0.35 * self._attitude_integral
        thrust /= max(0.9, float(data.xmat[self.body_id].reshape(3, 3)[2, 2]))
        ctrl = _mixer.mix_motors(thrust, torque) * self._motor_scale
        # 物理执行只允许这一处写 ctrl；无 qpos/qvel/xfrc/qfrc/eq_active 写入。
        data.ctrl[self.motor_ids] = ctrl

    def at_target(self, data):
        velocity = self._velocity(data)
        euler = _pid.quat_to_euler_zyx(data.xquat[self.body_id])
        return bool(np.linalg.norm(self.target - self.base_position(data)) < 0.025
                    and np.linalg.norm(velocity[:3]) < 0.04
                    and np.linalg.norm(velocity[3:]) < 0.10
                    and abs(_pid.wrap_pi(self.target_yaw - euler[2])) < 0.04
                    and np.max(np.abs(euler[:2])) < np.deg2rad(3))

    def state(self, data):
        support, detected_load = self._contacts(data)
        velocity = self._velocity(data)
        euler = _pid.quat_to_euler_zyx(data.xquat[self.body_id])
        return {"mode": self.mode, "base_position": self.base_position(data).tolist(),
                "tray_position": self.tray_position(data).tolist(), "target": self.target.tolist(),
                "yaw_target": self.target_yaw, "euler_rpy": euler.tolist(),
                "linear_velocity": velocity[:3].tolist(), "body_angular_velocity": velocity[3:].tolist(),
                "position_error_m": float(np.linalg.norm(self.target - self.base_position(data))),
                "speed_m_s": float(np.linalg.norm(velocity[:3])), "at_target": self.at_target(data),
                "supported": bool(support > 0.1), "support_force_N": support,
                "dry_mass_kg": self.dry_mass, "cargo_mass_kg": self.cargo_mass,
                "contact_detected_cargo_mass_kg": detected_load,
                "motor_ctrl_N": data.ctrl[self.motor_ids].tolist()}

