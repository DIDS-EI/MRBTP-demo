"""schema.py —— AI2-THOR 早餐场景的意图理解数据领域定义。

对象/状态命名忠实 AI2-THOR 的**能力—状态分离**（openable/toggleable/
sliceable/breakable/canFillWithLiquid），目标谓词只描述**最终状态**（一阶逻辑
WFF，用 ``& | ~ ()`` 连接 ``Pred(arg,...)`` 原子，不指定执行者）。

四类边（显式建模于动作模型 ``ai2thor_model.py``）：

=============================  ================================================
语义类型（semantic_type）      四类边在关键路径的体现
=============================  ================================================
prohibition                  禁止边：Open 需 IsSwitchedOff（通电禁开）、
                             ToggleOn 需 IsIntact（损坏禁启）
coupling                     联动边：TurnKnobOn 一个动作同时改旋钮 + 灶眼
consumption                  消费边：BrewCoffee 消耗不可恢复的咖啡豆
compatibility                类型兼容边：切片面包入烤面包机、mug 入咖啡机
compound                     复合目标：四类边同时出现在关键路径（完整早餐）
negation                     否定约束：目标含 ``~`` 否定文字
=============================  ================================================

本模块复用 ``multi_robot_intent.schema`` 的通用逻辑工具（WFF 解析 / DNF 归一化 /
Domain 白名单校验 / 同步模式派生 / 语言检测），不重复实现。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, FrozenSet, Tuple

# examples 目录入 sys.path，以复用 multi_robot_intent.schema 的通用工具
_EXAMPLES = Path(__file__).resolve().parents[1]
if str(_EXAMPLES) not in sys.path:
    sys.path.insert(0, str(_EXAMPLES))

from multi_robot_intent.schema import (  # noqa: E402
    Domain, LANGS, SYNC_MODES, SYNC_REQUIRED, atoms, derive_sync_mode,
    detect_lang, normalize, parse, to_dnf,
)

# =========================================================================== #
# 语义类型（四类边 + 复合 + 否定，共 6 类）
# =========================================================================== #
SEMANTIC_TYPES = (
    "prohibition",    # 禁止边：通电禁开 / 损坏禁启
    "coupling",       # 联动边：旋钮 -> 灶眼
    "consumption",    # 消费边：咖啡豆一次性耗尽
    "compatibility",  # 类型兼容边：切片面包 / mug
    "compound",       # 复合目标：多边同时
    "negation",       # 否定约束（~）
)

DIFFICULTIES = ("easy", "medium", "hard")


# =========================================================================== #
# 对象（AI2-THOR 能力-状态分离）
# =========================================================================== #
# openable：可开合（IsOpen <-> IsClose）
_OPENABLE = frozenset({"microwave", "toaster", "cabinet"})
# toggleable：可开关电源（IsToggled <-> IsSwitchedOff）。stove_knob/stove_burner
# 用同一对状态谓词，但经 TurnKnobOn/Off 联动（一次动作改两个对象）。
_TOGGLEABLE = frozenset({"microwave", "toaster", "coffee_machine",
                         "stove_knob", "stove_burner"})
# sliceable：可切片（IsSliced <-> IsUncut）
_SLICEABLE = frozenset({"bread"})
# breakable：可打碎（IsIntact <-> IsBroken）。AI2-THOR 中电器/容器大多可碎，
# 且 ToggleOn 的「损坏禁启」禁止边要求 IsIntact，故 toaster/coffee_machine 也在此列。
_BREAKABLE = frozenset({"microwave", "mug", "toaster", "coffee_machine"})
# canFillWithLiquid：可装液体（IsFilledWithLiquid <-> IsEmpty）
_FILLABLE = frozenset({"mug"})
# 可放入设备 / 被加工物（IsIn / IsCooked / Compatible）
_ITEMS = frozenset({"bread", "mug"})
_DEVICES = frozenset({"toaster", "coffee_machine"})
# 一次性资源（Available -> 被消费）
_RESOURCES = frozenset({"coffee_beans"})


# =========================================================================== #
# Domain
# =========================================================================== #
AI2THOR_BREAKFAST = Domain(
    name="ai2thor_breakfast",
    predicates={
        # openable
        "IsOpen": ("openable",),
        "IsClose": ("openable",),
        # toggleable
        "IsToggled": ("toggleable",),
        "IsSwitchedOff": ("toggleable",),
        # sliceable
        "IsSliced": ("sliceable",),
        "IsUncut": ("sliceable",),
        # breakable
        "IsIntact": ("breakable",),
        "IsBroken": ("breakable",),
        # canFillWithLiquid
        "IsFilledWithLiquid": ("fillable",),
        "IsEmpty": ("fillable",),
        # 加工状态
        "IsIn": ("item", "device"),
        "IsCooked": ("item",),
        # 类型兼容 / 资源
        "Compatible": ("item", "device"),
        "Available": ("resource",),
    },
    object_categories={
        "openable": _OPENABLE,
        "toggleable": _TOGGLEABLE,
        "sliceable": _SLICEABLE,
        "breakable": _BREAKABLE,
        "fillable": _FILLABLE,
        "item": _ITEMS,
        "device": _DEVICES,
        "resource": _RESOURCES,
    },
    capabilities=("microwave_op", "bread_op", "coffee_op", "stove_op"),
    action_semantics={
        "microwave_op": "操作微波炉（断电/开门/关门/通电）",
        "bread_op": "准备面包（切片/放入烤面包机/烤制/开关烤面包机）",
        "coffee_op": "冲咖啡（通电咖啡机/萃取）",
        "stove_op": "操作灶台（旋钮-灶眼联动开关）",
    },
)

DOMAIN = AI2THOR_BREAKFAST
