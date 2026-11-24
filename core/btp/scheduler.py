"""Prioritized switching scheduler sigma_rho.

The soundness guarantee of MRBTP (Proposition "sound" in the paper
appendix) holds for serialized execution under this scheduler, not for
free-running per-robot ticking:

    Whenever no action is running, sigma_rho
      (i)   dispatches nothing if the goal holds;
      (ii)  otherwise dispatches the action of a valid branch with the
            smallest rank, breaking ties by (robot index, attachment order);
      (iii) dispatches nothing if no branch is valid.

A branch is one ``Sequence(guard, action)`` produced while expanding its
target condition c; its rank is kappa(c), the index of the first expansion
of c in the planner's search. Every branch with target c != goal "prepares"
a branch of strictly smaller rank (the one that generated c), so each
dispatch strictly decreases the smallest valid rank until the goal holds.
Ranks cross tree boundaries, which is why a fixed priority among robots,
or independent per-robot ticking, can livelock where sigma_rho cannot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple


@dataclass(frozen=True)
class Branch:
    guard: FrozenSet[str]
    action: str
    target: FrozenSet[str]
    agent_id: int
    rank: int
    position: int
    model: Any = field(default=None, compare=False, repr=False)

    @property
    def priority(self) -> Tuple[int, int, int]:
        return (self.rank, self.agent_id, self.position)


@dataclass
class Dispatch:
    branch: Branch
    state_before: FrozenSet[str]
    state_after: FrozenSet[str]


@dataclass
class ScheduleResult:
    success: bool
    final_state: FrozenSet[str]
    dispatches: List[Dispatch]
    reason: str  # "goal" | "no_valid_branch" | "max_dispatches"


class PrioritizedSwitchingScheduler:
    """sigma_rho over the branches of a planned multi-robot BT set."""

    def __init__(self, goal: Iterable[str], branches: Iterable[Branch]):
        self.goal: FrozenSet[str] = frozenset(goal)
        self.branches: List[Branch] = sorted(branches, key=lambda b: b.priority)

    @classmethod
    def from_planner(cls, planner) -> "PrioritizedSwitchingScheduler":
        """Build sigma_rho from a finished ``MABTP`` / ``MAOBTP`` run."""
        if planner.planned_agent_list is None or planner.goal is None:
            raise RuntimeError("planning must run before building the scheduler")
        branches = []
        for agent in planner.planned_agent_list:
            models: Dict[str, Any] = {a.name: a for a in agent.action_list}
            for position, (guard, action, target) in enumerate(agent.branches):
                branches.append(Branch(
                    guard=guard,
                    action=action,
                    target=target,
                    agent_id=agent.id,
                    rank=planner.expansion_order[target],
                    position=position,
                    model=models[action],
                ))
        return cls(planner.goal, branches)

    def valid_branches(self, state: Iterable[str]) -> List[Branch]:
        state = frozenset(state)
        return [b for b in self.branches if b.guard <= state]

    def min_valid_rank(self, state: Iterable[str]) -> Optional[int]:
        """mu(s): smallest rank of a valid branch, or ``None`` if none is valid."""
        state = frozenset(state)
        for b in self.branches:
            if b.guard <= state:
                return b.rank
        return None

    def in_region_of_attraction(self, state: Iterable[str]) -> bool:
        """``True`` iff ``state`` lies in R_Phi = {g holds} U union of D(b)."""
        state = frozenset(state)
        return self.goal <= state or self.min_valid_rank(state) is not None

    def select(self, state: Iterable[str]) -> Optional[Branch]:
        """The branch sigma_rho dispatches in ``state`` (``None`` = dispatch nothing)."""
        state = frozenset(state)
        if self.goal <= state:
            return None
        for b in self.branches:
            if b.guard <= state:
                return b
        return None

    def run_symbolic(self, start: Iterable[str],
                     max_dispatches: Optional[int] = None) -> ScheduleResult:
        """Execute under the deterministic, atomic, serialized STRIPS semantics.

        ``max_dispatches`` defaults to mu(s0) + 1, the bound of the
        soundness proof; ending with reason "max_dispatches" under the
        default means the guarantee was violated.
        """
        state = frozenset(start)
        if max_dispatches is None:
            mu = self.min_valid_rank(state)
            max_dispatches = (mu if mu is not None else 0) + 1
        dispatches: List[Dispatch] = []
        for _ in range(max_dispatches):
            if self.goal <= state:
                return ScheduleResult(True, state, dispatches, "goal")
            b = self.select(state)
            if b is None:
                return ScheduleResult(False, state, dispatches, "no_valid_branch")
            model = b.model
            if not frozenset(model.pre) <= state:
                raise AssertionError(f"guard of {b.action} holds but its precondition does not")
            nxt = (state | frozenset(model.add)) - frozenset(model.del_set)
            dispatches.append(Dispatch(b, state, nxt))
            state = nxt
        if self.goal <= state:
            return ScheduleResult(True, state, dispatches, "goal")
        return ScheduleResult(False, state, dispatches, "max_dispatches")


__all__ = ["Branch", "Dispatch", "ScheduleResult", "PrioritizedSwitchingScheduler"]
