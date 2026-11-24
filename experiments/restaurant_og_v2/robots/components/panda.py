"""绝对位姿 IK 与连续限速执行器目标；实际 MjData 只写 ctrl。"""


import math


import numpy as np


import mujoco


class PandaController:
    def __init__(self, model, robot):
        self.model = model
        self.robot = robot['id']
        self.scratch = mujoco.MjData(model)
        self.joints = np.array([model.joint(f'{self.robot}_joint{i}').id for i in range(1, 8)])
        self.qadr = model.jnt_qposadr[self.joints]
        self.dadr = model.jnt_dofadr[self.joints]
        self.act = np.array([model.actuator(f'{self.robot}_actuator{i}').id for i in range(1, 8)])
        self.gripper = model.actuator(f'{self.robot}_actuator8').id
        self.fingers = np.array([model.jnt_qposadr[model.joint(f'{self.robot}_finger_joint{i}').id] for i in (1, 2)])
        self.site = model.site(f'{self.robot}_tcp').id
        self.home = np.array([0., -.4, 0., -2.1, 0., 1.7, math.pi / 4])
        yaw = robot.get('yaw', math.pi / 2)
        self.quat = np.array([0., math.cos(yaw / 2), math.sin(yaw / 2), 0.])
        self.low = model.jnt_range[self.joints, 0] + .015
        self.high = model.jnt_range[self.joints, 1] - .015
        self.jp = np.zeros((3, model.nv))
        self.jr = np.zeros((3, model.nv))
        self.qcmd = self.home.copy()
        self.qspeed = np.zeros(7)
        self.grip_cmd = 255.
        self.mode = 'home'
        self.ik_error = (0., 0.)
        self.reference = np.zeros(3)
        self.goal = np.zeros(3)
        self.started = 0.
        self.duration = 1.

    def reset(self, data):
        self.qcmd = data.qpos[self.qadr].copy()
        self.qspeed[:] = 0
        self.grip_cmd = 255.
        self.reference = data.site_xpos[self.site].copy()
        self.goal = self.reference.copy()
        self.mode = 'home'
        self.started = data.time
        self.duration = 1.
        self.qstart = self.qcmd.copy()

    def pose_error(self, data, target):
        current = np.empty(4)
        mujoco.mju_mat2Quat(current, data.site_xmat[self.site])
        local = np.empty(3)
        mujoco.mju_subQuat(local, self.quat, current)
        return np.asarray(target) - data.site_xpos[self.site], data.site_xmat[self.site].reshape(3, 3) @ local

    def solve_ik(self, data, target, seed=None, iterations=12):
        # 仅 scratch 可写 qpos，不修改执行状态。
        d = self.scratch
        d.qpos[:] = data.qpos
        q = np.array(self.qcmd if seed is None else seed, copy=True)
        for _ in range(iterations):
            d.qpos[self.qadr] = q
            mujoco.mj_kinematics(self.model, d)
            mujoco.mj_comPos(self.model, d)
            ep, er = self.pose_error(d, target)
            if np.linalg.norm(ep) < .00015 and np.linalg.norm(er) < .0008:
                break
            mujoco.mj_jacSite(self.model, d, self.jp, self.jr, self.site)
            jac = np.vstack((self.jp[:, self.dadr], self.jr[:, self.dadr] * .35))
            residual = np.r_[ep, er * .35]
            inverse = jac.T @ np.linalg.solve(jac @ jac.T + np.eye(6) * .00008, np.eye(6))
            dq = inverse @ residual
            dq += (np.eye(7) - inverse @ jac) @ ((self.home - q) * .018)
            q = np.clip(q + dq * min(1., .16 / max(np.max(np.abs(dq)), 1e-12)), self.low, self.high)
        d.qpos[self.qadr] = q
        mujoco.mj_kinematics(self.model, d)
        ep, er = self.pose_error(d, target)
        self.ik_error = (float(np.linalg.norm(ep)), float(np.linalg.norm(er)))
        return q

    def move(self, data, target, speed=.19):
        self.start = self.reference.copy() if self.mode == 'cart' else data.site_xpos[self.site].copy()
        self.goal = np.asarray(target, dtype=float).copy()
        self.duration = max(.45, 1.875 * np.linalg.norm(self.goal - self.start) / speed)
        self.started = data.time
        self.mode = 'cart'

    def go_home(self, data):
        self.qstart = self.qcmd.copy()
        self.duration = max(.8, 1.875 * np.max(np.abs(self.home - self.qstart)) / .65)
        self.started = data.time
        self.mode = 'home'

    def hold(self):
        self.mode = 'hold'
        self.qspeed[:] = 0

    def update(self, data, grip, dt=.02):
        self.previous_qcmd = self.qcmd.copy()
        self.previous_grip_cmd = self.grip_cmd
        u = np.clip((data.time - self.started + dt) / self.duration, 0, 1)
        blend = u ** 3 * (10 - 15 * u + 6 * u * u)
        if self.mode == 'cart':
            self.reference = self.start + blend * (self.goal - self.start)
            desired = self.solve_ik(data, self.reference)
        elif self.mode == 'home':
            desired = self.qstart + blend * (self.home - self.qstart)
        else:
            desired = self.qcmd.copy()
        velocity = np.clip((desired - self.qcmd) / dt, -.9, .9)
        self.qspeed += np.clip(velocity - self.qspeed, -2.5 * dt, 2.5 * dt)
        delta = self.qspeed * dt
        crossed = delta * (desired - self.qcmd) > 0
        delta[crossed] = np.sign(delta[crossed]) * np.minimum(np.abs(delta[crossed]), np.abs((desired - self.qcmd)[crossed]))
        self.qcmd = np.clip(self.qcmd + delta, self.low, self.high)
        self.grip_cmd += float(np.clip(grip - self.grip_cmd, -230 * dt, 510 * dt))

    def write_ctrl(self, data, fraction=1.):
        if fraction == 1.:
            data.ctrl[self.act] = self.qcmd
            data.ctrl[self.gripper] = self.grip_cmd
        else:
            data.ctrl[self.act] = self.previous_qcmd + fraction * (self.qcmd - self.previous_qcmd)
            data.ctrl[self.gripper] = self.previous_grip_cmd + fraction * (self.grip_cmd - self.previous_grip_cmd)

    def at_home(self, data):
        return (np.max(np.abs(data.qpos[self.qadr] - self.home)) < .015
                and np.max(np.abs(data.qvel[self.dadr])) < .035
                and np.min(data.qpos[self.fingers]) > .035)

    def arrived(self, data, tolerance=.003):
        ep, er = self.pose_error(data, self.goal)
        return (data.time - self.started >= self.duration and np.linalg.norm(ep) < tolerance
                and np.linalg.norm(er) < .025 and np.max(np.abs(data.qvel[self.dadr])) < .06)

