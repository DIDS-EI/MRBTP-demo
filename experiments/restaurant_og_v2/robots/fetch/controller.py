"""Fetch 机械臂与可选差速底盘组合；不持有物理钟。"""
import numpy as np
import mujoco

from ..base import ComponentProxy, ShadowController, finite_vector, positive_dt
from ..components.fetch import FetchController as FetchImplementation
from ..components.diff_drive import DiffDriveBase


class FetchController(ShadowController):
    default_dt = .02
    target_methods = {"move": "move", "home": "go_home", "gripper": "set_grip",
                      "navigate": "command"}

    def __init__(self, model, data, prefix, robot_id=None, *, mobile=None):
        prefix = prefix if prefix.endswith("_") else prefix + "_"
        super().__init__(model, data, prefix, robot_id)
        self.impl = FetchImplementation(model, self.shadow, prefix)
        self.impl.data = self.shadow
        has_wheels = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR,
                                     prefix + "wheel_l_motor") >= 0
        if mobile is True and not has_wheels:
            raise ValueError("mobile Fetch 要求原差速底盘执行器")
        self._base_impl = DiffDriveBase(model, self.shadow, prefix) if has_wheels and mobile is not False else None
        owned = list(self.impl.act) + list(self.impl.finger_act)
        if self._base_impl:
            owned += [self._base_impl.wheels[side]["act"] for side in ("l", "r")]
            self.base_controller = ComponentProxy(self, self._base_impl)
        self._set_owned(owned)
        self._phase = 0.
        self._held_ctrl = self.shadow.ctrl[self.owned_indices].copy()
        self._active_channels = set()

    def move(self, data=None, target_xyz=None, speed=.15):
        if target_xyz is None:
            target_xyz, data = data, None
        finite_vector(target_xyz, (3,), "target_xyz")
        positive_dt(speed)
        if data is not None:
            self.sync_observation(type(self.observation)(self.model, data))
        result = self._call_component(self.impl, "move", target_xyz, speed)
        self._active_channels.discard("home")
        self._active_channels.add("arm")
        return result

    def go_home(self, data=None):
        result = self._call_component(self.impl, "go_home", *(() if data is None else (data,)))
        self._active_channels.add("home")
        self._active_channels.discard("arm")
        return result

    def set_grip(self, closed):
        if not isinstance(closed, (bool, np.bool_)):
            raise ValueError("Fetch closed 必须为布尔值")
        self._call_component(self.impl, "set_grip", closed)
        self._active_channels.add("gripper")

    def command(self, target_xy, yaw=0.):
        if self._base_impl is None:
            raise ValueError("固定 Fetch 不提供底盘导航")
        finite_vector(target_xy, (2,), "target_xy")
        if not np.isfinite(yaw):
            raise ValueError("yaw 必须有限")
        self._call_component(self._base_impl, "command", target_xy, yaw)
        self._active_channels.add("base")

    def _update_impl(self, dt):
        if dt >= .02:
            self.impl.update(self.shadow, dt)
            if self._base_impl:
                self._base_impl.update(self.shadow, dt)
            self._held_ctrl = self.shadow.ctrl[self.owned_indices].copy()
            self._phase = 0.
        else:
            if self._phase < 1e-10:
                self.impl.update(self.shadow, .02)
                if self._base_impl:
                    self._base_impl.update(self.shadow, .02)
                self._held_ctrl = self.shadow.ctrl[self.owned_indices].copy()
            self._phase = (self._phase + dt) % .02
            if .02 - self._phase < 1e-10:
                self._phase = 0.
            self.shadow.ctrl[self.owned_indices] = self._held_ctrl

    def _feedback(self):
        c, d = self.impl, self.shadow
        checks = dict(arm=c.arrived(d), home=c.at_home(d),
                      gripper=bool(np.max(np.abs(d.qpos[c.fingers] - c.grip_target)) < .003))
        if self._base_impl:
            checks["base"] = self._base_impl.arrived(d)
        reached = bool(self._active_channels) and all(checks[k] for k in self._active_channels)
        ep, er = c.pose_error(d, c.goal)
        return reached, dict(mode=c.mode, channels=checks,
                            position_error=float(np.linalg.norm(ep)),
                            rotation_error=float(np.linalg.norm(er)))
