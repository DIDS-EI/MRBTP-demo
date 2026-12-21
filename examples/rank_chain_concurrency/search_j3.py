"""Search small two-robot tasks for a violation of the failure-robustty invariant (J3).

(J3) asks that, at the admission of an action ``b``, every state reached by
letting at most ``f`` of the previously running actions fail stays inside
``R_Phi``.  A violation is a counterexample to the paper's implicit claim that
the restart state after a failure is always in ``R_Phi``; it is what would
motivate adding the (J3) test.

Hand construction runs into a structural obstacle: a literal that reaches the
leader's guard through the carried-literal mechanism (``t_L \\ add(a_L)``)
propagates down the rank chain to the goal, and a non-leader deleting it is
then rejected by the progress test.  So the search is randomised.

Usage::

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.search_j3 \
        --trials 4000 --f 1
"""
from __future__ import annotations

import argparse
import itertools
import random
import sys
from collections import deque

from examples.concurrency_discrimination.model import Action, Case, State
from examples.rank_chain_concurrency.failure_robust import simulate_robust
from examples.rank_chain_concurrency.ranked import RankedPolicy


def random_action(rng: random.Random, robot: int, lits: list[str],
                  idx: int, force_add: frozenset[str] = frozenset()) -> Action:
    pool = lits[:]
    pre = frozenset(rng.sample(pool, rng.randint(1, 2)))
    rest = [l for l in pool if l not in pre and l not in force_add]
    add = set(rng.sample(rest, rng.randint(0, 1))) if rest else set()
    add |= set(force_add)
    rest2 = [l for l in pool if l not in add]
    dele = frozenset(rng.sample(rest2, rng.randint(0, 1))) if rest2 else frozenset()
    return Action(f"Step(r{robot},A{idx})", robot, pre, frozenset(add), dele)


def find_witness(actions: tuple[Action, ...], start: State,
                 goal: State) -> tuple[str, ...] | None:
    """Shortest serial plan from ``start`` to a state containing ``goal``."""
    lookup = {a.name: a for a in actions}
    seen = {start}
    queue = deque([(start, ())])
    while queue:
        state, plan = queue.popleft()
        if goal <= state:
            return plan
        if len(plan) >= 6:
            continue
        for a in actions:
            if not a.pre <= state:
                continue
            nxt = (state - a.delete) | a.add
            if nxt in seen:
                continue
            seen.add(nxt)
            queue.append((nxt, plan + (a.name,)))
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=2000)
    ap.add_argument("--f", type=int, default=1)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    lits = ["P(P)", "P(Q)", "P(R)", "P(S)", "P(T)"]
    goal = frozenset({"P(G)"})
    built = 0
    with_policy = 0
    with_non_leader = 0
    hits: list[dict] = []

    for trial in range(args.trials):
        n_act = rng.randint(3, 6)
        goal_idx = rng.randrange(n_act)
        actions = tuple(
            random_action(rng, i % 2, lits, i,
                          goal if i == goal_idx else frozenset())
            for i in range(n_act))
        if len({a.name for a in actions}) != len(actions):
            continue
        if any(a.add & a.delete for a in actions):
            continue
        start = frozenset(rng.sample(lits, rng.randint(1, 3)))
        witness = find_witness(actions, start, goal)
        if witness is None:
            continue
        built += 1
        try:
            case = Case(f"t{trial}", actions, start, goal, witness,
                        start, "search")
            policy = RankedPolicy(case, time_limit=10.0)
        except Exception:
            continue
        with_policy += 1
        durations = {a.name: 1 for a in actions}
        try:
            r = simulate_robust(policy, durations, variant="none",
                                f=args.f)
        except Exception:
            continue
        if r["non_leader_admissions"] == 0:
            continue
        with_non_leader += 1
        if r["j3_violations"] > 0:
            hits.append(dict(
                trial=trial, case=case.name,
                j3=r["j3_violations"],
                j3_leader=r["j3_violations_leader"],
                j3_non_leader=r["j3_violations_non_leader"],
                non_leader=r["non_leader_admissions"],
                start=sorted(start),
                actions=[(a.name, sorted(a.pre), sorted(a.add),
                          sorted(a.delete)) for a in actions],
                witness=witness,
                branches=[(b.index, b.robot, b.rank, sorted(b.guard),
                           sorted(b.target), b.action.name)
                          for b in policy.branches],
                events=r["events"],
            ))
            print(f"HIT trial={trial} j3={r['j3_violations']} "
                  f"L={r['j3_violations_leader']} "
                  f"NL={r['j3_violations_non_leader']} "
                  f"non_leader={r['non_leader_admissions']}")

    print()
    print(f"trials={args.trials}  built={built}  with_policy={with_policy}  "
          f"with_non_leader={with_non_leader}  hits={len(hits)}")
    if hits:
        h = min(hits, key=lambda x: x["j3"])
        print("\n--- smallest hit ---")
        print(f"start   : {h['start']}")
        print(f"witness : {h['witness']}")
        for a in h["actions"]:
            print(f"  {a[0]:20s} pre={a[1]} add={a[2]} del={a[3]}")
        print("branches:")
        for b in h["branches"]:
            print(f"  idx={b[0]} r{b[1]} rank={b[2]} guard={b[3]} "
                  f"target={b[4]} act={b[5]}")
        print("events:")
        for e in h["events"]:
            print("   ", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
