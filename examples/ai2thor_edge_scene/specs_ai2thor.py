"""specs_ai2thor.py —— AI2-THOR 早餐场景的意图理解数据（120 条）。

语义类型是「四类边 + 复合 + 否定」六类（忠实 AI2-THOR 能力-状态分离）：
  * prohibition   —— 禁止边：Open 需 IsSwitchedOff（通电禁开）
  * coupling      —— 联动边：TurnKnobOn 一个动作同时改旋钮 + 灶眼
  * consumption   —— 消费边：BrewCoffee 消耗不可恢复的咖啡豆
  * compatibility —— 类型兼容边：切片面包入烤面包机、mug 入咖啡机
  * compound      —— 复合目标：多边同时在关键路径（完整早餐）
  * negation      —— 否定约束：goal 含 ``~``

团队 2~3 台异构机器人（能力画像见 ``ai2thor_model.ALL_CAPS``）：
微波炉操作员 / 面包师 / 咖啡师 / 灶台操作员。goal 始终是最终状态 WFF，
不指定执行者；分工（assignees）只作 constraints 标注。

每条 goal 都经 ``ai2thor_model`` 动作模型验证可解（默认完整早餐初始状态）。
"""
from __future__ import annotations

import itertools
from typing import List, Sequence

from schema import AI2THOR_BREAKFAST, atoms
from ai2thor_model import ALL_CAPS, default_init, make_team, needed_caps

DOMAIN = AI2THOR_BREAKFAST

# 团队规模轮换（2/3 台），保证「2~3 台异构机器人」均匀覆盖，可显式 size 覆盖。
_SIZE_CYCLE = itertools.cycle([2, 3])


def _rec(instruction, goal, stype, difficulty, profile=None, size=None,
         constraints=None) -> dict:
    return {
        "instruction": instruction, "goal": goal,
        "semantic_type": stype, "difficulty": difficulty,
        "profile": profile, "size": size if size is not None else next(_SIZE_CYCLE),
        "constraints": constraints,
    }


# 完整早餐目标（四类边全在关键路径，9 拍可解）
FULL_BREAKFAST = ("IsOpen(microwave) & IsCooked(bread) & "
                  "IsFilledWithLiquid(mug) & IsToggled(stove_burner)")


RECORDS: List[dict] = [
    # ========================================================================= #
    # 1. prohibition（禁止边，20 条）——打开通电中的微波炉必须先断电
    # ========================================================================= #
    _rec("打开微波炉。", "IsOpen(microwave)", "prohibition", "easy"),
    _rec("Open the microwave.", "IsOpen(microwave)", "prohibition", "easy"),
    _rec("把微波炉的门打开。", "IsOpen(microwave)", "prohibition", "easy"),
    _rec("帮我把微波炉断电。", "IsSwitchedOff(microwave)", "prohibition", "easy"),
    _rec("Turn off the microwave.", "IsSwitchedOff(microwave)", "prohibition", "easy"),
    _rec("把柜子打开。", "IsOpen(cabinet)", "prohibition", "easy"),
    _rec("Open the cabinet.", "IsOpen(cabinet)", "prohibition", "easy"),
    _rec("打开烤面包机的门。", "IsOpen(toaster)", "prohibition", "easy"),

    _rec("打开微波炉，并把柜子也打开。", "IsOpen(microwave) & IsOpen(cabinet)",
         "prohibition", "medium"),
    _rec("Open the microwave and the cabinet.",
         "IsOpen(microwave) & IsOpen(cabinet)", "prohibition", "medium"),
    _rec("给微波炉断电，然后打开它的门。",
         "IsSwitchedOff(microwave) & IsOpen(microwave)", "prohibition", "medium"),
    _rec("打开微波炉和烤面包机的门。", "IsOpen(microwave) & IsOpen(toaster)",
         "prohibition", "medium"),
    _rec("把柜子和烤面包机都打开。", "IsOpen(cabinet) & IsOpen(toaster)",
         "prohibition", "medium"),
    _rec("给微波炉断电，并打开柜子。",
         "IsSwitchedOff(microwave) & IsOpen(cabinet)", "prohibition", "medium"),
    _rec("Turn off the microwave and open the toaster.",
         "IsSwitchedOff(microwave) & IsOpen(toaster)", "prohibition", "medium"),

    _rec("打开微波炉、柜子和烤面包机。",
         "IsOpen(microwave) & IsOpen(cabinet) & IsOpen(toaster)",
         "prohibition", "hard"),
    _rec("给微波炉断电，并打开微波炉和柜子。",
         "IsSwitchedOff(microwave) & IsOpen(microwave) & IsOpen(cabinet)",
         "prohibition", "hard"),
    _rec("Turn off the microwave, then open the microwave and the cabinet.",
         "IsSwitchedOff(microwave) & IsOpen(microwave) & IsOpen(cabinet)",
         "prohibition", "hard"),
    _rec("打开微波炉、柜子和烤面包机，并给微波炉断电。",
         "IsOpen(microwave) & IsOpen(cabinet) & IsOpen(toaster) & IsSwitchedOff(microwave)",
         "prohibition", "hard"),
    _rec("Open the microwave, cabinet, and toaster.",
         "IsOpen(microwave) & IsOpen(cabinet) & IsOpen(toaster)",
         "prohibition", "hard"),

    # ========================================================================= #
    # 2. coupling（联动边，20 条）——旋钮一个动作同时点亮灶眼
    # ========================================================================= #
    _rec("打开灶台。", "IsToggled(stove_burner)", "coupling", "easy"),
    _rec("Turn on the stove burner.", "IsToggled(stove_burner)", "coupling", "easy"),
    _rec("把灶眼打开。", "IsToggled(stove_burner)", "coupling", "easy"),
    _rec("打开灶台旋钮。", "IsToggled(stove_knob)", "coupling", "easy"),
    _rec("Turn on the stove knob.", "IsToggled(stove_knob)", "coupling", "easy"),
    _rec("把炉子打开。", "IsToggled(stove_burner)", "coupling", "easy"),
    _rec("点亮灶眼。", "IsToggled(stove_burner)", "coupling", "easy"),
    _rec("Turn the stove knob on.", "IsToggled(stove_knob)", "coupling", "easy"),

    _rec("打开灶台，并把柜子打开。", "IsToggled(stove_burner) & IsOpen(cabinet)",
         "coupling", "medium"),
    _rec("Turn on the stove and open the cabinet.",
         "IsToggled(stove_burner) & IsOpen(cabinet)", "coupling", "medium"),
    _rec("点亮灶眼，并给微波炉断电。",
         "IsToggled(stove_burner) & IsSwitchedOff(microwave)", "coupling", "medium"),
    _rec("打开灶台旋钮和灶眼。", "IsToggled(stove_knob) & IsToggled(stove_burner)",
         "coupling", "medium"),
    _rec("打开灶台，并打开烤面包机。", "IsToggled(stove_burner) & IsOpen(toaster)",
         "coupling", "medium"),
    _rec("点亮灶眼，并打开柜子。", "IsToggled(stove_burner) & IsOpen(cabinet)",
         "coupling", "medium"),
    _rec("Turn on the stove and turn off the microwave.",
         "IsToggled(stove_burner) & IsSwitchedOff(microwave)", "coupling", "medium"),

    _rec("打开灶台、柜子和烤面包机。",
         "IsToggled(stove_burner) & IsOpen(cabinet) & IsOpen(toaster)",
         "coupling", "hard"),
    _rec("点亮灶眼，打开微波炉和柜子。",
         "IsToggled(stove_burner) & IsOpen(microwave) & IsOpen(cabinet)",
         "coupling", "hard"),
    _rec("打开灶台，并给微波炉断电、打开柜子。",
         "IsToggled(stove_burner) & IsSwitchedOff(microwave) & IsOpen(cabinet)",
         "coupling", "hard"),
    _rec("Turn on the stove, open the microwave and the cabinet.",
         "IsToggled(stove_burner) & IsOpen(microwave) & IsOpen(cabinet)",
         "coupling", "hard"),
    _rec("打开灶台旋钮和灶眼，并打开柜子。",
         "IsToggled(stove_knob) & IsToggled(stove_burner) & IsOpen(cabinet)",
         "coupling", "hard"),

    # ========================================================================= #
    # 3. consumption（消费边，20 条）——冲咖啡耗尽不可恢复的咖啡豆
    # ========================================================================= #
    _rec("帮我冲一杯咖啡。", "IsFilledWithLiquid(mug)", "consumption", "easy"),
    _rec("Brew a cup of coffee.", "IsFilledWithLiquid(mug)", "consumption", "easy"),
    _rec("把杯子装满咖啡。", "IsFilledWithLiquid(mug)", "consumption", "easy"),
    _rec("给咖啡机通电。", "IsToggled(coffee_machine)", "consumption", "easy"),
    _rec("Turn on the coffee machine.", "IsToggled(coffee_machine)", "consumption", "easy"),
    _rec("冲咖啡。", "IsFilledWithLiquid(mug)", "consumption", "easy"),
    _rec("Make coffee in the mug.", "IsFilledWithLiquid(mug)", "consumption", "easy"),
    _rec("用咖啡机冲杯咖啡。", "IsFilledWithLiquid(mug)", "consumption", "easy"),

    _rec("冲咖啡，并把柜子打开。", "IsFilledWithLiquid(mug) & IsOpen(cabinet)",
         "consumption", "medium"),
    _rec("Brew coffee and open the cabinet.",
         "IsFilledWithLiquid(mug) & IsOpen(cabinet)", "consumption", "medium"),
    _rec("冲咖啡，并给微波炉断电。",
         "IsFilledWithLiquid(mug) & IsSwitchedOff(microwave)", "consumption", "medium"),
    _rec("冲咖啡，并打开烤面包机。", "IsFilledWithLiquid(mug) & IsOpen(toaster)",
         "consumption", "medium"),
    _rec("给咖啡机通电并冲咖啡。",
         "IsToggled(coffee_machine) & IsFilledWithLiquid(mug)", "consumption", "medium"),
    _rec("冲咖啡，并点亮灶眼。", "IsFilledWithLiquid(mug) & IsToggled(stove_burner)",
         "consumption", "medium"),
    _rec("Brew coffee and turn off the microwave.",
         "IsFilledWithLiquid(mug) & IsSwitchedOff(microwave)", "consumption", "medium"),

    _rec("冲咖啡，打开柜子和烤面包机。",
         "IsFilledWithLiquid(mug) & IsOpen(cabinet) & IsOpen(toaster)",
         "consumption", "hard"),
    _rec("冲咖啡，打开微波炉和柜子。",
         "IsFilledWithLiquid(mug) & IsOpen(microwave) & IsOpen(cabinet)",
         "consumption", "hard"),
    _rec("冲咖啡，点亮灶眼，并打开柜子。",
         "IsFilledWithLiquid(mug) & IsToggled(stove_burner) & IsOpen(cabinet)",
         "consumption", "hard"),
    _rec("Brew coffee, open the microwave, and turn on the stove.",
         "IsFilledWithLiquid(mug) & IsOpen(microwave) & IsToggled(stove_burner)",
         "consumption", "hard"),
    _rec("冲咖啡，打开微波炉和烤面包机，并点亮灶眼。",
         "IsFilledWithLiquid(mug) & IsOpen(microwave) & IsOpen(toaster) & IsToggled(stove_burner)",
         "consumption", "hard"),

    # ========================================================================= #
    # 4. compatibility（类型兼容边，20 条）——切片面包才能入烤面包机
    # ========================================================================= #
    _rec("帮我烤面包。", "IsCooked(bread)", "compatibility", "easy"),
    _rec("Toast the bread.", "IsCooked(bread)", "compatibility", "easy"),
    _rec("把面包切片。", "IsSliced(bread)", "compatibility", "easy"),
    _rec("Slice the bread.", "IsSliced(bread)", "compatibility", "easy"),
    _rec("把面包放进烤面包机。", "IsIn(bread,toaster)", "compatibility", "easy"),
    _rec("把面包烤一下。", "IsCooked(bread)", "compatibility", "easy"),
    _rec("烤片面包。", "IsCooked(bread)", "compatibility", "easy"),
    _rec("Put the bread into the toaster.", "IsIn(bread,toaster)", "compatibility", "easy"),

    _rec("烤面包，并把柜子打开。", "IsCooked(bread) & IsOpen(cabinet)",
         "compatibility", "medium"),
    _rec("Toast the bread and open the cabinet.",
         "IsCooked(bread) & IsOpen(cabinet)", "compatibility", "medium"),
    _rec("烤面包，并给微波炉断电。",
         "IsCooked(bread) & IsSwitchedOff(microwave)", "compatibility", "medium"),
    _rec("烤面包，并点亮灶眼。", "IsCooked(bread) & IsToggled(stove_burner)",
         "compatibility", "medium"),
    _rec("把面包切片并烤熟。", "IsSliced(bread) & IsCooked(bread)",
         "compatibility", "medium"),
    _rec("烤面包，并打开微波炉。", "IsCooked(bread) & IsOpen(microwave)",
         "compatibility", "medium"),
    _rec("Slice and toast the bread.", "IsSliced(bread) & IsCooked(bread)",
         "compatibility", "medium"),

    _rec("烤面包，打开柜子和微波炉。",
         "IsCooked(bread) & IsOpen(cabinet) & IsOpen(microwave)",
         "compatibility", "hard"),
    _rec("烤面包，点亮灶眼，并打开柜子。",
         "IsCooked(bread) & IsToggled(stove_burner) & IsOpen(cabinet)",
         "compatibility", "hard"),
    _rec("把面包切片、烤熟，并冲咖啡。",
         "IsSliced(bread) & IsCooked(bread) & IsFilledWithLiquid(mug)",
         "compatibility", "hard"),
    _rec("Toast the bread, open the microwave, and turn on the stove.",
         "IsCooked(bread) & IsOpen(microwave) & IsToggled(stove_burner)",
         "compatibility", "hard"),
    _rec("烤面包，打开微波炉和柜子，并点亮灶眼。",
         "IsCooked(bread) & IsOpen(microwave) & IsOpen(cabinet) & IsToggled(stove_burner)",
         "compatibility", "hard"),

    # ========================================================================= #
    # 5. compound（复合目标，20 条）——多边同时在关键路径
    # ========================================================================= #
    _rec("打开微波炉，并烤面包。", "IsOpen(microwave) & IsCooked(bread)",
         "compound", "easy"),
    _rec("烤面包，并冲咖啡。", "IsCooked(bread) & IsFilledWithLiquid(mug)",
         "compound", "easy"),
    _rec("冲咖啡，并打开灶台。", "IsFilledWithLiquid(mug) & IsToggled(stove_burner)",
         "compound", "easy"),
    _rec("打开微波炉，并点亮灶眼。", "IsOpen(microwave) & IsToggled(stove_burner)",
         "compound", "easy"),
    _rec("烤面包，并打开灶台。", "IsCooked(bread) & IsToggled(stove_burner)",
         "compound", "easy"),
    _rec("Open the microwave and toast the bread.",
         "IsOpen(microwave) & IsCooked(bread)", "compound", "easy"),
    _rec("冲咖啡，并打开微波炉。", "IsFilledWithLiquid(mug) & IsOpen(microwave)",
         "compound", "easy"),

    _rec("打开微波炉，烤面包，并冲咖啡。",
         "IsOpen(microwave) & IsCooked(bread) & IsFilledWithLiquid(mug)",
         "compound", "medium"),
    _rec("烤面包，冲咖啡，并点亮灶眼。",
         "IsCooked(bread) & IsFilledWithLiquid(mug) & IsToggled(stove_burner)",
         "compound", "medium"),
    _rec("打开微波炉，烤面包，并点亮灶眼。",
         "IsOpen(microwave) & IsCooked(bread) & IsToggled(stove_burner)",
         "compound", "medium"),
    _rec("打开微波炉，冲咖啡，并点亮灶眼。",
         "IsOpen(microwave) & IsFilledWithLiquid(mug) & IsToggled(stove_burner)",
         "compound", "medium"),
    _rec("Open the microwave, toast the bread, and turn on the stove.",
         "IsOpen(microwave) & IsCooked(bread) & IsToggled(stove_burner)",
         "compound", "medium"),
    _rec("烤面包，打开微波炉，并冲咖啡。",
         "IsCooked(bread) & IsOpen(microwave) & IsFilledWithLiquid(mug)",
         "compound", "medium"),
    _rec("冲咖啡，打开微波炉，并打开柜子。",
         "IsFilledWithLiquid(mug) & IsOpen(microwave) & IsOpen(cabinet)",
         "compound", "medium"),

    _rec("准备早餐：打开微波炉、烤面包、冲咖啡、开灶。", FULL_BREAKFAST,
         "compound", "hard"),
    _rec("把微波炉打开，烤好面包，冲好咖啡，并点亮灶眼。", FULL_BREAKFAST,
         "compound", "hard"),
    _rec("Prepare breakfast: open the microwave, toast the bread, brew coffee, "
         "and turn on the stove.", FULL_BREAKFAST, "compound", "hard"),
    _rec("打开微波炉、烤面包、冲咖啡、开灶，一步都不能少。", FULL_BREAKFAST,
         "compound", "hard"),
    _rec("完成完整早餐：开微波炉、烤面包、冲咖啡、开灶。", FULL_BREAKFAST,
         "compound", "hard"),
    _rec("Microwave open, bread toasted, coffee brewed, and stove on.",
         FULL_BREAKFAST, "compound", "hard"),

    # ========================================================================= #
    # 6. negation（否定约束，20 条）——做某事但保持另一状态不变
    # ========================================================================= #
    _rec("烤面包，但不要打开灶台。", "IsCooked(bread) & ~IsToggled(stove_burner)",
         "negation", "easy"),
    _rec("打开微波炉，但不要开灶。", "IsOpen(microwave) & ~IsToggled(stove_burner)",
         "negation", "easy"),
    _rec("冲咖啡，但不要打开微波炉。", "IsFilledWithLiquid(mug) & ~IsOpen(microwave)",
         "negation", "easy"),
    _rec("烤面包，但不要冲咖啡。", "IsCooked(bread) & ~IsFilledWithLiquid(mug)",
         "negation", "easy"),
    _rec("Toast the bread, but don't turn on the stove.",
         "IsCooked(bread) & ~IsToggled(stove_burner)", "negation", "easy"),
    _rec("打开柜子，但不要打开微波炉。", "IsOpen(cabinet) & ~IsOpen(microwave)",
         "negation", "easy"),
    _rec("冲咖啡，但不要开灶。", "IsFilledWithLiquid(mug) & ~IsToggled(stove_burner)",
         "negation", "easy"),
    _rec("点亮灶眼，但不要打开微波炉。", "IsToggled(stove_burner) & ~IsOpen(microwave)",
         "negation", "easy"),

    _rec("烤面包并打开微波炉，但不要开灶。",
         "IsCooked(bread) & IsOpen(microwave) & ~IsToggled(stove_burner)",
         "negation", "medium"),
    _rec("烤面包并冲咖啡，但不要开灶。",
         "IsCooked(bread) & IsFilledWithLiquid(mug) & ~IsToggled(stove_burner)",
         "negation", "medium"),
    _rec("打开微波炉并点亮灶眼，但不要冲咖啡。",
         "IsOpen(microwave) & IsToggled(stove_burner) & ~IsFilledWithLiquid(mug)",
         "negation", "medium"),
    _rec("烤面包，但不要开灶和打开微波炉。",
         "IsCooked(bread) & ~IsToggled(stove_burner) & ~IsOpen(microwave)",
         "negation", "medium"),
    _rec("冲咖啡并打开柜子，但不要开灶。",
         "IsFilledWithLiquid(mug) & IsOpen(cabinet) & ~IsToggled(stove_burner)",
         "negation", "medium"),
    _rec("Toast the bread and open the microwave, but don't turn on the stove.",
         "IsCooked(bread) & IsOpen(microwave) & ~IsToggled(stove_burner)",
         "negation", "medium"),
    _rec("打开微波炉和柜子，但不要开灶。",
         "IsOpen(microwave) & IsOpen(cabinet) & ~IsToggled(stove_burner)",
         "negation", "medium"),

    _rec("烤面包、打开微波炉，但不要开灶和冲咖啡。",
         "IsCooked(bread) & IsOpen(microwave) & ~IsToggled(stove_burner) & ~IsFilledWithLiquid(mug)",
         "negation", "hard"),
    _rec("准备早餐但不要冲咖啡：打开微波炉、烤面包、开灶。",
         "IsOpen(microwave) & IsCooked(bread) & IsToggled(stove_burner) & ~IsFilledWithLiquid(mug)",
         "negation", "hard"),
    _rec("烤面包并冲咖啡，但不要打开微波炉和开灶。",
         "IsCooked(bread) & IsFilledWithLiquid(mug) & ~IsOpen(microwave) & ~IsToggled(stove_burner)",
         "negation", "hard"),
    _rec("打开微波炉、烤面包、开灶，但不要冲咖啡。",
         "IsOpen(microwave) & IsCooked(bread) & IsToggled(stove_burner) & ~IsFilledWithLiquid(mug)",
         "negation", "hard"),
    _rec("Toast the bread, open the microwave, and turn on the stove, but don't brew coffee.",
         "IsCooked(bread) & IsOpen(microwave) & IsToggled(stove_burner) & ~IsFilledWithLiquid(mug)",
         "negation", "hard"),
]
