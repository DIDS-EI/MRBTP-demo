"""Current MRBTP -> BTML -> actual py_trees selection; no hand-built trees."""
from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter
from typing import cast

import py_trees
from py_trees.common import Status

from core.behavior_tree.base_nodes import Action as ActionNode, Condition
from core.behavior_tree.behavior_tree import BehaviorTree
from core.btp.multi_robot_basic import MABTP
from core.envs.gridenv.minigrid.planning_action import PlanningAction

from .model import Case, State


@dataclass
class ProbeState:
    state: State
    selected: list[tuple[str, str]] = field(default_factory=list)
    conditions: list[tuple[str, str, bool]] = field(default_factory=list)


@dataclass
class ProbeAgent:
    env: ProbeState


class SelectAction(ActionNode):
    address: str = ""

    def update(self) -> Status:
        context = cast(ProbeState, self.env)
        context.selected.append((self.address, self.name))
        return Status.RUNNING


class ReadCondition(Condition):
    address: str = ""

    def update(self) -> Status:
        context = cast(ProbeState, self.env)
        present = self.name in context.state
        context.conditions.append((self.address, self.name, present))
        return Status.SUCCESS if present else Status.FAILURE


@dataclass(frozen=True)
class Selection:
    robot: int
    action: str | None
    node: str | None
    conditions: tuple[tuple[str, str, bool], ...]
    root_status: str


def label_tree(node: py_trees.behaviour.Behaviour, path: str = "root") -> None:
    if isinstance(node, (SelectAction, ReadCondition)):
        node.address = path
    subtree = getattr(node, "subtree", None)
    if subtree is not None:
        label_tree(subtree.root, path + "/sub")
    for index, child in enumerate(node.children):
        label_tree(child, f"{path}/{index}")


class GeneratedPolicy:
    def __init__(self, case: Case, *, structure_sharing: bool = True,
                 planning_start: State | None = None):
        self.case = case
        self.planning_start = case.start if planning_start is None else planning_start
        self.models = {a.name: a for a in case.actions}
        self.cache: dict[State, tuple[Selection, ...]] = {}
        self.ticks = 0
        self.query_seconds = 0.0
        start = perf_counter()
        planner = MABTP(start=self.planning_start, env=None, verbose=False,
                        max_time_limit=10.0, queue_dedup=True,
                        structure_sharing=structure_sharing)
        action_lists = [[PlanningAction(a.name, pre=a.pre, add=a.add,
                                         del_set=a.delete, cost=1)
                         for a in case.actions if a.robot == robot]
                        for robot in range(case.robots)]
        planner.planning(case.goal, action_lists)
        if planner.expanded_time:
            raise RuntimeError("MRBTP planning budget exceeded; result is unknown")
        self.btml = planner.get_btml_list()
        self.planning_seconds = perf_counter() - start
        self.expanded = planner.record_expanded_num
        self.settings = dict(planner="core.btp.multi_robot_basic.MABTP",
                             queue_dedup=True, structure_sharing=structure_sharing,
                             action_cost=1, intention_sharing=False)
        literals = set(case.start | case.goal)
        for a in case.actions:
            literals.update(a.pre | a.add | a.delete)
        self.library = {
            "Action": {"Step": type("Step", (SelectAction,), {})},
            "Condition": {name.split("(")[0]: type(name.split("(")[0], (ReadCondition,), {})
                          for name in sorted(literals)},
        }
        self.trees = tuple(py_trees.display.ascii_tree(self._tree(i).root)
                           for i in range(case.robots))

    def _tree(self, robot: int) -> BehaviorTree:
        tree = BehaviorTree(btml=self.btml[robot], behavior_lib=self.library)
        tree.visitors = []
        label_tree(tree.root)
        return tree

    def select(self, state: State) -> tuple[Selection, ...]:
        if state not in self.cache:
            started = perf_counter()
            choices = []
            for robot in range(self.case.robots):
                context = ProbeState(state)
                tree = self._tree(robot)
                tree.bind_agent(ProbeAgent(context))
                tree.tick(verbose=False)
                if context.state != state or len(context.selected) > 1:
                    raise AssertionError("selection probe mutated world or chose multiple actions")
                node, name = context.selected[0] if context.selected else (None, None)
                if name is not None:
                    act = self.models[name]
                    if act.robot != robot or not act.pre <= state:
                        raise AssertionError("generated BT selected an illegal action")
                choices.append(Selection(robot, name, node, tuple(context.conditions),
                                         tree.root.status.name))
                self.ticks += 1
            self.cache[state] = tuple(choices)
            self.query_seconds += perf_counter() - started
        return self.cache[state]
