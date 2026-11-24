"""Spot 完整臂狗与原餐厅折叠臂慢爬模式；固定原 spot_ 命名空间。"""
import mujoco
import numpy as np

from ..base import ComponentProxy, ShadowController
from ..components.legged import LeggedController
from ..components.spot_mobile_controller import SpotMobileController


class SpotController(ShadowController):
    target_methods = {"navigate": "navigate", "turn": "turn_to", "forward": "move_forward",
                      "arm": "arm_target", "gripper": "gripper", "joints": "set_arm_joints",
                      "hold_arm": "hold_arm", "command": "command"}

    def __init__(self, model, data, prefix="spot_", robot_id=None, *, terrain=None, mode="auto"):
        if prefix != "spot_":
            raise ValueError("原 Spot 实现只支持固定 prefix='spot_'")
        if mode not in ("auto", "full", "legged"):
            raise ValueError("Spot mode 必须为 auto/full/legged")
        super().__init__(model, data, prefix, robot_id)
        has_tcp = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "spot_gripper_tcp") >= 0
        self.full_arm = mode == "full" or (mode == "auto" and has_tcp)
        if self.full_arm and not has_tcp:
            raise ValueError("完整 Spot 要求原 spot_gripper_tcp；控制器不建景")
        if self.full_arm:
            self.impl = SpotMobileController(model, self.shadow)
            self.impl.gait.terrain = terrain
            self.gait = ComponentProxy(self, self.impl.gait)
            self._set_owned([*self.impl.gait.aids, *self.impl.aids, self.impl.gaid])
        else:
            self.impl = LeggedController(model, self.shadow, prefix, "spot", terrain)
            self.impl.data = self.shadow
            self.gait = ComponentProxy(self, self.impl)
            self._set_owned([*self.impl.aids, *self.impl.arm_aids])

    def _full_call(self, name, *args, **kwargs):
        if not self.full_arm:
            raise ValueError(f"餐厅折叠臂模式不提供 {name}，需使用带 TCP 的完整 Spot 场景")
        return self._call_component(self.impl, name, *args, **kwargs)

    def command(self, target_xy, yaw=0.):
        if self.full_arm:
            return self.navigate([target_xy], final_yaw=yaw)
        return self._call_component(self.impl, "command", target_xy, yaw)

    def navigate(self, path, final_yaw=None):
        return self._full_call("navigate", path, final_yaw)

    def turn_to(self, yaw):
        return self._full_call("turn_to", yaw)

    def move_forward(self, distance):
        return self._full_call("move_forward", distance)

    def arm_target(self, world_xyz, rotation):
        return self._full_call("arm_target", world_xyz, rotation)

    def set_arm_joints(self, values):
        return self._full_call("set_arm_joints", values)

    def hold_arm(self):
        return self._full_call("hold_arm")

    def gripper(self, angle):
        return self._full_call("gripper", angle)

    def _update_impl(self, dt):
        if self.full_arm:
            self.impl.update(dt)
        else:
            self.impl.update(self.shadow, dt)

    def _feedback(self):
        if not self.full_arm:
            return self.impl.at_target(self.shadow), self.impl.state(self.shadow)
        c = self.impl
        details = dict(component=c.component, mode="full", navigation_mode=c.nav_mode,
                       gait=c.gait.state(self.shadow),
                       arm_position_error=float(np.linalg.norm(c.target_xyz - self.shadow.site_xpos[c.site])),
                       gripper_angle=float(self.shadow.qpos[c.gqid]))
        return c.at_target("all"), details
