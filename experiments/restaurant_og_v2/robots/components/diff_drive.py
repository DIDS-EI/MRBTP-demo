import math
import numpy as np

class DiffDriveBase:
    """Two-wheel differential drivetrain; wheel angular velocity is the only
    physical actuation, and the base planar DOFs (nav_x/nav_y/nav_yaw) carry no
    direct servo. MuJoCo integrates base motion from elliptic wheel-ground
    friction, so heading and speed follow the standard unicycle kinematics.

    Control is a turn-drive-turn pose controller: rotate in place to face the
    target, drive forward with a trapezoidal speed profile, then rotate to the
    final heading. Wheel angle targets are integrated each cycle and written to
    stiff position actuators on the wheel hinges.
    """
    def __init__(self, model, data, prefix):
        self.model, self.prefix = model, prefix
        self.body = model.body(prefix + 'base_link').id
        self.nav_dof = np.array([model.jnt_dofadr[model.joint(prefix + n).id] for n in ('nav_x', 'nav_y', 'nav_yaw')])
        self.wheels = {}
        for side in ('l', 'r'):
            jid = model.joint(prefix + 'wheel_' + side + '_joint').id
            self.wheels[side] = {'dof': model.jnt_dofadr[jid],
                                 'act': model.actuator(prefix + 'wheel_' + side + '_motor').id}
        self.track_half = .18
        self.radius = .075
        self.max_v = .20
        self.accel = .5
        self.max_w = .5
        self.theta = {'l': 0., 'r': 0.}
        self.nav_yaw_qadr = model.jnt_qposadr[model.joint(prefix + 'nav_yaw').id]
        R = data.xmat[self.body].reshape(3, 3)
        self.home_heading = math.atan2(R[1, 0], R[0, 0])
        self.target = data.xpos[self.body, :2].copy()
        self.target_yaw = self.home_heading
        self.state = 'align'
        self.settle = 0.

    def forward_yaw(self, data):
        # Continuous heading: the nav_yaw hinge angle (range ±3π) plus the fixed
        # base quaternion heading. Avoids the ±π wrap discontinuity of atan2.
        return self.home_heading + float(data.qpos[self.nav_yaw_qadr])

    @staticmethod
    def _wrap(a):
        return (a + math.pi) % (2 * math.pi) - math.pi

    def command(self, target_xy, yaw=0.):
        self.target = np.asarray(target_xy, dtype=float)[:2].copy()
        # yaw=0 keeps the base at its construction heading (the nav_yaw hinge
        # home), matching the previous fixed-hinge convention.
        self.target_yaw = self.home_heading + float(yaw)
        self.state = 'turn'
        self.settle = 0.

    def update(self, data, dt=.02):
        pos = data.xpos[self.body, :2]
        heading = self.forward_yaw(data)
        yaw_rate = float(data.qvel[self.nav_dof[2]])
        d = self.target - pos
        dist = float(np.linalg.norm(d))
        to_target = math.atan2(d[1], d[0]) if dist > 1e-4 else heading
        h_err = self._wrap(to_target - heading)
        y_err = self._wrap(self.target_yaw - heading)
        if self.state == 'turn':
            if dist < .04:
                self.state = 'align'
                v = 0.; w = 0.
            elif abs(h_err) < .05 and abs(yaw_rate) < .06:
                self.settle += dt
                v = 0.; w = 0.
                if self.settle > .4:
                    self.state = 'drive'
            else:
                self.settle = 0.
                v = 0.
                w = math.copysign(min(self.max_w, abs(h_err) * 1.5), h_err)
        elif self.state == 'drive':
            if dist < .04:
                self.state = 'align'
                v = 0.; w = 0.
            elif abs(h_err) > .25:
                # Heading drifted far off the line: stop and re-turn in place.
                self.state = 'turn'
                self.settle = 0.
                v = 0.; w = 0.
            else:
                brake = self.max_v ** 2 / (2. * self.accel)
                v = self.max_v if dist >= brake else math.sqrt(2. * self.accel * dist)
                # Gentle proportional steering counters the slow drift without
                # exceeding the outer wheel's traction (no slip).
                w = .5 * h_err
        else:  # align
            forward = math.cos(heading) * d[0] + math.sin(heading) * d[1]
            if abs(y_err) > .04:
                v = 0.
                w = math.copysign(min(self.max_w, abs(y_err) * 1.5), y_err)
            elif dist > .025:
                sign = 1. if forward >= 0. else -1.
                v = sign * min(.15, .9 * dist)
                w = 1.5 * y_err
            else:
                v = 0.
                w = 0.
        w = max(-self.max_w, min(self.max_w, w))
        wl = (v - self.track_half * w) / self.radius
        wr = (v + self.track_half * w) / self.radius
        # Velocity servos: torque proportional to the wheel angular-velocity error.
        kv = 1.6
        data.ctrl[self.wheels['l']['act']] = kv * (wl - data.qvel[self.wheels['l']['dof']])
        data.ctrl[self.wheels['r']['act']] = kv * (wr - data.qvel[self.wheels['r']['dof']])

    def position(self, data):
        return data.xpos[self.body, :2].copy()

    def arrived(self, data):
        pos = self.position(data)
        vel = data.qvel[self.nav_dof[:2]]
        return bool(np.linalg.norm(pos - self.target) < .025 and np.linalg.norm(vel) < .08
                    and abs(self._wrap(self.target_yaw - self.forward_yaw(data))) < .04)
