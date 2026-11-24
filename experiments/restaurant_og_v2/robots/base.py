"""统一机器人协议与完整 MuJoCo shadow 隔离。"""
from abc import ABC, abstractmethod
from functools import wraps
import inspect

import mujoco
import numpy as np

from .types import ControlCommand, Feedback, Observation, RobotTarget


def finite_vector(value, shape, name):
    array = np.asarray(value, dtype=float)
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(f"{name} 必须是有限的 {shape} 数组")
    return array


def positive_dt(value):
    value = float(value)
    if not np.isfinite(value) or value <= 0:
        raise ValueError("dt 必须是有限正数")
    return value


class RobotController(ABC):
    @abstractmethod
    def set_target(self, target: RobotTarget):
        pass

    @abstractmethod
    def compute_control(self, observation: Observation, dt=None) -> ControlCommand:
        pass

    @property
    @abstractmethod
    def status(self) -> Feedback:
        pass


class ComponentProxy:
    """旧 runner 的 c.gait/c.base_controller 命令也必须先同步观测。"""
    def __init__(self, adapter, component):
        object.__setattr__(self, "_adapter", adapter)
        object.__setattr__(self, "_component", component)

    def __getattr__(self, name):
        self._adapter.sync_observation()
        value = getattr(self._component, name)
        if not callable(value):
            return value

        @wraps(value)
        def call(*args, **kwargs):
            return self._adapter._call_component(self._component, name, *args, **kwargs)
        return call

    def __setattr__(self, name, value):
        self._adapter.sync_observation()
        setattr(self._component, name, value)


class ShadowController(RobotController):
    default_dt = .002
    command_methods = frozenset({"command", "move", "go_home", "hold", "reset", "set_grip",
        "navigate", "turn_to", "move_forward", "arm_target", "set_arm_joints",
        "hold_arm", "gripper", "stop"})
    target_methods = {}

    def __init__(self, model, data, prefix, robot_id=None):
        self.model = model
        self.prefix = prefix
        self.robot_id = robot_id or prefix.rstrip("_")
        if not self.robot_id:
            raise ValueError("robot_id 必须非空")
        self.observation = Observation(model, data)
        self.shadow = mujoco.MjData(model)
        self.generation = 0
        self.target_generation = 0
        self.sync_observation()

    @property
    def data(self):
        return self.shadow

    @property
    def owned(self):
        return self.owned_indices

    def _set_owned(self, indices):
        index = np.asarray(indices, dtype=np.int64).copy()
        if index.ndim != 1 or not len(index) or len(np.unique(index)) != len(index):
            raise ValueError("机器人所有权必须是非空一维唯一索引")
        if np.any(index < 0) or np.any(index >= self.model.nu):
            raise ValueError("机器人所有权超出 actuator 范围")
        index.flags.writeable = False
        self.owned_indices = index

    def sync_observation(self, observation=None):
        observation = self.observation if observation is None else observation
        if not isinstance(observation, Observation) or observation.model is not self.model:
            raise ValueError("观测模型必须与控制器完全一致")
        if observation.data is self.shadow:
            return self.shadow
        mujoco.mj_copyData(self.shadow, self.model, observation.data)
        self.observation = observation
        return self.shadow

    sync = sync_observation

    def _call_component(self, component, name, *args, **kwargs):
        self.sync_observation()
        method = getattr(component, name)
        params = list(inspect.signature(method).parameters)
        args = list(args)
        if params and params[0] == "data":
            if args and isinstance(args[0], Observation):
                self.sync_observation(args.pop(0))
            elif args and isinstance(args[0], mujoco.MjData):
                self.sync_observation(Observation(self.model, args.pop(0)))
            if "data" in kwargs:
                self.sync_observation(Observation(self.model, kwargs.pop("data")))
            args.insert(0, self.shadow)
        result = method(*args, **kwargs)
        if name in self.command_methods:
            self.target_generation += 1
        return result

    def __getattr__(self, name):
        impl = self.__dict__.get("impl")
        if impl is None:
            raise AttributeError(name)
        self.sync_observation()
        value = getattr(impl, name)
        if not callable(value):
            return value

        @wraps(value)
        def call(*args, **kwargs):
            return self._call_component(impl, name, *args, **kwargs)
        return call

    def set_target(self, target):
        if not isinstance(target, RobotTarget):
            raise ValueError("set_target 要求 RobotTarget")
        if target.kind not in self.target_methods:
            raise ValueError(f"{type(self).__name__} 不支持目标 {target.kind}")
        self.sync_observation()
        method = getattr(self, self.target_methods[target.kind])
        try:
            inspect.signature(method).bind(**target.payload)
        except TypeError as error:
            raise ValueError(f"目标 {target.kind} 的 payload 与本机 API 不匹配") from error
        return method(**target.payload)

    def compute_control(self, observation, dt=None):
        dt = positive_dt(self.default_dt if dt is None else dt)
        self.sync_observation(observation)
        self._update_impl(dt)
        command = ControlCommand(self.owned_indices, self.shadow.ctrl[self.owned_indices], self.robot_id)
        self.generation += 1
        return command

    @abstractmethod
    def _update_impl(self, dt):
        pass

    def _feedback(self):
        return False, {}

    @property
    def status(self):
        self.sync_observation()
        reached, details = self._feedback()
        # 初始保持姿态不等价于完成用户命令。
        reached = bool(reached and self.target_generation > 0)
        failed = any(isinstance(v, dict) and v.get("state") in ("timeout", "ik_failed")
                     for v in details.values())
        state = "failed" if failed else ("reached" if reached else
                ("active" if self.target_generation else "idle"))
        return Feedback(self.robot_id, self.generation, self.target_generation,
                        float(self.shadow.time), state, reached, details)
