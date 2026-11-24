"""Franka/Panda 的 20 ms 轨迹环与物理子步 ctrl 插值。"""
import numpy as np

from ..base import ShadowController, finite_vector, positive_dt
from ..components.panda import PandaController as PandaImplementation


class FrankaController(ShadowController):
    default_dt = .02
    target_methods = {"move": "move", "home": "go_home", "gripper": "set_grip", "hold": "hold"}

    def __init__(self, model, data, prefix=None, robot_id=None, *, robot=None):
        if isinstance(prefix, dict):
            robot, prefix = prefix, prefix["id"] + "_"
        if robot is None:
            if prefix is None:
                raise ValueError("Franka 需要 prefix 或原 task 的 robot 字典")
            robot = {"id": prefix.rstrip("_")}
        prefix = prefix or robot["id"] + "_"
        if prefix.rstrip("_") != robot["id"]:
            raise ValueError("Franka prefix 与原 robot.id 不一致")
        super().__init__(model, data, prefix, robot_id or robot["id"])
        self.impl = PandaImplementation(model, robot)
        self.impl.data = self.shadow
        self.impl.reset(self.shadow)
        self._set_owned([*self.impl.act, self.impl.gripper])
        self.grip_target = float(np.clip(np.mean(self.shadow.qpos[self.impl.fingers]) / .04 * 255., 0., 255.))
        self.impl.grip_cmd = self.grip_target
        self._phase = 0.
        self._active_channels = set()

    def move(self, data=None, target=None, speed=.19):
        if target is None:
            target, data = data, None
        finite_vector(target, (3,), "target")
        positive_dt(speed)
        args = (target, speed) if data is None else (data, target, speed)
        result = self._call_component(self.impl, "move", *args)
        self._active_channels.discard("home")
        self._active_channels.add("arm")
        return result

    def go_home(self, data=None):
        self._call_component(self.impl, "go_home", *(() if data is None else (data,)))
        self._active_channels.discard("arm")
        self._active_channels.add("home")

    def hold(self):
        self._call_component(self.impl, "hold")
        self._active_channels.discard("arm")
        self._active_channels.discard("home")

    def set_grip(self, value):
        if isinstance(value, (bool, np.bool_)) or not np.isfinite(value) or value not in (0., 255.):
            raise ValueError("Franka 夹爪目标只接受 0（闭合）或 255（张开）")
        self.sync_observation()
        self.grip_target = float(value)
        self.target_generation += 1
        self._active_channels.add("gripper")

    def _update_impl(self, dt):
        if dt >= .02:
            self.impl.update(self.shadow, self.grip_target, dt)
            self.impl.write_ctrl(self.shadow)
            self._phase = 0.
        else:
            if self._phase < 1e-10:
                self.impl.update(self.shadow, self.grip_target, .02)
            fraction = min(1., (self._phase + dt) / .02)
            self.impl.write_ctrl(self.shadow, fraction)
            self._phase = (self._phase + dt) % .02
            if .02 - self._phase < 1e-10:
                self._phase = 0.

    def _feedback(self):
        c, d = self.impl, self.shadow
        desired_opening = .04 * self.grip_target / 255.
        checks = dict(arm=bool(c.arrived(d)), home=bool(c.at_home(d)),
                      gripper=bool(np.max(np.abs(d.qpos[c.fingers] - desired_opening)) < .004))
        ep, er = c.pose_error(d, c.goal)
        reached = bool(self._active_channels) and all(checks[k] for k in self._active_channels)
        return reached, dict(mode=c.mode, channels=checks, position_error=float(np.linalg.norm(ep)),
                             rotation_error=float(np.linalg.norm(er)))


PandaController = FrankaController
