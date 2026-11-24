"""AI2-THOR 语义的厨房符号场景：显式建模禁止 / 联动 / 消费 / 类型兼容四类边。

只做符号（离散）建模，不接 Unity 渲染、不含连续量。对象与状态命名忠实于
AI2-THOR 的能力—状态分离（openable/isOpen、toggleable/isToggled、
sliceable/isSliced、breakable/isBroken、canFillWithLiquid/isFilledWithLiquid），
动作用 ``pre/add/del`` 表达，由 ``core.btp.MABTP`` 规划、真实 ``py_trees`` 执行。
"""
from __future__ import annotations

from examples.edge_coverage.model import Action, Case


def A(name: str, pre: list[str], add: list[str], delete: list[str] = ()) -> Action:
    return Action(name, 0, frozenset(pre), frozenset(add), frozenset(delete))


# --------------------------------------------------------------------------- #
# 对象（AI2-THOR 风格的能力类别）
# --------------------------------------------------------------------------- #
OPENABLE = ("microwave", "toaster", "cabinet")
TOGGLEABLE = ("microwave", "toaster", "coffee_machine")
BREAKABLE = ("microwave", "mug")

HAND = "HandEmpty(agent-0)"


def build_kitchen_actions() -> tuple[Action, ...]:
    acts: list[Action] = []

    # 开合 —— 禁止边：Open 要求 IsSwitchedOff（通电时禁开）
    for x in OPENABLE:
        acts.append(A(f"Open({x})",
                      [f"IsClose({x})", f"IsSwitchedOff({x})", HAND],
                      [f"IsOpen({x})"], [f"IsClose({x})"]))
        acts.append(A(f"Close({x})",
                      [f"IsOpen({x})", HAND],
                      [f"IsClose({x})"], [f"IsOpen({x})"]))

    # 开关 —— 禁止边：ToggleOn 要求 IsIntact（损坏后禁开）
    for x in TOGGLEABLE:
        acts.append(A(f"ToggleOn({x})",
                      [f"IsSwitchedOff({x})", f"IsIntact({x})", HAND],
                      [f"IsToggled({x})"], [f"IsSwitchedOff({x})"]))
        acts.append(A(f"ToggleOff({x})",
                      [f"IsToggled({x})", HAND],
                      [f"IsSwitchedOff({x})"], [f"IsToggled({x})"]))

    # 联动边：一个旋钮动作同时改旋钮 + 灶眼两个对象
    acts.append(A("TurnKnobOn(stove_knob,stove_burner)",
                  ["IsSwitchedOff(stove_knob)", "IsSwitchedOff(stove_burner)", HAND],
                  ["IsToggled(stove_knob)", "IsToggled(stove_burner)"],
                  ["IsSwitchedOff(stove_knob)", "IsSwitchedOff(stove_burner)"]))
    acts.append(A("TurnKnobOff(stove_knob,stove_burner)",
                  ["IsToggled(stove_knob)", "IsToggled(stove_burner)", HAND],
                  ["IsSwitchedOff(stove_knob)", "IsSwitchedOff(stove_burner)"],
                  ["IsToggled(stove_knob)", "IsToggled(stove_burner)"]))

    # 类型兼容边：切片 -> 放入烤面包机（只收切片面包）-> 烤
    acts.append(A("SliceObject(bread)",
                  ["IsUncut(bread)", HAND],
                  ["IsSliced(bread)"], ["IsUncut(bread)"]))
    acts.append(A("PutObject(bread,toaster)",
                  ["IsSliced(bread)", "Compatible(bread,toaster)", "IsClose(toaster)", HAND],
                  ["IsIn(bread,toaster)"]))
    acts.append(A("CookObject(bread)",
                  ["IsIn(bread,toaster)", "IsToggled(toaster)"],
                  ["IsCooked(bread)"]))

    # 消费 + 类型兼容边：冲咖啡只收 mug，且消耗不可恢复的咖啡豆
    acts.append(A("BrewCoffee(coffee_machine,mug)",
                  ["IsToggled(coffee_machine)", "IsEmpty(mug)",
                   "Compatible(mug,coffee_machine)", "Available(coffee_beans)"],
                  ["IsFilledWithLiquid(mug)"],
                  ["Available(coffee_beans)", "IsEmpty(mug)"]))

    # 不可逆：打碎（负例用，无恢复动作）
    acts.append(A("BreakObject(microwave)",
                  ["IsIntact(microwave)"],
                  ["IsBroken(microwave)"], ["IsIntact(microwave)"]))

    return tuple(acts)


# --------------------------------------------------------------------------- #
# 主场景：四类边都在关键路径（目标必须分别触发禁止/联动/消费/兼容）
# --------------------------------------------------------------------------- #
def breakfast_scene() -> Case:
    start = frozenset({
        # 微波炉加热中（通电）：要打开必须先断电 —— 禁止边在关键路径
        "IsClose(microwave)", "IsToggled(microwave)", "IsIntact(microwave)",
        # 面包未切、与烤面包机兼容（类型兼容边）
        "IsUncut(bread)", "Compatible(bread,toaster)",
        "IsClose(toaster)", "IsSwitchedOff(toaster)", "IsIntact(toaster)",
        # 杯子空、与咖啡机兼容；咖啡豆可用（消费边）
        "IsEmpty(mug)", "Compatible(mug,coffee_machine)",
        "IsSwitchedOff(coffee_machine)", "IsIntact(coffee_machine)", "Available(coffee_beans)",
        # 灶具关闭（联动边）
        "IsSwitchedOff(stove_knob)", "IsSwitchedOff(stove_burner)",
        HAND,
    })
    goal = frozenset({
        "IsOpen(microwave)",       # 禁止边：先 ToggleOff 再 Open
        "IsCooked(bread)",         # 类型兼容边：切片 -> 放入 -> 烤
        "IsFilledWithLiquid(mug)", # 消费 + 兼容边：冲咖啡耗咖啡豆、只收 mug
        "IsToggled(stove_burner)", # 联动边：旋钮一个动作点亮灶眼
    })
    return Case("ai2thor_breakfast", build_kitchen_actions(), start, goal,
                "AI2-THOR 语义厨房：禁止（通电禁开/损坏禁启）、联动（旋钮->灶眼）、"
                "消费（咖啡豆耗尽）、类型兼容（切片面包入烤面包机、mug 入咖啡机）")


# --------------------------------------------------------------------------- #
# 负例：禁止边正确拒绝 —— 微波炉已损坏且无恢复动作，ToggleOn 永不可满足
# --------------------------------------------------------------------------- #
def broken_microwave_scene() -> Case:
    start = frozenset({
        "IsBroken(microwave)", "IsClose(microwave)", HAND,
    })
    goal = frozenset({"IsToggled(microwave)"})
    return Case("ai2thor_broken_microwave", build_kitchen_actions(), start, goal,
                "微波炉已损坏、无 IsIntact 且无恢复动作：ToggleOn 前提永不可满足，"
                "MRBTP 应正确判定无解")


def all_scenes() -> tuple[Case, ...]:
    return (breakfast_scene(), broken_microwave_scene())
