"""Symbolic STRIPS fixtures shared by the sigma_rho regression tests."""

from __future__ import annotations

import contextlib
import io
import random
from collections import deque
from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from core.btp import MABTP, MAOBTP, PrioritizedSwitchingScheduler

F = frozenset


@dataclass
class Act:
    name: str
    pre: FrozenSet[str]
    add: FrozenSet[str]
    del_set: FrozenSet[str]
    cost: float = 1


def act(name: str, pre: str = "", add: str = "", dl: str = "") -> Act:
    """One-letter literals: ``act("a", pre="p", add="q", dl="p")``."""
    return Act(name, F(pre), F(add), F(dl))


def plan(robots: Sequence[Sequence[Act]], start, goal, planner: str = "fifo",
         single_expand: bool = False, structure_sharing: bool = False):
    """Run MABTP ("fifo") or MAOBTP ("optimal") silently; return (planner, sigma_rho)."""
    start, goal = F(start), F(goal)
    with contextlib.redirect_stdout(io.StringIO()):
        if planner == "fifo":
            p = MABTP(start=start, structure_sharing=structure_sharing)
            p.planning(goal, [list(r) for r in robots])
        else:
            p = MAOBTP(start=start, structure_sharing=structure_sharing)
            p.bfs_planning(goal, [list(r) for r in robots], single_expand=single_expand)
    return p, PrioritizedSwitchingScheduler.from_planner(p)


def solvable(robots: Sequence[Sequence[Act]], start, goal) -> bool:
    """Breadth-first search over states: does any action sequence reach the goal?"""
    actions = [a for r in robots for a in r]
    start, goal = F(start), F(goal)
    queue, seen = deque([start]), {start}
    while queue:
        s = queue.popleft()
        if goal <= s:
            return True
        for a in actions:
            if a.pre <= s:
                t = (s | a.add) - a.del_set
                if t not in seen:
                    seen.add(t)
                    queue.append(t)
    return False


# --------------------------------------------------------------------------- #
# Free-running execution: every robot ticks its own tree in index order each
# round, as ``app.executor._step_all_agents`` does. The tick semantics mirror
# ``PlanningAgent.create_anytree``:
#   root / cross-tree node  = Fallback(condition, children...)
#   node with an action     = Sequence(Fallback(condition, children...) or
#                                      condition, action)
# --------------------------------------------------------------------------- #

def _tick_fallback(cond, children, s, models) -> Tuple[str, Optional[str]]:
    if cond <= s:
        return "S", None
    for child in children:
        status = _tick_node(child, s, models)
        if status[0] != "F":
            return status
    return "F", None


def _tick_node(node, s, models) -> Tuple[str, Optional[str]]:
    if node.action is None:
        return _tick_fallback(node.condition_set, node.children, s, models)
    if node.children:
        guard = _tick_fallback(node.condition_set, node.children, s, models)
    else:
        guard = ("S", None) if node.condition_set <= s else ("F", None)
    if guard[0] != "S":
        return guard
    return ("R", node.action) if models[node.action].pre <= s else ("F", None)


def run_free_running(planner, start, max_rounds: int = 60) -> Tuple[str, List[str]]:
    """Returns ("goal" | "deadlock" | "livelock", trace of executed actions)."""
    models: Dict[str, Act] = {a.name: a for ag in planner.planned_agent_list
                              for a in ag.action_list}
    goal, s = planner.goal, F(start)
    seen, trace = set(), []
    for _ in range(max_rounds):
        moved = False
        for agent in planner.planned_agent_list:
            if goal <= s:
                return "goal", trace
            root = agent.goal_condition
            _, name = _tick_fallback(root.condition_set, root.children, s, models)
            if name is not None:
                a = models[name]
                s = (s | a.add) - a.del_set
                moved = True
                trace.append(name)
        if goal <= s:
            return "goal", trace
        if not moved:
            return "deadlock", trace
        if s in seen:
            return "livelock", trace
        seen.add(s)
    return "livelock", trace


# --------------------------------------------------------------------------- #
# Random problems
# --------------------------------------------------------------------------- #

LITERALS = "pqrstuvw"
GOAL = F("h")


def random_problem(rng: random.Random):
    """2-3 robots, 1-3 actions each, over 8 literals plus the goal literal h."""
    def rand_act(i: int, j: int) -> Act:
        pre = F(rng.sample(LITERALS, rng.randint(0, 2)))
        add = F(rng.sample([x for x in LITERALS + "h" if x not in pre], rng.randint(1, 2)))
        dl = F(rng.sample([x for x in LITERALS if x not in add], rng.randint(0, 2)))
        return Act(f"r{i}a{j}", pre, add, dl)

    robots = [[rand_act(i, j) for j in range(rng.randint(1, 3))]
              for i in range(rng.randint(2, 3))]
    start = F(rng.sample(LITERALS, rng.randint(0, 2)))
    return robots, start


def all_states():
    n = len(LITERALS)
    for mask in range(1 << n):
        yield F(LITERALS[k] for k in range(n) if mask >> k & 1)
