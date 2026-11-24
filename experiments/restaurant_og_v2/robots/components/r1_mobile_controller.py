"""R1Pro 平面位置伺服控制器；唯一物理钟由调用者持有。

调用命令后，每个外层物理步先 update()，再由外层调用 mj_step。
世界坐标单位为米、角度为弧度；rotation 是世界系 3x3 旋转矩阵。
本模块只写主 data.ctrl；IK 的关节试探仅发生在独立 scratch MjData。
不规划避障，不控制轮子，不声称完成接触抓取。
"""


from __future__ import annotations


import math


from collections import deque


import mujoco


import numpy as np


from scipy.spatial.transform import Rotation


def _wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def _finite_vector(value, shape, name):
    array = np.asarray(value, dtype=float)
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(f"{name} 必须是有限值数组，形状为 {shape}")
    return array.copy()


class R1MobileController:
    """非阻塞接口；一个实例持有 R1 的 25 个位置执行器，不触碰 Spot。

    at_target(component) 的 component 为 base/left_arm/right_arm/
    left_gripper/right_gripper/all。到位需实际误差和速度连续合格 0.2 秒。
    stop() 是位置伺服制动保持，不是瞬时清零物理速度。
    timeout 使用 data.time，故暂停仿真不会消耗超时预算。
    """

    MAX_SPEED = 0.16
    MAX_YAW_RATE = 0.35
    POSITION_TOL = 0.006
    TURN_POSITION_TOL = 0.006  # task may separately budget small pivot drift
    YAW_TOL = 0.012
    ARM_POSITION_TOL = 0.004
    ARM_ROTATION_TOL = 0.025
    SETTLE_TIME = 0.2
    ARM_CTRL_RATE = 0.45
    GRIPPER_CTRL_RATE = 0.025

    def __init__(self, model, data):
        self.model, self.data = model, data
        self._root = model.body("base_link").id
        if model.body_parentid[self._root] != 0:
            raise ValueError("base_link 必须是 world 的直接子节点")
        self._world_origin = model.body_pos[self._root].copy()
        rest = np.empty(9)
        mujoco.mju_quat2Mat(rest, model.body_quat[self._root])
        self._rest_rotation = rest.reshape(3, 3)
        if not np.allclose(self._rest_rotation[2], [0, 0, 1], atol=1e-8):
            raise ValueError("基座初始姿态必须是平面 yaw")
        self._xy_axes = self._rest_rotation[:2, :2].copy()
        names = ["base_x", "base_y", "base_rz"]
        names += [f"torso_joint{i}" for i in range(1, 5)]
        for side in ("left", "right"):
            names += [f"{side}_arm_joint{i}" for i in range(1, 8)]
            names += [f"{side}_gripper_finger_joint{i}" for i in (1, 2)]
        self._joint = {name: model.joint(name).id for name in names}
        self._act = {name: model.actuator("servo_" + name).id for name in names}
        self._q = {name: int(model.jnt_qposadr[j]) for name, j in self._joint.items()}
        self._v = {name: int(model.jnt_dofadr[j]) for name, j in self._joint.items()}
        for name in names:
            a, j = self._act[name], self._joint[name]
            if (model.actuator_trntype[a] != mujoco.mjtTrn.mjTRN_JOINT
                    or model.actuator_trnid[a, 0] != j
                    or not np.allclose(model.actuator_gear[a], [1, 0, 0, 0, 0, 0])
                    or model.actuator_gainprm[a, 0] <= 0
                    or not np.isclose(model.actuator_biasprm[a, 1], -model.actuator_gainprm[a, 0])):
                raise ValueError(f"servo_{name} 不是预期的直接关节位置伺服")
        for name, axis, kind in zip(names[:3], np.eye(3), [2, 2, 3]):
            j = self._joint[name]
            if (model.jnt_bodyid[j] != self._root or model.jnt_type[j] != kind
                    or not np.allclose(model.jnt_axis[j], axis)):
                raise ValueError("基座必须是同一 body 上的 x/y slide 和 z hinge")
        self._owned = np.array([self._act[n] for n in names], dtype=int)
        self._base_a = np.array([self._act[n] for n in names[:3]])
        self._base_q = np.array([self._q[n] for n in names[:3]])
        self._base_v = np.array([self._v[n] for n in names[:3]])
        self._rest_q = model.qpos0[self._base_q].copy()
        self._joint_targets = data.ctrl.copy()
        self._ctrl_ref = data.ctrl.copy()
        self._lower = np.full(model.nu, -np.inf)
        self._upper = np.full(model.nu, np.inf)
        for n in names:
            a, j = self._act[n], self._joint[n]
            if model.actuator_ctrllimited[a]:
                self._lower[a], self._upper[a] = model.actuator_ctrlrange[a]
            if model.jnt_limited[j]:
                lo, hi = model.jnt_range[j]
                self._lower[a] = max(lo, self._lower[a])
                self._upper[a] = min(hi, self._upper[a])
            self._joint_targets[a] = data.qpos[self._q[n]]
            self._ctrl_ref[a] = data.qpos[self._q[n]]
        self._body_names = names[3:]
        self._arms = {}
        self._grips = {}
        self._scratch = mujoco.MjData(model)
        for side in ("left", "right"):
            arm_names = [f"{side}_arm_joint{i}" for i in range(1, 8)]
            grip_names = [f"{side}_gripper_finger_joint{i}" for i in (1, 2)]
            self._arms[side] = dict(
                q=np.array([self._q[n] for n in arm_names]),
                v=np.array([self._v[n] for n in arm_names]),
                a=np.array([self._act[n] for n in arm_names]),
                tcp=model.site(f"{side}_gripper_tcp").id,
                state="idle", target=None, deadline=math.inf, since=None,
                last_ik=-math.inf, ik=None)
            self._grips[side] = dict(
                q=np.array([self._q[n] for n in grip_names]),
                v=np.array([self._v[n] for n in grip_names]),
                a=np.array([self._act[n] for n in grip_names]),
                state="idle", deadline=math.inf, since=None, opening=None)
            grip = self._grips[side]
            grip["open_q"] = np.array([self._lower[grip["a"][0]], self._upper[grip["a"][1]]])
            pads = [model.geom(f"{side}_gripper_finger_link{i}_pad").id for i in (1, 2)]
            if any(model.geom_type[g] != mujoco.mjtGeom.mjGEOM_BOX for g in pads):
                raise ValueError("夹爪间距标定要求原模型的 box 指垫")
            s = self._scratch
            s.qpos[:] = data.qpos
            s.qpos[grip["q"]] = grip["open_q"]
            mujoco.mj_kinematics(model, s)
            axis = s.xaxis[self._joint[grip_names[0]]]
            if not np.allclose(axis, s.xaxis[self._joint[grip_names[1]]], atol=1e-7):
                raise ValueError("原模型两指滑动轴应同向")
            extent = sum(np.abs(s.geom_xmat[g].reshape(3, 3).T @ axis) @ model.geom_size[g] for g in pads)
            gap = float((s.geom_xpos[pads[1]] - s.geom_xpos[pads[0]]) @ axis - extent)
            if gap <= 0:
                raise ValueError("夹爪在关节开端已相交；不能安全标定间距")
            grip["max_opening"] = gap
            travel = min(self._upper[grip["a"][0]] - grip["open_q"][0],
                         grip["open_q"][1] - self._lower[grip["a"][1]])
            grip["min_opening"] = max(0.0, gap - 2 * travel)
        self._jp = np.zeros((3, model.nv))
        self._jr = np.zeros((3, model.nv))
        self._xy_ref = self.world_xy
        self._yaw_ref = float(data.qpos[self._base_q[2]])
        self._goal_xy = self.world_xy
        self._goal_yaw = self.yaw
        self._yaw_joint_goal = self._yaw_ref
        self._base_state = "idle"
        self._phase = "hold"
        self._waypoints = deque()
        self._final_yaw = None
        self._direction = 1.0
        self._deadline = math.inf
        self._since = None
        self._last_time = float(data.time)
        self._speed_ref = 0.0
        self._yaw_speed_ref = 0.0
        self._reason = None

    @property
    def world_xy(self):
        return self.data.body(self._root).xpos[:2].copy()

    @property
    def yaw(self):
        rotation = self.data.body(self._root).xmat.reshape(3, 3)
        return math.atan2(rotation[1, 0], rotation[0, 0])

    @property
    def base_phase(self):
        return self._phase

    def world_to_joint_xy(self, world_xy):
        point = _finite_vector(world_xy, (2,), "world_xy")
        return self._rest_q[:2] + self._xy_axes.T @ (point - self._world_origin[:2])

    def joint_to_world_xy(self, joint_xy):
        point = _finite_vector(joint_xy, (2,), "joint_xy")
        return self._world_origin[:2] + self._xy_axes @ (point - self._rest_q[:2])

    def _check_xy(self, point):
        q = self.world_to_joint_xy(point)
        if np.any(q < self._lower[self._base_a[:2]]) or np.any(q > self._upper[self._base_a[:2]]):
            raise ValueError("路径点超出基座位置伺服范围")

    def _resolve_yaw(self, yaw):
        if not np.isfinite(yaw):
            raise ValueError("yaw 必须有限")
        actual = float(self.data.qpos[self._base_q[2]])
        nearest = actual + _wrap(float(yaw) - self.yaw)
        a = self._base_a[2]
        candidates = [nearest + 2 * math.pi * k for k in range(-2, 3)]
        feasible = [q for q in candidates if self._lower[a] <= q <= self._upper[a]]
        if not feasible:
            # 原 XML 使用 ±3.14 而不是 ±pi；允许在实际姿态容差内贴边，
            # 否则合法的正西导航会被错误拒绝，不能通过改模型范围来绕过。
            feasible = [float(np.clip(q, self._lower[a], self._upper[a])) for q in candidates
                        if abs(q - np.clip(q, self._lower[a], self._upper[a])) <= self.YAW_TOL / 2]
        if not feasible:
            raise ValueError("yaw 无法在姿态容差内由基座角度伺服范围表达")
        return min(feasible, key=lambda q: abs(q - actual))

    def _timeout_at(self, timeout):
        if not np.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout 必须是正的仿真秒数")
        return float(self.data.time) + float(timeout)

    def _begin_base(self, timeout):
        deadline = self._timeout_at(timeout)
        if self._base_state == "active":
            raise RuntimeError("基座命令执行中；请先 stop() 再替换")
        self._deadline = deadline
        self._base_state, self._reason = "active", None
        self._since = None
        self._waypoints.clear()
        self._final_yaw = None
        self._direction = 1.0
        self._goal_xy, self._goal_yaw = self.world_xy, self.yaw
        self._yaw_joint_goal = float(self.data.qpos[self._base_q[2]])
        self._speed_ref = self._yaw_speed_ref = 0.0
        # 移动基座时冻结手臂的当前关节，不追逐旧的世界 TCP 目标。
        for arm in self._arms.values():
            arm.update(state="holding", target=None, since=None)
            self._joint_targets[arm["a"]] = self.data.qpos[arm["q"]]

    def turn_to(self, yaw, *, timeout=30.0):
        """原地转向世界 yaw；非阻塞，完成状态查询 at_target()。"""
        joint_goal = self._resolve_yaw(yaw)
        self._begin_base(timeout)
        self._goal_xy = self.world_xy
        self._goal_yaw = _wrap(float(yaw))
        self._yaw_joint_goal = joint_goal
        self._phase = "final_turn"

    def move_forward(self, distance, *, timeout=30.0):
        """沿调用时实际朝向移动有符号距离；负值为沿朝向倒退。"""
        if not np.isfinite(distance):
            raise ValueError("distance 必须有限")
        heading = self.yaw
        target = self.world_xy + float(distance) * np.array([math.cos(heading), math.sin(heading)])
        self._check_xy(target)
        self._begin_base(timeout)
        self._goal_xy, self._goal_yaw = target, heading
        self._yaw_joint_goal = self._resolve_yaw(heading)
        self._direction = 1.0 if distance >= 0 else -1.0
        self._phase = "turn"

    def navigate(self, path, final_yaw=None, *, timeout=120.0):
        """path 是世界系 (N,2) 折线；每段先静止转向，再沿实际朝向前进。

        不含避障或全局规划。路径首点可等于当前点；空路径可仅指定末姿态。
        """
        points = np.asarray(path, dtype=float)
        if points.size == 0:
            points = np.empty((0, 2))
        if points.ndim != 2 or points.shape[1] != 2 or not np.isfinite(points).all():
            raise ValueError("path 必须是有限的 (N,2) 世界坐标")
        for point in points:
            self._check_xy(point)
        if final_yaw is not None:
            self._resolve_yaw(final_yaw)
        self._begin_base(timeout)
        self._waypoints.extend(point.copy() for point in points)
        self._final_yaw = None if final_yaw is None else float(final_yaw)
        self._next_segment()

    def _next_segment(self):
        self._since = None
        while self._waypoints:
            point = self._waypoints.popleft()
            delta = point - self.world_xy
            if np.linalg.norm(delta) <= self.POSITION_TOL / 2:
                continue
            self._goal_xy = point
            self._goal_yaw = math.atan2(delta[1], delta[0])
            try:
                self._yaw_joint_goal = self._resolve_yaw(self._goal_yaw)
            except ValueError:
                self.stop(reason="unreachable_heading")
                return
            self._phase = "turn"
            return
        if self._final_yaw is not None:
            self._goal_yaw = _wrap(self._final_yaw)
            self._yaw_joint_goal = self._resolve_yaw(self._final_yaw)
        self._phase = "final_turn"

    def _pose_error(self, arm, target, data):
        xyz, rotation = target
        tcp = arm["tcp"]
        pos_error = xyz - data.site_xpos[tcp]
        current = data.site_xmat[tcp].reshape(3, 3)
        # mj_jacSite 的旋转雅可比在世界系，误差也必须在世界系。
        rot_error = Rotation.from_matrix(rotation @ current.T).as_rotvec()
        return pos_error, rot_error

    def _solve_ik(self, arm, target, *, retries):
        s, m = self._scratch, self.model
        qids, aids = arm["q"], arm["a"]
        s.qpos[:] = self.data.qpos
        lo, hi = self._lower[aids] + 1e-5, self._upper[aids] - 1e-5
        initial = np.clip(self.data.qpos[qids], lo, hi)
        seeds = [initial]
        if retries:
            bend = initial.copy()
            bend[0], bend[3] = -0.8, -1.0
            seeds += [np.clip(bend, lo, hi), (lo + hi) * 0.5]
        best = None
        iterations = 0
        for seed in seeds:
            s.qpos[qids] = seed
            for _ in range(180 if retries else 35):
                iterations += 1
                mujoco.mj_kinematics(m, s)
                mujoco.mj_comPos(m, s)
                ep, er = self._pose_error(arm, target, s)
                pe, re = float(np.linalg.norm(ep)), float(np.linalg.norm(er))
                score = pe * pe + 0.09 * re * re
                if best is None or score < best[0]:
                    best = (score, s.qpos[qids].copy(), pe, re)
                if pe < 0.0004 and re < 0.003:
                    return best[1], dict(success=True, position_error=pe, rotation_error=re, iterations=iterations)
                mujoco.mj_jacSite(m, s, self._jp, self._jr, arm["tcp"])
                jac = np.vstack((self._jp[:, arm["v"]], 0.3 * self._jr[:, arm["v"]]))
                error = np.r_[ep, 0.3 * er]
                damping = 0.008 if pe < 0.04 else 0.025
                dq = jac.T @ np.linalg.solve(jac @ jac.T + damping**2 * np.eye(6), error)
                dq *= min(1.0, 0.16 / max(float(np.max(np.abs(dq))), 1e-12))
                old = s.qpos[qids].copy()
                accepted = False
                for scale in (1.0, 0.5, 0.2, 0.05):
                    s.qpos[qids] = np.clip(old + scale * dq, lo, hi)
                    mujoco.mj_kinematics(m, s)
                    nep, ner = self._pose_error(arm, target, s)
                    if nep @ nep + 0.09 * (ner @ ner) < score:
                        accepted = True
                        break
                if not accepted:
                    break
        return best[1], dict(success=best[2] < 0.001 and best[3] < 0.008,
                             position_error=best[2], rotation_error=best[3], iterations=iterations)

    def arm_target(self, side, world_xyz, rotation, *, timeout=20.0):
        """给单臂 6D 世界 TCP 目标；返回 IK 诊断，不代表物理到位。

        side 为 left/right。基座仍在执行时拒绝世界 TCP 命令，避免语义冲突。
        """
        if side not in self._arms:
            raise ValueError("side 必须是 left 或 right")
        if self._base_state == "active":
            raise RuntimeError("请先等待基座到位或 stop()，再指定世界 TCP")
        target = (_finite_vector(world_xyz, (3,), "world_xyz"),
                  _finite_vector(rotation, (3, 3), "rotation"))
        r = target[1]
        if not np.allclose(r @ r.T, np.eye(3), atol=1e-6) or not np.isclose(np.linalg.det(r), 1, atol=1e-6):
            raise ValueError("rotation 必须是 SO(3) 旋转矩阵")
        deadline = self._timeout_at(timeout)
        arm = self._arms[side]
        solution, info = self._solve_ik(arm, target, retries=True)
        arm.update(state="active" if info["success"] else "ik_failed", target=target,
                   deadline=deadline, since=None, last_ik=float(self.data.time), ik=info)
        self._joint_targets[arm["a"]] = solution if info["success"] else self.data.qpos[arm["q"]]
        return info.copy()

    def gripper_limits(self, side):
        """返回不让指垫穿越的物理开口范围（米），从原模型几何标定。"""
        if side not in self._grips:
            raise ValueError("side 必须是 left 或 right")
        grip = self._grips[side]
        return (grip["min_opening"], grip["max_opening"])

    def _actual_opening(self, grip):
        closing = self.data.qpos[grip["q"]] - grip["open_q"]
        return float(grip["max_opening"] - closing[0] + closing[1])

    def gripper(self, side, opening, *, timeout=6.0):
        """opening 是两指垫内表面的物理间距，米；范围查询 gripper_limits。

        原 XML 无穿越范围约 [0, 0.005006]m；派生修复模型的 joint1
        [-.030,0]、joint2 [0,.030] 自动标定为 [.005006,.065006]m。
        正 joint1、负 joint2 是闭合方向；不能靠穿过另一手指制造大开口。
        最小开口表示空夹爪闭合端，不代表已经抓住物体。
        """
        lo, hi = self.gripper_limits(side)
        if not np.isfinite(opening) or not lo <= opening <= hi:
            raise ValueError(f"opening 必须在原模型物理开口范围 [{lo},{hi}] 米")
        grip = self._grips[side]
        deadline = self._timeout_at(timeout)
        closing = (grip["max_opening"] - opening) / 2
        targets = grip["open_q"] + np.array([closing, -closing])
        if np.any(targets < self._lower[grip["a"]]) or np.any(targets > self._upper[grip["a"]]):
            raise ValueError("opening 超出模型关节或执行器范围")
        grip.update(state="active", opening=float(opening), deadline=deadline, since=None)
        self._joint_targets[grip["a"]] = targets

    def stop(self, *, reason="stopped"):
        """取消所有在途目标，以实际关节位置制动保持；继续调用 update。"""
        self._base_state = "timeout" if reason == "timeout" else "stopped"
        self._reason, self._phase, self._since = reason, "hold", None
        self._waypoints.clear()
        self._xy_ref = self.world_xy
        self._yaw_ref = float(self.data.qpos[self._base_q[2]])
        self._speed_ref = self._yaw_speed_ref = 0.0
        for arm in self._arms.values():
            arm.update(state="holding", target=None, since=None)
        for grip in self._grips.values():
            grip.update(state="holding", since=None, opening=None)
        for n in self._body_names:
            self._joint_targets[self._act[n]] = self.data.qpos[self._q[n]]
        self.data.ctrl[self._base_a[:2]] = self.world_to_joint_xy(self._xy_ref)
        self.data.ctrl[self._base_a[2]] = self._yaw_ref
        # 立即撤销旧目标；这里允许制动时重设参考而不是延续旧的远端目标。
        for n in self._body_names:
            a, v = self._act[n], self._v[n]
            self._ctrl_ref[a] = np.clip(self._joint_targets[a] + self.data.qfrc_bias[v]
                                       / self.model.actuator_gainprm[a, 0], self._lower[a], self._upper[a])
            self.data.ctrl[a] = self._ctrl_ref[a]

    def _settled(self, valid, since):
        now = float(self.data.time)
        since = (now if since is None else since) if valid else None
        return since, since is not None and now - since >= self.SETTLE_TIME - 1e-9

    def _base_feedback(self):
        xy_error = float(np.linalg.norm(self._goal_xy - self.world_xy))
        yaw_error = abs(_wrap(self._goal_yaw - self.yaw))
        velocity = self.data.qvel[self._base_v]
        return xy_error, yaw_error, float(np.linalg.norm(velocity[:2])), abs(float(velocity[2]))

    def _update_base(self, dt):
        if self._base_state not in ("active", "at_target"):
            return
        if self._base_state == "active" and self.data.time >= self._deadline:
            self.stop(reason="timeout")
            return
        pe, re, speed, yaw_rate = self._base_feedback()
        phase = self._phase
        # 对参考速度使用保守余量；硬件外力仍可能造成超速，不能靠改 qvel 伪造约束。
        yaw_gap = self._yaw_joint_goal - self._yaw_ref
        desired_w = np.clip(1.8 * yaw_gap, -0.29, 0.29)
        if phase == "drive":
            desired_w = np.clip(desired_w, -0.06, 0.06)
        self._yaw_speed_ref += float(np.clip(desired_w - self._yaw_speed_ref, -0.28 * dt, 0.28 * dt))
        yaw_step = self._yaw_speed_ref * dt
        if abs(yaw_step) > abs(yaw_gap) and yaw_step * yaw_gap >= 0:
            yaw_step = yaw_gap
            self._yaw_speed_ref = 0.0
        # 堵转时不把位置参考不断积分到远处。
        actual_joint_yaw = float(self.data.qpos[self._base_q[2]])
        if abs(self._yaw_ref + yaw_step - actual_joint_yaw) <= 0.065 or yaw_step * (self._yaw_ref - actual_joint_yaw) < 0:
            self._yaw_ref += yaw_step
        if phase == "drive":
            heading = np.array([math.cos(self.yaw), math.sin(self.yaw)]) * self._direction
            remaining = float((self._goal_xy - self._xy_ref) @ heading)
            desired_v = min(0.135, max(0.0, 1.3 * remaining))
            if re > 0.035 or yaw_rate > 0.04:
                desired_v = 0.0
            if speed > self.MAX_SPEED or np.linalg.norm(self._xy_ref - self.world_xy) > 0.07:
                desired_v = 0.0
            self._speed_ref += float(np.clip(desired_v - self._speed_ref, -0.18 * dt, 0.12 * dt))
            step = min(max(remaining, 0.0), self._speed_ref * dt)
            # 唯一平移增量：严格投影到实际 body.xmat 导出的 yaw，绝不补横向分量。
            next_xy = self._xy_ref + step * heading
            try:
                self._check_xy(next_xy)
            except ValueError:
                self.stop(reason="position_limit")
                return
            self._xy_ref = next_xy
        else:
            self._speed_ref = 0.0
        valid = re <= self.YAW_TOL and speed <= 0.008 and yaw_rate <= 0.015
        if phase == "turn":
            valid = valid and np.linalg.norm(self.world_xy - self._xy_ref) <= self.TURN_POSITION_TOL
        else:
            valid = valid and pe <= self.POSITION_TOL
        self._since, settled = self._settled(valid, self._since)
        if phase == "turn" and settled:
            self._phase, self._since = "drive", None
        elif phase == "drive" and settled:
            if self._waypoints or self._final_yaw is not None:
                self._next_segment()
            else:
                self._base_state, self._phase = "at_target", "done"
        elif phase in ("final_turn", "done"):
            self._base_state = "at_target" if settled else "active"
            if settled:
                self._phase = "done"

    def update(self):
        """只写 ctrl；不推进时间。相同 data.time 重复调用不会推进控制状态。"""
        now = float(self.data.time)
        elapsed = now - self._last_time
        if elapsed < -1e-10:
            self.stop(reason="clock_reversed")
            raise RuntimeError("data.time 倒退；重置仿真后请重建控制器")
        if elapsed > 0.05:
            self._since = None
            for channel in (*self._arms.values(), *self._grips.values()):
                channel["since"] = None
        dt = min(max(elapsed, 0.0), 0.02)
        self._last_time = now
        if dt > 0:
            self._update_base(dt)
            for arm in self._arms.values():
                if arm["state"] not in ("active", "at_target"):
                    continue
                ep, er = self._pose_error(arm, arm["target"], self.data)
                valid = (np.linalg.norm(ep) <= self.ARM_POSITION_TOL
                         and np.linalg.norm(er) <= self.ARM_ROTATION_TOL
                         and np.max(np.abs(self.data.qvel[arm["v"]])) <= 0.025)
                arm["since"], settled = self._settled(valid, arm["since"])
                arm["state"] = "at_target" if settled else "active"
                if not settled and now >= arm["deadline"]:
                    arm.update(state="timeout", since=None)
                    self._joint_targets[arm["a"]] = self.data.qpos[arm["q"]]
                elif now - arm["last_ik"] >= 0.08:
                    solution, info = self._solve_ik(arm, arm["target"], retries=False)
                    arm.update(last_ik=now, ik=info)
                    if info["success"]:
                        self._joint_targets[arm["a"]] = solution
            for grip in self._grips.values():
                if grip["state"] not in ("active", "at_target"):
                    continue
                error = np.max(np.abs(self.data.qpos[grip["q"]] - self._joint_targets[grip["a"]]))
                valid = error < 0.00025 and np.max(np.abs(self.data.qvel[grip["v"]])) < 0.003
                grip["since"], settled = self._settled(valid, grip["since"])
                grip["state"] = "at_target" if settled else "active"
                if not settled and now >= grip["deadline"]:
                    grip.update(state="timeout", since=None)
                    self._joint_targets[grip["a"]] = self.data.qpos[grip["q"]]
            for n in self._body_names:
                a, v = self._act[n], self._v[n]
                # 用位置目标偏置补偿重力；仍然只有 ctrl，不写 qfrc_applied。
                desired = np.clip(self._joint_targets[a] + self.data.qfrc_bias[v]
                                  / self.model.actuator_gainprm[a, 0], self._lower[a], self._upper[a])
                rate = self.GRIPPER_CTRL_RATE if "finger" in n else self.ARM_CTRL_RATE
                self._ctrl_ref[a] += np.clip(desired - self._ctrl_ref[a], -rate * dt, rate * dt)
        self.data.ctrl[self._base_a[:2]] = self.world_to_joint_xy(self._xy_ref)
        self.data.ctrl[self._base_a[2]] = self._yaw_ref
        self.data.ctrl[self._owned[3:]] = self._ctrl_ref[self._owned[3:]]

    def at_target(self, component="base"):
        """查询 update 更新的实际反馈到位状态，不以 IK 成功替代物理成功。"""
        if component == "base":
            return self._base_state == "at_target"
        channels = {f"{side}_arm": arm for side, arm in self._arms.items()}
        channels.update({f"{side}_gripper": grip for side, grip in self._grips.items()})
        if component == "all":
            return self.at_target() and all(c["state"] in ("idle", "holding", "at_target") for c in channels.values())
        if component not in channels:
            raise ValueError("未知 component")
        return channels[component]["state"] == "at_target"

    def status(self):
        pe, re, speed, yaw_rate = self._base_feedback()
        result = dict(time=float(self.data.time), base=dict(
            state=self._base_state, phase=self._phase, reason=self._reason,
            position_error=pe, yaw_error=re, speed=speed, yaw_rate=yaw_rate,
            goal_xy=self._goal_xy.tolist(), goal_yaw=self._goal_yaw, settled_since=self._since))
        for side, arm in self._arms.items():
            entry = dict(state=arm["state"], ik=arm["ik"], settled_since=arm["since"])
            if arm["target"] is not None:
                ep, er = self._pose_error(arm, arm["target"], self.data)
                entry.update(position_error=float(np.linalg.norm(ep)), rotation_error=float(np.linalg.norm(er)))
            result[f"{side}_arm"] = entry
        for side, grip in self._grips.items():
            result[f"{side}_gripper"] = dict(state=grip["state"], opening=grip["opening"],
                actual_opening=self._actual_opening(grip), max_opening=grip["max_opening"],
                settled_since=grip["since"])
        return result

