"""R1Pro 双臂/基座位置伺服适配器；保留原仿真时间驱动。"""
import numpy as np

from ..base import ShadowController
from ..components.r1_mobile_controller import R1MobileController


class R1ProController(ShadowController):
    target_methods = {"navigate": "navigate", "turn": "turn_to", "forward": "move_forward",
                      "arm": "arm_target", "gripper": "gripper", "stop": "stop"}

    def __init__(self, model, data, prefix="", robot_id="r1"):
        if prefix != "":
            raise ValueError("原 R1 实现只有无前缀 base_link/servo_* 命名空间；prefix 必须为 ''")
        super().__init__(model, data, prefix, robot_id)
        self.impl = R1MobileController(model, self.shadow)
        self._set_owned(self.impl._owned)
        self._requested = set()

    def navigate(self, path, final_yaw=None, *, timeout=120.):
        result = self._call_component(self.impl, "navigate", path, final_yaw, timeout=timeout)
        self._requested.add("base")
        return result

    def turn_to(self, yaw, *, timeout=30.):
        result = self._call_component(self.impl, "turn_to", yaw, timeout=timeout)
        self._requested.add("base")
        return result

    def move_forward(self, distance, *, timeout=30.):
        result = self._call_component(self.impl, "move_forward", distance, timeout=timeout)
        self._requested.add("base")
        return result

    def arm_target(self, side, world_xyz, rotation, *, timeout=20.):
        result = self._call_component(self.impl, "arm_target", side, world_xyz, rotation, timeout=timeout)
        self._requested.add(side + "_arm")
        return result

    def gripper(self, side, opening, *, timeout=6.):
        result = self._call_component(self.impl, "gripper", side, opening, timeout=timeout)
        self._requested.add(side + "_gripper")
        return result

    def stop(self, *, reason="stopped"):
        result = self._call_component(self.impl, "stop", reason=reason)
        self._requested.clear()
        return result

    def _update_impl(self, dt):
        # 原实现用 shadow.time 的差值，不注入伪时间或重复推进状态。
        self.impl.update()

    def _feedback(self):
        c = self.impl
        details = c.status()
        valid = {}
        for name, entry in details.items():
            if not isinstance(entry, dict):
                continue
            settled = entry.get("state") == "at_target"
            if name == "base":
                settled = settled and entry["position_error"] <= c.POSITION_TOL and entry["yaw_error"] <= c.YAW_TOL
                settled = settled and entry["speed"] <= .008 and entry["yaw_rate"] <= .015
            elif name.endswith("_arm"):
                settled = settled and entry.get("position_error", float("inf")) <= c.ARM_POSITION_TOL
                settled = settled and entry.get("rotation_error", float("inf")) <= c.ARM_ROTATION_TOL
                arm = c._arms[name.removesuffix("_arm")]
                settled = settled and np.max(np.abs(self.shadow.qvel[arm["v"]])) <= .025
            elif name.endswith("_gripper"):
                settled = settled and entry["opening"] is not None and abs(entry["actual_opening"] - entry["opening"]) <= .0005
                grip = c._grips[name.removesuffix("_gripper")]
                settled = settled and np.max(np.abs(self.shadow.qvel[grip["v"]])) < .003
            valid[name] = bool(settled)
        details["channels_reached"] = valid
        return bool(self._requested) and all(valid[k] for k in self._requested), details


R1Controller = R1ProController
