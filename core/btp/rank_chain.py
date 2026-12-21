"""Run-time check of the rank-chain invariant (paper Proposition "k-loop").

The soundness proof of sigma_rho and the concurrent FTS theorem use only
three properties of the planned branch set Phi:

(V1) every branch ``b = Sequence(c_b, a_b)`` has a rank ``rho(b)``, the
     expansion index of its target ``t_b``, and the goal has rank 0;
(V2) each branch is a STRIPS regression step: ``t_b & del(a_b) == {}``,
     ``t_b & (pre(a_b) | (add(a_b) - del(a_b))) != {}`` and
     ``c_b == pre(a_b) | (t_b - add(a_b))`` (Lemma "ta");
(V3) every branch with ``t_b != g`` has a branch ``b'`` with guard ``t_b``
     and ``rho(b') < rho(b)``.

(V4) If the search reports success, the start lies in the region of
     attraction ``R_Phi`` (the goal or some guard holds in it).

The implementations differ from Algorithm 2 in *where* they prune
(per-agent ``has_no_subset`` on accepted premises, a snapshot of it, a
dequeue-time strict-subset test, conflict filters) and in the worklist
discipline (FIFO or cost heap). The lemma in the paper appendix shows that
none of this affects (V1)-(V4); this module checks them on every plan, so
an implementation change that breaks them fails loudly instead of silently
producing trees the theorems do not cover.

The check is on by default. Set ``MRBTP_RANK_CHAIN_CHECK=0`` to disable it
(e.g. for timing-only runs). ``rank_chain_stats()`` returns how many plans
and branches were checked in the current process.
"""

from __future__ import annotations

import atexit
import json
import os
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

_STATS: Counter = Counter()


def audit_log_path() -> str:
    return os.environ.get("MRBTP_RANK_CHAIN_AUDIT", "")


def _flush_audit() -> None:
    path = audit_log_path()
    if not path or not _STATS:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pid": os.getpid(), **dict(_STATS)}) + "\n")
    except OSError:
        pass


atexit.register(_flush_audit)


class RankChainViolation(AssertionError):
    """A planned branch set violates (V1)-(V4)."""


@dataclass(frozen=True)
class RankChainReport:
    planner: str
    branches: int
    targets: int
    max_chain_length: int
    start_in_roa: Optional[bool]


def enabled() -> bool:
    return os.environ.get("MRBTP_RANK_CHAIN_CHECK", "1") not in ("0", "false", "False", "")


def rank_chain_stats() -> Dict[str, int]:
    """Counts accumulated in this process: plans, branches, solved plans checked for (V4)."""
    return dict(_STATS)


def reset_rank_chain_stats() -> None:
    _STATS.clear()


Record = Tuple[int, int, FrozenSet[str], str, FrozenSet[str], Any]


def _records(planner) -> List[Record]:
    """(robot, position, guard, action name, target, action model) of every branch."""
    out: List[Record] = []
    for agent in planner.planned_agent_list or ():
        models = {a.name: a for a in agent.action_list}
        for position, (guard, name, target) in enumerate(agent.branches):
            out.append((agent.id, position, frozenset(guard), name,
                        frozenset(target), models.get(name)))
    return out


def verify_rank_chain(planner, *, start: Optional[Iterable[str]] = None,
                      solved: Optional[bool] = None,
                      ranks: Optional[Dict[FrozenSet[str], int]] = None) -> RankChainReport:
    """Check (V1)-(V4) on a finished planner; raise ``RankChainViolation`` otherwise.

    ``ranks`` defaults to ``planner.expansion_order``. ``solved`` defaults to
    ``planner.termination_reason == "start_reached"``.
    """
    goal = frozenset(planner.goal)
    ranks = planner.expansion_order if ranks is None else ranks
    if start is None:
        start = getattr(planner, "start", None)
    if solved is None:
        solved = getattr(planner, "termination_reason", None) == "start_reached"
    name = type(planner).__name__
    records = _records(planner)

    if records and ranks.get(goal) != 0:
        raise RankChainViolation(f"{name}: goal has rank {ranks.get(goal)}, expected 0")

    by_guard: Dict[FrozenSet[str], int] = {}
    ranked: List[Tuple[int, Record]] = []
    for rec in records:
        robot, position, guard, action, target, model = rec
        if target not in ranks:                                           # (V1)
            raise RankChainViolation(
                f"{name}: target {sorted(target)} of {action} (robot {robot}) was never expanded")
        rank = ranks[target]
        if model is None:
            raise RankChainViolation(f"{name}: branch {action} has no action model")
        if model is not None:                                             # (V2)
            pre, add, dele = (frozenset(model.pre), frozenset(model.add),
                              frozenset(model.del_set))
            if target & dele:
                raise RankChainViolation(f"{name}: {action} deletes its target")
            if not target & (pre | (add - dele)):
                raise RankChainViolation(f"{name}: {action} is not relevant to its target")
            if guard != pre | (target - add):
                raise RankChainViolation(
                    f"{name}: guard of {action} is not pre | (target - add)")
        ranked.append((rank, rec))
        best = by_guard.get(guard)
        if best is None or rank < best:
            by_guard[guard] = rank

    depth: Dict[FrozenSet[str], int] = {goal: 0}
    max_len = 0
    for rank, rec in sorted(ranked, key=lambda x: x[0]):
        target = rec[4]
        if target != goal:                                                # (V3)
            parent_rank = by_guard.get(target)
            if parent_rank is None or parent_rank >= rank:
                raise RankChainViolation(
                    f"{name}: branch {rec[3]} (robot {rec[0]}, rank {rank}) has no "
                    f"lower-rank branch with guard {sorted(target)}")
        length = depth.get(target, 0) + 1
        guard = rec[2]
        if guard not in depth or length < depth[guard]:
            depth[guard] = length
        max_len = max(max_len, length)

    start_in_roa: Optional[bool] = None
    if start is not None:
        s0 = frozenset(start)
        start_in_roa = goal <= s0 or any(g <= s0 for g in by_guard)
        if solved and not start_in_roa:                                   # (V4)
            raise RankChainViolation(f"{name}: reported solved but s0 is not in R_Phi")

    _STATS["plans"] += 1
    _STATS["branches"] += len(records)
    if solved:
        _STATS["solved_plans"] += 1
    return RankChainReport(name, len(records), len({r[4] for r in records}),
                           max_len, start_in_roa)


def verify_exhausted_coverage(planner, *, allow_filter: bool = False) -> dict:
    """Check the regression-coverage certificate for an exhausted search.

    This is separate from ``verify_rank_chain``, is invalid at a budget cutoff,
    and checks whether every valid one-step regression (or every non-conflicting
    one when ``allow_filter=True``) of every accepted condition is covered by an
    accepted condition in ``H``.
    """
    if type(planner).__name__ not in ("MABTP", "MAOBTP") or not planner.queue_dedup:
        raise ValueError("coverage checker requires deduplicated MABTP or MAOBTP")
    if getattr(planner, "_single_expand_used", False):
        raise ValueError("single_expand division-of-labour mode is not search-complete")
    if planner.env is not None and not allow_filter:
        raise ValueError("domain-filtered coverage requires allow_filter=True")
    if planner.termination_reason != "frontier_exhausted":
        raise ValueError("coverage cannot be certified before frontier exhaustion")
    for agent in planner.planned_agent_list:
        for a in agent.action_list:
            if type(planner).__name__ == "MAOBTP" and float(a.cost) <= 0:
                raise ValueError("cost-heap coverage certificate requires strictly positive action costs")
    conditions = {frozenset(planner.goal)}
    for agent in planner.planned_agent_list:
        conditions.update(frozenset(c) for c in agent.expanded_condition_dict)
    if not conditions <= set(planner.expansion_order):
        raise RankChainViolation("accepted conditions were not all processed")
    checked = 0
    filtered = 0
    for target in conditions:
        for agent in planner.planned_agent_list:
            for a in agent.action_list:
                if target & a.del_set or not (target & ((a.pre | a.add) - a.del_set)):
                    continue
                premise = frozenset(a.pre | (target - a.add))
                if planner.env is not None and planner.env.check_conflict(premise):
                    filtered += 1
                    continue
                checked += 1
                if not any(c <= premise for c in conditions):
                    raise RankChainViolation(f"uncovered regression: {a.name}, {sorted(target)}")
    start = getattr(planner, "start", None)
    return dict(planner=type(planner).__name__,
                structure_sharing=bool(planner.structure_sharing),
                domain_filtered=planner.env is not None,
                conditions=len(conditions),
                checked_regressions=checked,
                filtered_regressions=filtered,
                coverage_verified=True,
                unsolvable_certified=(start is not None and
                                      not any(c <= frozenset(start) for c in conditions)))


def check_planner(planner, **kw) -> Optional[RankChainReport]:
    """Hook called at the end of every search loop; a no-op if disabled."""
    if not enabled():
        return None
    report = verify_rank_chain(planner, **kw)
    planner.rank_chain_report = report
    return report


__all__ = ["RankChainViolation", "RankChainReport", "verify_rank_chain", "check_planner",
           "rank_chain_stats", "reset_rank_chain_stats", "enabled", "audit_log_path"]
