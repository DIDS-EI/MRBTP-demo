"""Branch table of a planned MRBTP Multi-BT: ranks, parent chains, protected sets.

For a branch b with guard c_b, target t_b and rank rho(b), its parent pi(b) is
the highest-priority branch whose guard equals t_b and whose rank is smaller
than rho(b); Proposition "k-loop" guarantees that it exists whenever t_b != g.
The protected set is P(b) = c_b | t_b | P(pi(b)), so P(pi(b)) <= P(b).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from time import perf_counter
from typing import Optional

from py_trees.common import Status

from core.behavior_tree.behavior_tree import BehaviorTree
from core.btp.multi_robot_basic import MABTP
from core.btp.rank_chain import verify_rank_chain
from core.envs.gridenv.minigrid.planning_action import PlanningAction
from examples.concurrency_discrimination.bt import (
    ProbeAgent, ProbeState, ReadCondition, SelectAction, label_tree,
)
from examples.concurrency_discrimination.model import Action, Case, State


@dataclass(frozen=True)
class Branch:
    index: int
    guard: State
    action: Action = field(compare=False)
    target: State
    robot: int
    rank: int
    position: int

    @property
    def priority(self) -> tuple[int, int, int]:
        return (self.rank, self.robot, self.position)


class PlanningTimeout(RuntimeError):
    pass


class RankedPolicy:
    """Planned Multi-BT together with the rank data used by the schedulers."""

    def __init__(self, case: Case, *, time_limit: float = 30.0, worklist: str = "fifo"):
        self.case = case
        self.goal: State = case.goal
        models = {a.name: a for a in case.actions}
        started = perf_counter()
        planner = MABTP(start=case.start, env=None, verbose=False,
                        max_time_limit=time_limit, queue_dedup=True,
                        structure_sharing=False, worklist=worklist)
        action_lists = [[PlanningAction(a.name, pre=a.pre, add=a.add,
                                         del_set=a.delete, cost=1)
                         for a in case.actions if a.robot == r]
                        for r in range(case.robots)]
        planner.planning(case.goal, action_lists)
        self.planning_seconds = perf_counter() - started
        if planner.termination_reason == "max_time_limit":
            raise PlanningTimeout(case.name)
        checked = perf_counter()
        self.rank_certificate = asdict(verify_rank_chain(planner))
        self.verification_seconds = perf_counter() - checked
        self.termination_reason = planner.termination_reason
        self.expanded = planner.record_expanded_num
        self.planner = planner

        raw = []
        for agent in planner.planned_agent_list:
            for position, (guard, name, target) in enumerate(agent.branches):
                raw.append((planner.expansion_order[target], agent.id, position,
                            guard, models[name], target))
        raw.sort(key=lambda r: r[:3])
        self.branches: tuple[Branch, ...] = tuple(
            Branch(i, g, a, t, robot, rank, pos)
            for i, (rank, robot, pos, g, a, t) in enumerate(raw))
        self.parent: dict[int, Optional[int]] = {}
        self.protected: dict[int, State] = {}
        by_guard: dict[State, list[Branch]] = {}
        for b in self.branches:
            by_guard.setdefault(b.guard, []).append(b)
        for b in self.branches:
            if b.target == self.goal:
                self.parent[b.index] = None
                continue
            candidates = [p for p in by_guard.get(b.target, ()) if p.rank < b.rank]
            if not candidates:
                raise AssertionError(f"no lower-rank branch with guard {set(b.target)}")
            self.parent[b.index] = min(candidates, key=lambda p: p.priority).index
        for b in self.branches:
            self._protect(b.index)
        self._btml = None

    def _protect(self, index: int) -> State:
        if index not in self.protected:
            b = self.branches[index]
            parent = self.parent[index]
            rest = frozenset() if parent is None else self._protect(parent)
            self.protected[index] = b.guard | b.target | rest
        return self.protected[index]

    def chain(self, index: int) -> list[Branch]:
        out = []
        current: Optional[int] = index
        while current is not None:
            out.append(self.branches[current])
            current = self.parent[current]
        return out

    def valid(self, state: State) -> list[Branch]:
        return [b for b in self.branches if b.guard <= state]

    def in_roa(self, state: State) -> bool:
        return self.goal <= state or any(b.guard <= state for b in self.branches)

    # ------------------------------------------------------------------ #
    # Real py_trees selection of the planned BTs, for the BT baseline.
    # ------------------------------------------------------------------ #
    def bt_select(self, robot: int, state: State) -> Optional[Action]:
        if self._btml is None:
            self._btml = self.planner.get_btml_list()
            literals = set(self.case.start | self.case.goal)
            for a in self.case.actions:
                literals.update(a.pre | a.add | a.delete)
            self._library = {
                "Action": {"Step": type("Step", (SelectAction,), {})},
                "Condition": {n.split("(")[0]: type(n.split("(")[0], (ReadCondition,), {})
                              for n in sorted(literals)},
            }
            self._bt_cache: dict[tuple[int, State], Optional[str]] = {}
            self._trees: dict[int, BehaviorTree] = {}
            self._models = {a.name: a for a in self.case.actions}
        key = (robot, state)
        if key not in self._bt_cache:
            self._bt_cache[key] = self._bt_tick(robot, state, fresh=False)
        name = self._bt_cache[key]
        if name is None:
            return None
        return self._models[name]

    def _bt_tick(self, robot: int, state: State, *, fresh: bool) -> Optional[str]:
        """One tick of the robot's BT on ``state``.

        The tree is built once per robot and fully reset after every tick, so
        each tick behaves as on a freshly built tree (``fresh=True``).
        """
        tree = None if fresh else self._trees.get(robot)
        if tree is None:
            tree = BehaviorTree(btml=self._btml[robot], behavior_lib=self._library)
            tree.visitors = []
            label_tree(tree.root)
            if not fresh:
                self._trees[robot] = tree
        context = ProbeState(state)
        tree.bind_agent(ProbeAgent(context))
        tree.tick(verbose=False)
        tree.root.stop(Status.INVALID)
        return context.selected[0][1] if context.selected else None


__all__ = ["Branch", "RankedPolicy", "PlanningTimeout"]
