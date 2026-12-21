"""Skid-steer pose controller for the LIMO (four-wheel differential mode).

Only the four wheel velocity servos are actuated; the free base moves through
wheel-ground friction. Same command/update/arrived interface as
``robots.components.diff_drive.DiffDriveBase`` so the task world can treat
Fetch and LIMO bases uniformly.

Skid steering slips laterally while turning, so (v, w) are mapped to wheel
speeds with an ICR expansion factor ``chi`` (standard skid-steer kinematics),
and the yaw rate is closed with feedback from the measured base twist.
"""
import math

import numpy as np

from . import model as M


class LimoDriveBase:
    def __init__(self, mj_model, data, prefix, max_v=.45, max_w=1.4, accel=.8, chi=1.6):
        prefix = prefix if prefix.endswith("_") else prefix + "_"
        self.model, self.prefix = mj_model, prefix
        self.body = mj_model.body(prefix + "base_link").id
        jid = mj_model.joint(prefix + "root").id
        self.qadr, self.dadr = mj_model.jnt_qposadr[jid], mj_model.jnt_dofadr[jid]
        self.act = {k: mj_model.actuator(f"{prefix}wheel_{k}_motor").id for k in M.WHEELS}
        self.max_v, self.max_w, self.accel, self.chi = max_v, max_w, accel, chi
        self.radius, self.track_half = M.WHEEL_RADIUS, M.CONTACT_TRACK / 2
        self.target = self.position(data)
        self.target_yaw = self.yaw(data)
        self.state = "idle"
        self.settle = 0.0
        self._w_int = 0.0
        self._v_cmd = 0.0
        self.pos_tol, self.yaw_tol = .03, .05

    # -- observation -------------------------------------------------------
    def position(self, data):
        return data.qpos[self.qadr:self.qadr + 2].copy()

    def yaw(self, data):
        w, x, y, z = data.qpos[self.qadr + 3:self.qadr + 7]
        return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))

    def tilt(self, data):
        R = data.xmat[self.body].reshape(3, 3)
        return math.acos(max(-1.0, min(1.0, R[2, 2])))

    def twist(self, data):
        """Body-frame forward speed and world yaw rate (free joint qvel is world-frame linear)."""
        vx, vy = data.qvel[self.dadr:self.dadr + 2]
        h = self.yaw(data)
        return math.cos(h) * vx + math.sin(h) * vy, float(data.qvel[self.dadr + 5])

    @staticmethod
    def _wrap(a):
        return (a + math.pi) % (2 * math.pi) - math.pi

    # -- commands ----------------------------------------------------------
    def command(self, target_xy, yaw=None):
        self.target = np.asarray(target_xy, dtype=float)[:2].copy()
        self.target_yaw = None if yaw is None else float(yaw)
        self.state = "turn"
        self.settle = 0.0
        self._w_int = 0.0

    def stop(self, data):
        self.state = "idle"
        self.target = self.position(data)
        for a in self.act.values():
            data.ctrl[a] = 0.0

    def _wheel_speeds(self, data, v, w, dt):
        _, w_meas = self.twist(data)
        self._w_int = max(-.6, min(.6, self._w_int + (w - w_meas) * dt))
        w_eff = w + .8 * (w - w_meas) + 1.5 * self._w_int
        half = self.chi * self.track_half
        left = (v - half * w_eff) / self.radius
        right = (v + half * w_eff) / self.radius
        cap = M.MAX_WHEEL_SPEED
        scale = max(1.0, abs(left) / cap, abs(right) / cap)
        return left / scale, right / scale

    def update(self, data, dt=.02):
        pos, heading = self.position(data), self.yaw(data)
        d = self.target - pos
        dist = float(np.linalg.norm(d))
        to_target = math.atan2(d[1], d[0]) if dist > 1e-4 else heading
        h_err = self._wrap(to_target - heading)
        goal_yaw = heading if self.target_yaw is None else self.target_yaw
        y_err = self._wrap(goal_yaw - heading)
        v = w = 0.0
        if self.state == "turn":
            if dist < self.pos_tol:
                self.state = "align"
            elif abs(h_err) < .06:
                self.settle += dt
                if self.settle > .2:
                    self.state = "drive"
            else:
                self.settle = 0.0
                w = math.copysign(min(self.max_w, 2.0 * abs(h_err)), h_err)
        elif self.state == "drive":
            if dist < self.pos_tol:
                self.state = "align"
            elif abs(h_err) > .35:
                self.state, self.settle = "turn", 0.0
            else:
                v_brake = math.sqrt(2 * self.accel * max(dist - .01, 0.0))
                v_goal = min(self.max_v, v_brake)
                step = self.accel * dt
                self._v_cmd = max(self._v_cmd - step, min(self._v_cmd + step, v_goal))
                v = self._v_cmd * max(0.0, math.cos(h_err))
                w = 2.5 * h_err
        elif self.state == "align":
            self._v_cmd = 0.0
            if abs(y_err) > self.yaw_tol:
                w = math.copysign(min(self.max_w, 2.0 * abs(y_err)), y_err)
            elif dist > self.pos_tol:
                self.state, self.settle = "turn", 0.0
            else:
                self.state = "hold"
        if self.state in ("hold", "idle"):
            self._v_cmd = 0.0
            for a in self.act.values():
                data.ctrl[a] = 0.0
            return
        w = max(-self.max_w, min(self.max_w, w))
        left, right = self._wheel_speeds(data, v, w, dt)
        for k, (_, sy) in M.WHEELS.items():
            data.ctrl[self.act[k]] = left if sy > 0 else right

    def arrived(self, data):
        if self.state not in ("hold", "idle"):
            return False
        v, w = self.twist(data)
        ok_yaw = self.target_yaw is None or abs(self._wrap(self.target_yaw - self.yaw(data))) < self.yaw_tol
        return bool(np.linalg.norm(self.position(data) - self.target) < self.pos_tol + .01
                    and abs(v) < .05 and abs(w) < .1 and ok_yaw)
