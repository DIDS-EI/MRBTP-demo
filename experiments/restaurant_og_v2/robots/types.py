"""机器人接口的数据契约；观测只读，控制输出使用独立数组。"""
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class RobotTarget:
    kind: str
    payload: dict

    def __post_init__(self):
        if not isinstance(self.kind, str) or not self.kind:
            raise ValueError("target.kind 必须是非空字符串")
        if not isinstance(self.payload, dict):
            raise ValueError("target.payload 必须是字典")


@dataclass(frozen=True)
class Observation:
    model: Any
    data: Any


@dataclass(frozen=True)
class ControlCommand:
    index: np.ndarray
    value: np.ndarray
    robot_id: str

    def __post_init__(self):
        index = np.asarray(self.index)
        value = np.asarray(self.value, dtype=float)
        if index.ndim != 1 or index.dtype.kind not in "iu" or value.ndim != 1:
            raise ValueError("控制索引必须是一维整数，value 必须是一维数组")
        if len(index) != len(value) or len(index) == 0:
            raise ValueError("控制索引和值必须等长且非空")
        if np.any(index < 0) or np.any(index > np.iinfo(np.int64).max) or len(np.unique(index)) != len(index):
            raise ValueError("控制索引不能为负或重复")
        if not np.isfinite(value).all():
            raise ValueError("控制值必须全部有限")
        if not isinstance(self.robot_id, str) or not self.robot_id:
            raise ValueError("robot_id 必须是非空字符串")
        index = index.astype(np.int64, copy=True)
        value = value.copy()
        index.flags.writeable = value.flags.writeable = False
        object.__setattr__(self, "index", index)
        object.__setattr__(self, "value", value)

    @property
    def indices(self):
        return self.index

    @property
    def values(self):
        return self.value


@dataclass(frozen=True)
class Feedback:
    robot_id: str
    generation: int
    target_generation: int
    time: float
    state: str
    reached: bool
    details: dict = field(default_factory=dict)

    def as_dict(self):
        return dict(self.details, robot_id=self.robot_id, generation=self.generation,
                    target_generation=self.target_generation, time=self.time,
                    state=self.state, reached=self.reached)

    def __call__(self):
        # 兼容旧 runner 的 c.status()，但每次属性访问仍重新读取实际观测。
        return self.as_dict()

    def __getitem__(self, key):
        return self.as_dict()[key]

    def get(self, key, default=None):
        return self.as_dict().get(key, default)
