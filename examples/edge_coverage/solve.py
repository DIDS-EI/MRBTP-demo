"""MRBTP 逐边可解性判定：MABTP 规划 + 真实 py_trees 符号执行。

执行语义与 ``backends/virtualhome/nodes.py`` 的 ``SymbolicAction`` 一致：
动作节点在 ``pre`` 满足时原子提交 ``(state|add)-del`` 并返回 RUNNING，条件节点
读共享状态。树为无记忆控制节点，每拍全部 tick，状态不变且未到目标即判定卡住。
"""
from __future__ import annotations

from time import perf_counter

from py_trees.common import Status

from core.behavior_tree.base_nodes import Action as ActionNode, Condition
from core.behavior_tree.behavior_tree import BehaviorTree
from core.btp.multi_robot_basic import MABTP
from core.envs.gridenv.minigrid.planning_action import PlanningAction

from .model import Case, all_cases


class ExecAction(ActionNode):
    """执行动作：pre 满足 -> 提交效果 -> RUNNING；否则 FAILURE。"""

    def update(self) -> Status:
        model = self.env.models[self.name]
        if model.pre <= self.env.state:
            self.agent.action = self.name
            self.env.state = (self.env.state | model.add) - model.delete
            self.env.acted.append(self.name)
            return Status.RUNNING
        return Status.FAILURE


class ReadCondition(Condition):
    """条件：读共享符号状态。"""

    def update(self) -> Status:
        return Status.SUCCESS if self.name in self.env.state else Status.FAILURE


class World:
    def __init__(self, case: Case):
        self.state = set(case.start)
        self.models = {a.name: a for a in case.actions}
        self.acted: list[str] = []


class Agent:
    def __init__(self, world: World, robot: int):
        self.env = world
        self.id = robot
        self.action = None


def build_library(case: Case) -> dict:
    action_cls = sorted({a.name.split("(", 1)[0] for a in case.actions})
    literals = set(case.start) | set(case.goal)
    for a in case.actions:
        literals |= a.pre | a.add | a.delete
    cond_cls = sorted({lit.split("(", 1)[0] for lit in literals})
    return {
        "Action": {c: type(c, (ExecAction,), {}) for c in action_cls},
        "Condition": {c: type(c, (ReadCondition,), {}) for c in cond_cls},
    }


def plan(case: Case, *, structure_sharing: bool = False, max_time_limit: float = 10.0):
    """返回 (btml_list, budget_exceeded, expanded_num, seconds)。"""
    planner = MABTP(start=case.start, env=None, verbose=False,
                    max_time_limit=max_time_limit, queue_dedup=True,
                    structure_sharing=structure_sharing)
    action_lists = [
        [PlanningAction(a.name, pre=a.pre, add=a.add, del_set=a.delete, cost=1)
         for a in case.actions if a.robot == robot]
        for robot in range(case.robots)
    ]
    started = perf_counter()
    planner.planning(case.goal, action_lists)
    seconds = perf_counter() - started
    if planner.expanded_time:
        return None, True, planner.record_expanded_num, seconds
    return planner.get_btml_list(), False, planner.record_expanded_num, seconds


def execute(case: Case, btml_list, *, max_steps: int = 50) -> tuple[str, list, list]:
    """返回 (status, state_trace, per_tick_batches)。status ∈ solved/unsolved/budget。"""
    world = World(case)
    agents = [Agent(world, i) for i in range(case.robots)]
    library = build_library(case)
    trees = [BehaviorTree(btml=btml_list[i], behavior_lib=library)
             for i in range(case.robots)]
    for i, tree in enumerate(trees):
        tree.bind_agent(agents[i])

    states: list[list[str]] = [sorted(world.state)]
    batches: list[list[str]] = []
    prev = None
    if case.goal <= world.state:
        return "solved", states, batches
    for _ in range(max_steps):
        before = len(world.acted)
        for tree in trees:
            tree.tick(verbose=False)
        batch = list(world.acted[before:])
        state = frozenset(world.state)
        states.append(sorted(state))
        batches.append(batch)
        if case.goal <= state:
            return "solved", states, batches
        if state == prev and not batch:
            return "unsolved", states, batches
        prev = state
    return "budget", states, batches


def run_case(case: Case, *, structure_sharing: bool = False) -> dict:
    btml, budget, expanded, plan_seconds = plan(case, structure_sharing=structure_sharing)
    if budget:
        return dict(edge=case.name, status="budget_planning", rounds=None,
                    actions=[], plan_seconds=plan_seconds, expanded=expanded,
                    note=case.note, start=sorted(case.start), goal=sorted(case.goal))
    status, states, batches = execute(case, btml)
    return dict(edge=case.name, status=status, rounds=len(states) - 1,
                actions=[a for batch in batches for a in batch],
                plan_seconds=plan_seconds, expanded=expanded,
                note=case.note, start=sorted(case.start), goal=sorted(case.goal))


def run_all(*, structure_sharing: bool = False) -> dict:
    results = []
    for edge, cases in all_cases().items():
        for case in cases:
            results.append(run_case(case, structure_sharing=structure_sharing))
    return dict(results=results,
                summary={edge: sorted({r["status"] for r in results
                                       if r["edge"].startswith(edge)})
                         for edge in all_cases()})
