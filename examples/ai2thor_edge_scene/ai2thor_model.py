"""ai2thor_model.py —— AI2-THOR 早餐场景的多机器人符号 STRIPS 动作模型。

把 ``examples/ai2thor_edge_scene/model.py`` 的单机器人早餐场景（agent-0）扩展为
**2~3 台异构机器人**分工：微波炉操作员 / 面包师 / 咖啡师（+灶台操作员），使
``assignee`` / ``joint`` 类意图（指定执行者 / 联合参与）在数据里可用。

四类边显式体现在动作的 ``pre/add/del`` 里：

===============================  ================================================
边                             动作模型体现
===============================  ================================================
prohibition（禁止）              ``Open(x)`` 需 ``IsSwitchedOff(x)``（通电禁开）；
                               ``ToggleOn(x)`` 需 ``IsIntact(x)``（损坏禁启）
coupling（联动）                ``TurnKnobOn/Off`` 一次动作同时改
                               ``stove_knob`` + ``stove_burner`` 两个对象
consumption（消费）             ``BrewCoffee`` ``del Available(coffee_beans)``
                               （一次性资源，无恢复动作）
compatibility（类型兼容）       ``PutObject`` 需 ``IsSliced(bread)`` +
                               ``Compatible(bread,toaster)``；
                               ``BrewCoffee`` 需 ``Compatible(mug,coffee_machine)``
===============================  ================================================

能力 -> 动作（能力画像见 ``schema.AI2THOR_BREAKFAST.capabilities``）：

===============================  ================================================
能力                             可执行动作（对象）
===============================  ================================================
microwave_op                     microwave/cabinet 的 Open/Close；microwave 的
                                 ToggleOn/ToggleOff
bread_op                         SliceObject/PutObject/CookObject(bread)；
                                 toaster 的 ToggleOn/ToggleOff/Open/Close
coffee_op                        coffee_machine 的 ToggleOn/ToggleOff；BrewCoffee
stove_op                         TurnKnobOn/Off(stove_knob,stove_burner)
===============================  ================================================

goal 谓词**不翻译**（AI2-THOR 的完成谓词 IsOpen/IsCooked/IsFilledWithLiquid/
IsToggled 本身就是最终状态），与 ``multi_robot_intent/check_solvability.py`` 的
warehouse 一致，直接当子目标文字用。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

# 仓库根（含 core）与 paper_reproduction（含 repro）进 sys.path，保证
# ``repro.core.Action`` 可被 build_action_lists 延迟导入。
_ROOT = Path(__file__).resolve().parents[2]
_REPRO = _ROOT / "examples" / "paper_reproduction"
for _p in (_ROOT, _REPRO):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from multi_robot_intent.schema import atoms  # noqa: E402

# --------------------------------------------------------------------------- #
# 对象
# --------------------------------------------------------------------------- #
# openable（可开合）
OPENABLE = ("microwave", "toaster", "cabinet")
# toggleable（可开关电源）：Open 需先 IsSwitchedOff（禁止边）
TOGGLEABLE = ("microwave", "toaster", "coffee_machine")
# 灶台联动对
STOVE_KNOB = "stove_knob"
STOVE_BURNER = "stove_burner"

HAND = "HandEmpty"  # HandEmpty(agent-i)，每台机器人各自的手空闲谓词


# --------------------------------------------------------------------------- #
# 能力判定
# --------------------------------------------------------------------------- #
def has_cap(agent: dict, cap: str) -> bool:
    return cap in agent.get("capabilities", [])


# --------------------------------------------------------------------------- #
# 初始状态（固定完整早餐初始状态，与 goal 无关）
# --------------------------------------------------------------------------- #
def default_init(goal: str = "") -> List[str]:
    """完整厨房初始状态：微波炉加热中（通电）、面包未切、咖啡豆可用、灶具关闭。"""
    return [
        # 微波炉加热中（IsToggled）且完好：要打开必须先断电（禁止边）
        "IsClose(microwave)", "IsToggled(microwave)", "IsIntact(microwave)",
        # 面包未切、与烤面包机兼容（类型兼容边）
        "IsUncut(bread)", "Compatible(bread,toaster)",
        # 烤面包机关闭、断电、完好
        "IsClose(toaster)", "IsSwitchedOff(toaster)", "IsIntact(toaster)",
        # 杯子空、与咖啡机兼容；咖啡豆可用（消费 + 兼容边）
        "IsEmpty(mug)", "Compatible(mug,coffee_machine)",
        "IsSwitchedOff(coffee_machine)", "IsIntact(coffee_machine)", "Available(coffee_beans)",
        # 灶具关闭（联动边）
        "IsSwitchedOff(stove_knob)", "IsSwitchedOff(stove_burner)",
        # 柜子关闭（openable，供 prohibition/plain 变体使用）
        "IsClose(cabinet)",
    ]


def build_start(team: dict, init) -> frozenset:
    """完整初始状态：init + 每台机器人的 HandEmpty。"""
    start = set(init)
    for a in team["agents"]:
        start.add(f"{HAND}({a['id']})")
    return frozenset(start)


# --------------------------------------------------------------------------- #
# 能力 -> 需要的对象集合（needed_caps 用）
# --------------------------------------------------------------------------- #
def needed_caps(goal: str) -> List[str]:
    """从 goal 谓词推导达成目标所需的能力（用于构造可解团队）。"""
    caps: Set[str] = set()
    for name, params in atoms(goal):
        if name in ("IsOpen", "IsClose"):
            obj = params[0]
            if obj in ("microwave", "cabinet"):
                caps.add("microwave_op")
            elif obj == "toaster":
                caps.add("bread_op")
        elif name in ("IsToggled", "IsSwitchedOff"):
            obj = params[0]
            if obj == "microwave":
                caps.add("microwave_op")
            elif obj == "toaster":
                caps.add("bread_op")
            elif obj == "coffee_machine":
                caps.add("coffee_op")
            elif obj in (STOVE_KNOB, STOVE_BURNER):
                caps.add("stove_op")
        elif name in ("IsSliced", "IsUncut", "IsIn", "IsCooked"):
            caps.add("bread_op")
        elif name in ("IsFilledWithLiquid", "IsEmpty"):
            caps.add("coffee_op")
        elif name == "Compatible":
            if params[1] == "toaster":
                caps.add("bread_op")
            elif params[1] == "coffee_machine":
                caps.add("coffee_op")
    return sorted(caps)


# 能力全集（顺序稳定）
ALL_CAPS = ("microwave_op", "bread_op", "coffee_op", "stove_op")


def make_team(profile: str, size: int, needed: Iterable[str]) -> List[dict]:
    """构造异构团队：homo 每人全会；half 每项能力约半数人；hete 每项能力 1 人。

    needed 排在能力池最前，保证达成 goal 所需的能力一定被覆盖（可解性前提）。
    """
    need = list(needed)
    if profile == "homo":
        return [{"id": f"agent-{i}", "capabilities": list(ALL_CAPS)}
                for i in range(size)]
    k = max(1, (size + 1) // 2) if profile == "half" else 1  # half: ceil(size/2)
    assigned = [set() for _ in range(size)]
    caps_pool = list(need) + [c for c in ALL_CAPS if c not in need]
    rr = 0
    for cap in caps_pool:
        for _ in range(k):
            for off in range(size):
                a = (rr + off) % size
                if cap not in assigned[a]:
                    assigned[a].add(cap)
                    rr = (a + 1) % size
                    break
    return [{"id": f"agent-{i}", "capabilities": sorted(assigned[i])} for i in range(size)]


# --------------------------------------------------------------------------- #
# 动作模型
# --------------------------------------------------------------------------- #
def build_action_lists(team: dict, goal_literals) -> List[List]:
    """按团队能力生成每机器人的 grounded 动作列表。

    ``goal_literals`` 是**已归一化的子目标文字集合**（AI2-THOR 完成谓词，
    不翻译）。动作枚举范围由能力决定（与目标规模同阶）。
    """
    from repro.core import Action  # noqa: E402   # 重量级依赖，延迟到此处

    out: List[List] = []
    for agent in team["agents"]:
        aid = agent["id"]
        caps = set(agent.get("capabilities", []))
        hand = f"{HAND}({aid})"
        al: List = []

        # 微波炉操作员：microwave/cabinet 开合 + microwave 通断电
        if "microwave_op" in caps:
            for x in ("microwave", "cabinet"):
                # Open 禁止边：toggleable 需 IsSwitchedOff；cabinet 无电源无此前提
                pre_open = {f"IsClose({x})", hand}
                if x in TOGGLEABLE:
                    pre_open.add(f"IsSwitchedOff({x})")
                al.append(Action(name=f"Open({aid},{x})", pre=frozenset(pre_open),
                                 add=frozenset({f"IsOpen({x})"}),
                                 del_set=frozenset({f"IsClose({x})"})))
                al.append(Action(name=f"Close({aid},{x})", pre=frozenset({f"IsOpen({x})", hand}),
                                 add=frozenset({f"IsClose({x})"}),
                                 del_set=frozenset({f"IsOpen({x})"})))
            # microwave 通断电：ToggleOn 需 IsIntact（损坏禁启）
            al.append(Action(name=f"ToggleOff({aid},microwave)",
                             pre=frozenset({f"IsToggled(microwave)", f"IsIntact(microwave)", hand}),
                             add=frozenset({f"IsSwitchedOff(microwave)"}),
                             del_set=frozenset({f"IsToggled(microwave)"})))
            al.append(Action(name=f"ToggleOn({aid},microwave)",
                             pre=frozenset({f"IsSwitchedOff(microwave)", f"IsIntact(microwave)", hand}),
                             add=frozenset({f"IsToggled(microwave)"}),
                             del_set=frozenset({f"IsSwitchedOff(microwave)"})))

        # 面包师：切片 -> 放入（类型兼容）-> 烤；toaster 通断电/开合
        if "bread_op" in caps:
            al.append(Action(name=f"SliceObject({aid},bread)",
                             pre=frozenset({f"IsUncut(bread)", hand}),
                             add=frozenset({f"IsSliced(bread)"}),
                             del_set=frozenset({f"IsUncut(bread)"})))
            al.append(Action(name=f"PutObject({aid},bread,toaster)",
                             pre=frozenset({f"IsSliced(bread)", f"Compatible(bread,toaster)",
                                            f"IsClose(toaster)", hand}),
                             add=frozenset({f"IsIn(bread,toaster)"})))
            al.append(Action(name=f"CookObject({aid},bread)",
                             pre=frozenset({f"IsIn(bread,toaster)", f"IsToggled(toaster)"}),
                             add=frozenset({f"IsCooked(bread)"})))
            for x in ("toaster",):
                al.append(Action(name=f"Open({aid},{x})",
                                 pre=frozenset({f"IsClose({x})", f"IsSwitchedOff({x})", hand}),
                                 add=frozenset({f"IsOpen({x})"}),
                                 del_set=frozenset({f"IsClose({x})"})))
                al.append(Action(name=f"Close({aid},{x})",
                                 pre=frozenset({f"IsOpen({x})", hand}),
                                 add=frozenset({f"IsClose({x})"}),
                                 del_set=frozenset({f"IsOpen({x})"})))
            al.append(Action(name=f"ToggleOn({aid},toaster)",
                             pre=frozenset({f"IsSwitchedOff(toaster)", f"IsIntact(toaster)", hand}),
                             add=frozenset({f"IsToggled(toaster)"}),
                             del_set=frozenset({f"IsSwitchedOff(toaster)"})))
            al.append(Action(name=f"ToggleOff({aid},toaster)",
                             pre=frozenset({f"IsToggled(toaster)", f"IsIntact(toaster)", hand}),
                             add=frozenset({f"IsSwitchedOff(toaster)"}),
                             del_set=frozenset({f"IsToggled(toaster)"})))

        # 咖啡师：咖啡机通断电 + 冲咖啡（消费 + 兼容边）
        if "coffee_op" in caps:
            al.append(Action(name=f"ToggleOn({aid},coffee_machine)",
                             pre=frozenset({f"IsSwitchedOff(coffee_machine)",
                                            f"IsIntact(coffee_machine)", hand}),
                             add=frozenset({f"IsToggled(coffee_machine)"}),
                             del_set=frozenset({f"IsSwitchedOff(coffee_machine)"})))
            al.append(Action(name=f"ToggleOff({aid},coffee_machine)",
                             pre=frozenset({f"IsToggled(coffee_machine)",
                                            f"IsIntact(coffee_machine)", hand}),
                             add=frozenset({f"IsSwitchedOff(coffee_machine)"}),
                             del_set=frozenset({f"IsToggled(coffee_machine)"})))
            al.append(Action(name=f"BrewCoffee({aid},coffee_machine,mug)",
                             pre=frozenset({f"IsToggled(coffee_machine)", f"IsEmpty(mug)",
                                            f"Compatible(mug,coffee_machine)",
                                            f"Available(coffee_beans)", hand}),
                             add=frozenset({f"IsFilledWithLiquid(mug)"}),
                             del_set=frozenset({f"Available(coffee_beans)", f"IsEmpty(mug)"})))

        # 灶台操作员：联动开关
        if "stove_op" in caps:
            al.append(Action(name=f"TurnKnobOn({aid},{STOVE_KNOB},{STOVE_BURNER})",
                             pre=frozenset({f"IsSwitchedOff({STOVE_KNOB})",
                                            f"IsSwitchedOff({STOVE_BURNER})", hand}),
                             add=frozenset({f"IsToggled({STOVE_KNOB})",
                                            f"IsToggled({STOVE_BURNER})"}),
                             del_set=frozenset({f"IsSwitchedOff({STOVE_KNOB})",
                                                f"IsSwitchedOff({STOVE_BURNER})"})))
            al.append(Action(name=f"TurnKnobOff({aid},{STOVE_KNOB},{STOVE_BURNER})",
                             pre=frozenset({f"IsToggled({STOVE_KNOB})",
                                            f"IsToggled({STOVE_BURNER})", hand}),
                             add=frozenset({f"IsSwitchedOff({STOVE_KNOB})",
                                            f"IsSwitchedOff({STOVE_BURNER})"}),
                             del_set=frozenset({f"IsToggled({STOVE_KNOB})",
                                                f"IsToggled({STOVE_BURNER})"})))
        out.append(al)
    return out


# 互斥谓词对（否定文字归一化用，供 check_solvability 复用）
NEGATION_MAP: Dict[str, str] = {
    "IsOpen": "IsClose",
    "IsClose": "IsOpen",
    "IsToggled": "IsSwitchedOff",
    "IsSwitchedOff": "IsToggled",
    "IsSliced": "IsUncut",
    "IsUncut": "IsSliced",
    "IsIntact": "IsBroken",
    "IsBroken": "IsIntact",
    "IsFilledWithLiquid": "IsEmpty",
    "IsEmpty": "IsFilledWithLiquid",
}
