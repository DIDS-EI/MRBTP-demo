"""唯一物理时钟与原子 actuator 所有权分发。"""
from collections.abc import Mapping

import mujoco
import numpy as np

from robots.base import positive_dt
from robots.types import ControlCommand, Observation


class ControlWorld:
    def __init__(self, model, data, controllers=()):
        self.model, self.data = model, data
        self.controllers = {}
        self.ownership = {}
        self.physics_steps = 0
        if isinstance(controllers, Mapping):
            controllers = controllers.values()
        for controller in controllers:
            self.register(controller)

    @property
    def observation(self):
        return Observation(self.model, self.data)

    @property
    def sim_time(self):
        return float(self.data.time)

    def register(self, controller):
        rid = controller.robot_id
        if not isinstance(rid, str) or not rid or rid in self.controllers:
            raise ValueError("robot_id 必须非空且不能重复注册")
        if controller.model is not self.model:
            raise ValueError("控制器必须绑定同一 model")
        raw = np.asarray(controller.owned_indices)
        if raw.ndim != 1 or raw.dtype.kind not in "iu" or not len(raw):
            raise ValueError("所有权必须是非空一维整数数组")
        if len(np.unique(raw)) != len(raw) or np.any(raw < 0) or np.any(raw >= self.model.nu):
            raise ValueError("所有权含重复或越界 actuator")
        if any(int(i) in self.ownership for i in raw):
            raise ValueError("机器人 actuator 所有权不能重叠")
        controller.sync_observation(self.observation)
        self.controllers[rid] = controller
        self.ownership.update({int(i): rid for i in raw})
        return controller

    register_controller = register

    def compute(self, dt=None):
        dt = positive_dt(self.model.opt.timestep if dt is None else dt)
        commands = [c.compute_control(self.observation, dt) for c in self.controllers.values()]
        self._validate_batch(commands)
        return commands

    def _validate_batch(self, commands):
        commands = list(commands)
        seen = set()
        validated_commands = []
        for command in commands:
            if not isinstance(command, ControlCommand):
                raise ValueError("batch 只能包含 ControlCommand")
            # 再校验，防止调用者重新打开 NumPy writeable 标记后篡改。
            validated = ControlCommand(command.index, command.value, command.robot_id)
            rid = validated.robot_id
            if rid not in self.controllers or rid in seen:
                raise ValueError("batch 含未注册或重复 robot_id")
            expected = self.controllers[rid].owned_indices
            if not np.array_equal(np.sort(validated.index), np.sort(expected)):
                raise ValueError("每个命令必须完整覆盖且仅覆盖本机所有权")
            if np.any(validated.index >= self.model.nu):
                raise ValueError("控制命令 actuator 越界")
            if any(self.ownership[int(i)] != rid for i in validated.index):
                raise ValueError("命令所有权与注册不一致")
            seen.add(rid)
            validated_commands.append(validated)
        if seen != set(self.controllers):
            raise ValueError("batch 必须包含所有已注册机器人")
        return validated_commands

    def apply(self, commands):
        commands = self._validate_batch(commands)
        ctrl = self.data.ctrl.copy()
        for command in commands:
            ctrl[command.index] = command.value
        # 完整 batch 通过后才一次性写入，不改未归属 actuator。
        self.data.ctrl[:] = ctrl
        return commands

    apply_controls = apply
    compute_controls = compute

    def _physical_dt(self, dt):
        if dt is not None and positive_dt(dt) != float(self.model.opt.timestep):
            raise ValueError("物理 step 的 dt 必须等于 model.opt.timestep，不修改 model")
        return float(self.model.opt.timestep)

    def step(self, dt=None):
        dt = self._physical_dt(dt)
        commands = self.compute(dt)
        self.apply(commands)
        self.integrate(dt)
        return commands

    def integrate(self, dt=None):
        """legacy：旧 world 已经外部写 ctrl 时只推进物理，不计算新接口输出。"""
        self._physical_dt(dt)
        mujoco.mj_step(self.model, self.data)
        mujoco.mj_forward(self.model, self.data)
        self.physics_steps += 1
        for controller in self.controllers.values():
            controller.sync_observation(self.observation)
        return self.observation
