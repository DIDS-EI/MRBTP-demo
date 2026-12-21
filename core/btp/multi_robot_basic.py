"""
MABTP — Multi-Robot Behavior Tree Planning.

Drives a back-chaining search across multiple per-agent ``PlanningAgent``s
to produce one cooperating behavior tree per agent.

The search is a queue-based traversal of premise conditions; each popped
condition is expanded by every agent in turn. Termination conditions:
    - the queue is empty,
    - ``self.start`` (initial state) already satisfies the current
      condition (i.e. the plan is grounded), or
    - the wall-clock time exceeds ``max_time_limit`` seconds.
"""

from __future__ import annotations

import heapq
import itertools
import time
from collections import deque
from typing import Dict, List, Optional, Tuple

from core.btp.base.planning_agent import PlanningAgent
from core.btp.rank_chain import check_planner
from core.btp.structure_sharing import (
    build_groups, condition_is_shareable, make_template, replay,
)
from core.utils.tools import print_colored


def additive_costs(start, action_lists) -> Dict:
    """h_add literal costs from ``start`` under the delete relaxation (unit costs)."""
    cost = {lit: 0 for lit in (start or ())}
    actions = [a for actions in action_lists for a in actions]
    changed = True
    while changed:
        changed = False
        for a in actions:
            if not all(p in cost for p in a.pre):
                continue
            c = 1 + sum(cost[p] for p in a.pre)
            for lit in a.add:
                if c < cost.get(lit, float("inf")):
                    cost[lit] = c
                    changed = True
    return cost


class _Worklist:
    """C_U as a FIFO queue or as a priority queue on h_add(s0 -> c)."""

    def __init__(self, order: str, start, action_lists):
        self.order = order
        if order == "fifo":
            self._q = deque()
        else:
            if start is None:
                raise ValueError("the hadd worklist needs the start state")
            self._cost = additive_costs(start, action_lists)
            self._q = []
            self._tick = itertools.count()

    def h(self, condition) -> float:
        cost = self._cost
        return sum(cost.get(lit, 10**9) for lit in condition)

    def push(self, condition) -> None:
        if self.order == "fifo":
            self._q.append(condition)
        else:
            heapq.heappush(self._q, (self.h(condition), next(self._tick), condition))

    def pop(self):
        if self.order == "fifo":
            return self._q.popleft()
        return heapq.heappop(self._q)[2]

    def __bool__(self) -> bool:
        return bool(self._q)


class MABTP:
    """Multi-Robot Behavior Tree Planner."""

    def __init__(
        self,
        verbose: bool = False,
        start=None,
        env=None,
        max_time_limit: float = 20.0,
        queue_dedup: bool = True,
        structure_sharing: bool = True,
        worklist: str = "fifo",
    ):
        self.verbose = verbose
        self.start = start
        self.env = env
        self.max_time_limit = max_time_limit

        # Order of the worklist C_U. "fifo" is the breadth-first order of the
        # paper. "hadd" pops the condition with the smallest additive
        # goal-distance estimate h_add(s0 -> c) (FIFO among ties). The order
        # changes which conditions are expanded first, and hence the ranks,
        # but not the rank certificate: a premise is always expanded after
        # the condition it was regressed from.
        if worklist not in ("fifo", "hadd"):
            raise ValueError(f"unknown worklist order {worklist!r}")
        self.worklist = worklist

        # Paper Alg.2 line 13 writes ``CU <- CU ∪ Cnew`` with a set union, so
        # CU cannot contain two equal conditions. The FIFO queue used here is
        # a list; ``queue_dedup`` restores the set semantics. Set it to False
        # to reproduce the legacy (pre-dedup) behaviour for A/B comparison.
        self.queue_dedup = queue_dedup

        # R1: robots with the same role-neutral capability set share one
        # expansion decision per condition; each still builds its own tree.
        self.structure_sharing = structure_sharing
        self.n_capability_groups: int = 0
        self.shared_expansion_hits: int = 0

        self.planned_agent_list: Optional[List[PlanningAgent]] = None
        self.goal: Optional[frozenset] = None
        # Condition -> index of its first expansion. This is the rank
        # kappa(c) of every branch whose target is c, used by
        # ``PrioritizedSwitchingScheduler``.
        self.expansion_order: Dict[frozenset, int] = {}
        self.record_expanded_num: int = 0
        self.expanded_time: float = 0.0
        self.termination_reason: Optional[str] = None

    # ------------------------------------------------------------------ #
    # Search
    # ------------------------------------------------------------------ #

    def planning(self, goal, action_lists) -> None:
        """Run the multi-robot back-chaining search to populate every agent's plan."""
        start_time = time.time()
        self.termination_reason = None

        planning_agent_list = [
            PlanningAgent(action_list, goal, id=i, verbose=self.verbose, env=self.env)
            for i, action_list in enumerate(action_lists)
        ]

        goal = frozenset(goal)
        self.goal = goal
        self.expansion_order = {}
        worklist = _Worklist(self.worklist, self.start, action_lists)
        worklist.push(goal)
        # Keep only the first enqueue of each distinct condition. Every agent
        # still expands the condition and still attaches its own branch to its
        # own tree; the dedup gate only prevents a second *queue entry*.
        pushed = {goal} if self.queue_dedup else None
        group_keys, rep_index, share_profitable = build_groups(
            action_lists, self.structure_sharing)
        self.n_capability_groups = len(set(group_keys))
        self.shared_expansion_hits = 0

        def collect(premise_condition_list):
            for pc in premise_condition_list:
                condition_set = frozenset(pc.condition_set)
                if pushed is not None:
                    if condition_set in pushed:
                        continue
                    pushed.add(condition_set)
                worklist.push(condition_set)

        while worklist:
            self.record_expanded_num += 1

            condition = worklist.pop()
            self.expansion_order.setdefault(condition, len(self.expansion_order))
            if self.verbose:
                print_colored(f"C:{condition}", "green")

            if not share_profitable:
                # Unchanged legacy path: every agent expands independently.
                for agent in planning_agent_list:
                    if self.verbose:
                        print_colored(f"Agent:{agent.id}", "purple")
                    collect(agent.one_step_expand(condition))
            else:
                # One template per capability group, recomputed per condition.
                # Conditions naming a specific robot are never shared: their
                # literals cannot be role-rebound without changing meaning.
                shareable = condition_is_shareable(condition)
                templates: Dict[Tuple, Tuple] = {}
                for i, agent in enumerate(planning_agent_list):
                    if self.verbose:
                        print_colored(f"Agent:{agent.id}", "purple")
                    key = group_keys[i]
                    rep = rep_index[i]
                    template = templates.get(key) if shareable else None
                    if template is None:
                        premise_condition_list = agent.one_step_expand(condition)
                        if shareable and rep == i:
                            templates[key] = make_template(
                                premise_condition_list, agent.id)
                    else:
                        try:
                            premise_condition_list = replay(agent, template,
                                                            condition)
                            self.shared_expansion_hits += 1
                        except LookupError:
                            premise_condition_list = agent.one_step_expand(
                                condition)
                    collect(premise_condition_list)

            if self.start is not None and self.start >= condition:
                self.termination_reason = "start_reached"
                break
            if time.time() - start_time > self.max_time_limit:
                self.expanded_time = time.time() - start_time
                self.termination_reason = "max_time_limit"
                break

        if self.termination_reason is None:
            self.termination_reason = "frontier_exhausted"

        self.planned_agent_list = planning_agent_list
        check_planner(self)

    # ------------------------------------------------------------------ #
    # Behavior-tree extraction (uses each agent's own conversion methods)
    # ------------------------------------------------------------------ #

    def _require_planned(self) -> List[PlanningAgent]:
        if self.planned_agent_list is None:
            raise RuntimeError(
                "planning() must be called before output_*() / get_btml_list()."
            )
        return self.planned_agent_list

    def output_bt_list(self, behavior_libs):
        """Return a list of ``BehaviorTree`` objects, one per agent."""
        return [
            agent.output_bt(behavior_libs[i])
            for i, agent in enumerate(self._require_planned())
        ]

    def output_pruned_bt_list(self, behavior_libs):
        """Return per-agent BTs with composite-action branches pruned."""
        return [
            agent.output_pruned_bt(behavior_libs[i])
            for i, agent in enumerate(self._require_planned())
        ]

    def get_btml_list(self):
        """Return a list of ``BTML`` objects, one per agent (rebuilds them)."""
        btml_list = []
        for agent in self._require_planned():
            agent.create_btml()
            btml_list.append(agent.btml)
        return btml_list
