"""逐边覆盖测试的离散符号实例。

只做「MRBTP 能否表示并解决某条边」的最小可判实例，不涉及并发判别、
真实仿真或连续量。动作名 ``Cls(agent-0,obj)``，与 MRBTP 的
``PlanningAction`` / BTML 约定一致。
"""
from __future__ import annotations

from dataclasses import dataclass

State = frozenset[str]


@dataclass(frozen=True)
class Action:
    name: str
    robot: int
    pre: frozenset
    add: frozenset
    delete: frozenset

    def apply(self, state: State) -> State:
        if not self.pre <= state:
            raise ValueError(f"unmet preconditions: {self.name}")
        return (state - self.delete) | self.add


@dataclass(frozen=True)
class Case:
    name: str
    actions: tuple[Action, ...]
    start: frozenset
    goal: frozenset
    note: str = ""

    @property
    def robots(self) -> int:
        return max((a.robot for a in self.actions), default=0) + 1


def act(robot: int, label: str, pre: frozenset, add: frozenset,
        delete: frozenset = frozenset()) -> Action:
    return Action(f"Step(agent-{robot},{label})", robot, pre, add, delete)


def F(*literals: str) -> frozenset:
    # MRBTP 把字面量规范化为 ``Pred(arg,...)``，无参谓词在 BTML 里会写成 ``Pred()``；
    # 为避免执行阶段格式不一致，这里一律使用带参形式。
    return frozenset(literals)


# --------------------------------------------------------------------------- #
# 基线：使能 + 字面量互斥（已有，用于校准框架）
# --------------------------------------------------------------------------- #
def baseline_mutex() -> Case:
    actions = (
        act(0, "OpenDoor", F("IsClose(door)"), F("IsOpen(door)"), F("IsClose(door)")),
        act(0, "CloseDoor", F("IsOpen(door)"), F("IsClose(door)"), F("IsOpen(door)")),
    )
    return Case("baseline_mutex", actions, F("IsClose(door)"), F("IsOpen(door)"),
                "字面量互斥 IsOpen<->IsClose，由 add/del 维护；MRBTP 应解到 IsOpen(door)")


# --------------------------------------------------------------------------- #
# 1. 禁止边：微波炉通电时禁开；坏了禁通电。用互补正谓词表达。
# --------------------------------------------------------------------------- #
def prohibition() -> list[Case]:
    opened = (
        act(0, "ToggleOff", F("IsToggled(microwave)", "IsIntact(microwave)"),
            F("IsSwitchedOff(microwave)"), F("IsToggled(microwave)")),
        act(0, "OpenMicrowave",
            F("IsSwitchedOff(microwave)", "IsClose(microwave)", "IsIntact(microwave)"),
            F("IsOpen(microwave)"), F("IsClose(microwave)")),
        act(0, "BreakMicrowave", F("IsIntact(microwave)"),
            F("IsBroken(microwave)"), F("IsIntact(microwave)")),
    )
    solvable = Case("prohibition_solvable", opened,
                    F("IsToggled(microwave)", "IsIntact(microwave)", "IsClose(microwave)"),
                    F("IsOpen(microwave)"),
                    "通电且完好：先断电再开，禁止边作为互补前提可解")
    blocked = Case("prohibition_blocked", opened,
                   F("IsBroken(microwave)", "IsToggled(microwave)", "IsClose(microwave)"),
                   F("IsSwitchedOff(microwave)"),
                   "已损坏且无恢复动作：ToggleOff 需要 IsIntact 永不可满足，规划应无解")
    return [solvable, blocked]


# --------------------------------------------------------------------------- #
# 2. 触发边：水龙头开 + 杯子在位 + 杯子空 => 杯子自动满。
#    场景 A 显式建模为手动 Fill 动作；场景 B 无该动作（真正的自动触发）。
# --------------------------------------------------------------------------- #
def trigger() -> list[Case]:
    manual = (
        act(0, "OpenFaucet", F("HandEmpty(agent-0)"),
            F("IsOpen(faucet)"), F("IsClosed(faucet)")),
        act(0, "PutMug", F("HandEmpty(agent-0)"), F("IsIn(mug,sink)")),
        act(0, "FillMug", F("IsOpen(faucet)", "IsIn(mug,sink)", "IsEmpty(mug)"),
            F("IsFilled(mug)"), F("IsEmpty(mug)")),
    )
    as_action = Case("trigger_manual_fill", manual,
                     F("HandEmpty(agent-0)", "IsClosed(faucet)", "IsEmpty(mug)"),
                     F("IsFilled(mug)"),
                     "把自动变化显式写成 Fill 动作：MRBTP 可规划 Open->Put->Fill")
    no_auto = Case("trigger_no_auto_fill",
                   manual[:-1],
                   F("HandEmpty(agent-0)", "IsClosed(faucet)", "IsEmpty(mug)"),
                   F("IsFilled(mug)"),
                   "无 Fill 动作、无触发机制：IsFilled 只能由环境自动产生，当前主链路无规则闭包，规划应无解")
    return [as_action, no_auto]


# --------------------------------------------------------------------------- #
# 3. 联动边：一个旋钮动作同时改旋钮和灶眼两个对象。
# --------------------------------------------------------------------------- #
def coupling() -> list[Case]:
    actions = (
        act(0, "TurnKnob",
            F("KnobOff(knob)", "BurnerOff(burner)", "HandEmpty(agent-0)"),
            F("KnobOn(knob)", "BurnerOn(burner)"),
            F("KnobOff(knob)", "BurnerOff(burner)")),
    )
    return [Case("coupling", actions,
                 F("KnobOff(knob)", "BurnerOff(burner)", "HandEmpty(agent-0)"),
                 F("BurnerOn(burner)"),
                 "一个动作 add/del 同时改两个对象，回归应直接命中 BurnerOn")]


# --------------------------------------------------------------------------- #
# 4. 消费/不可逆边：一次性资源，删除可用性且无恢复动作。
# --------------------------------------------------------------------------- #
def consumption() -> list[Case]:
    single = (
        act(0, "UseUp", F("Available(x)"), F("Used(x)", "Result(x)"), F("Available(x)")),
    )
    solvable = Case("consumption_single", single, F("Available(x)"), F("Result(x)"),
                    "单个消费：删除 Available、无恢复动作，可解到 Result(x)")
    two = (
        act(0, "UseUpA", F("Available(x)"), F("Used(x)", "ResultA"), F("Available(x)")),
        act(0, "UseUpB", F("Available(x)"), F("Used(x)", "ResultB"), F("Available(x)")),
    )
    conflict = Case("consumption_double", two, F("Available(x)"),
                    F("ResultA", "ResultB"),
                    "两份目标争用同一份不可恢复资源：规划应无解（正确揭示资源不足）")
    return [solvable, conflict]


# --------------------------------------------------------------------------- #
# 5. 类型兼容边：烤面包机只收切片面包。
# --------------------------------------------------------------------------- #
def compatibility() -> list[Case]:
    actions = (
        act(0, "SliceBread", F("Available(bread)", "HandEmpty(agent-0)"),
            F("IsSliced(bread)"), F("Available(bread)")),
        act(0, "PutInToaster",
            F("IsSliced(bread)", "Compatible(bread,toaster)", "HandEmpty(agent-0)"),
            F("IsIn(bread,toaster)")),
    )
    solvable = Case("compatibility_solvable", actions,
                    F("Available(bread)", "Compatible(bread,toaster)", "HandEmpty(agent-0)"),
                    F("IsIn(bread,toaster)"),
                    "先切片再放入，兼容前提可满足")
    blocked = Case("compatibility_blocked", actions[1:],
                   F("Compatible(bread,toaster)", "HandEmpty(agent-0)"),
                   F("IsIn(bread,toaster)"),
                   "无 Slice 动作：IsSliced 永不可满足，规划应无解（正确拒绝未切片）")
    return [solvable, blocked]


# --------------------------------------------------------------------------- #
# 边清单：基线 + 7 条未完全考虑的边（禁止/触发/联动/消费/兼容/失败反馈/时间同步）。
# 失败反馈与时间同步不通过 Case 执行判定（当前符号主链路无相应机制），由
# solve.py 单独给出 needs_executor / needs_scheduler 结论与代码证据。
# --------------------------------------------------------------------------- #
def all_cases() -> dict[str, list[Case]]:
    return {
        "baseline_mutex": [baseline_mutex()],
        "prohibition": prohibition(),
        "trigger": trigger(),
        "coupling": coupling(),
        "consumption": consumption(),
        "compatibility": compatibility(),
    }
