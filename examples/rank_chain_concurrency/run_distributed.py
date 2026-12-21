"""Experiment driver for distributed admission under bounded message delay.

Usage (from the repo root)::

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.run_distributed \
        --out outputs/distributed_admission/run.json

Experiments
-----------
E1  delta sweep              safety and liveness against message delay
E2  loss sweep               safety under message loss, and its liveness cost
E3  concurrency cost         parallelism lost relative to the centralised rule
E4  ablation: naive view     drop the sound under-approximation
E5  ablation: no witness lease   drop the lease protecting the witness guard
E6  ablation: no freshness   drop rule D0
E7  centralised comparison   same tasks under the centralised scheduler

Every run audits the same guarantees: lease exclusivity, ceiling descent,
witness validity at the leader commit, real preconditions at start and at
commit, ROA membership, goal retention, and the bound
``q * (2 * d_max + delta)``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from examples.concurrency_discrimination.model import (
    all_cases, minimal_domain_cases,
)
from examples.rank_chain_concurrency.distributed import (
    DISTRIBUTED_RULES, simulate_distributed,
)
from examples.rank_chain_concurrency.ranked import RankedPolicy
from examples.rank_chain_concurrency.tasks import random_case

SAFETY_KEYS = ("lease_exclusivity_violations", "witness_violations",
               "ceiling_violations", "commit_pre_violations",
               "start_pre_violations", "roa_violations", "goal_lost")


def build_policies(n_random: int = 6, robots: tuple[int, ...] = (3, 4)):
    cases = list(all_cases()) + list(minimal_domain_cases())
    for seed in range(n_random):
        for r in robots:
            cases.append(random_case(seed, r, literals=10, witness=6))
    out = []
    for case in cases:
        try:
            out.append((case, RankedPolicy(case, time_limit=20.0)))
        except Exception as exc:                       # pragma: no cover
            print(f"  skip {case.name}: {type(exc).__name__}", file=sys.stderr)
    return out


def run_group(policies, *, delta: int, loss: float, rule: str,
              seed: int = 0) -> dict[str, Any]:
    """Run one configuration over every policy and aggregate."""
    agg: dict[str, Any] = dict(runs=0, success=0, strict=0, bound_exceeded=0,
                              makespan_sum=0, makespan_n=0,
                              max_parallel=0, busy_ticks=0,
                              continuation_destroyed=0, stalled=0)
    for key in SAFETY_KEYS:
        agg[key] = 0
    per_case = []
    for case, policy in policies:
        durations = {a.name: 1 for a in case.actions}
        r = simulate_distributed(policy, durations, delta=delta, loss=loss,
                                 seed=seed, rule=rule)
        agg["runs"] += 1
        agg["success"] += int(r["success"])
        agg["strict"] += int(r["leader_ranks_strictly_decreasing"])
        agg["bound_exceeded"] += r["bound_exceeded"]
        agg["max_parallel"] = max(agg["max_parallel"], r["max_parallel"])
        agg["busy_ticks"] += r["busy_ticks"]
        agg["continuation_destroyed"] += r["continuation_destroyed"]
        agg["stalled"] += int(r["reason"] == "stalled")
        if r["makespan"] is not None:
            agg["makespan_sum"] += r["makespan"]
            agg["makespan_n"] += 1
        for key in SAFETY_KEYS:
            agg[key] += r[key]
        per_case.append(dict(case=case.name, robots=case.robots,
                             success=r["success"], reason=r["reason"],
                             makespan=r["makespan"],
                             leader_ranks=r["leader_ranks"],
                             admitted=r["admitted"],
                             bound=r["bound"],
                             bound_exceeded=r["bound_exceeded"],
                             continuation_destroyed=r["continuation_destroyed"],
                             **{k: r[k] for k in SAFETY_KEYS}))
    agg["mean_makespan"] = (agg["makespan_sum"] / agg["makespan_n"]
                            if agg["makespan_n"] else None)
    agg["safety_violations"] = sum(agg[k] for k in SAFETY_KEYS)
    return dict(aggregate=agg, per_case=per_case)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="outputs/distributed_admission/run.json")
    ap.add_argument("--deltas", type=int, nargs="*", default=[0, 1, 2, 4])
    ap.add_argument("--losses", type=float, nargs="*", default=[0.0, 0.1, 0.3])
    ap.add_argument("--n-random", type=int, default=6)
    args = ap.parse_args()

    policies = build_policies(args.n_random)
    print(f"policies: {len(policies)}")
    result: dict[str, Any] = dict(
        n_policies=len(policies), e1_delta={}, e2_loss={}, e4_ablations={})

    # E1 / E4-E6: delta sweep crossed with every rule
    for delta in args.deltas:
        print(f"\n=== E1/E4-E6  delta={delta} ===")
        print(f"{'rule':32s} {'succ':>5s} {'strict':>7s} {'safety':>7s} "
              f"{'stall':>6s} {'destroy':>8s} {'mk':>6s} {'exc':>5s}")
        for rule in DISTRIBUTED_RULES:
            g = run_group(policies, delta=delta, loss=0.0, rule=rule)
            a = g["aggregate"]
            result["e1_delta"].setdefault(rule, {})[str(delta)] = g
            mk = a["mean_makespan"]
            print(f"{rule:32s} {a['success']:5d} {a['strict']:7d} "
                  f"{a['safety_violations']:7d} {a['stalled']:6d} "
                  f"{a['continuation_destroyed']:8d} "
                  f"{(mk if mk is not None else float('nan')):6.1f} "
                  f"{a['bound_exceeded']:5d}")

    # E2: loss sweep at a fixed delay, full protocol only
    for loss in args.losses:
        if loss == 0.0:
            continue
        g = run_group(policies, delta=1, loss=loss, rule="distributed")
        result["e2_loss"][str(loss)] = g
        a = g["aggregate"]
        print(f"\n=== E2  loss={loss} ===  succ={a['success']}/{a['runs']} "
              f"safety={a['safety_violations']} stall={a['stalled']} "
              f"mk={a['mean_makespan']}")

    out = args.out
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w") as fh:
        json.dump(result, fh, indent=1, default=str)
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
