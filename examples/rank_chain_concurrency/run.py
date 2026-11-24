"""Experiments for rank-chain protected concurrent execution.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.run \
        --out outputs/rank_chain_concurrency/run.json

Suites
------
matrix   the 48 failure-free cells of the 144-task factorial matrix, with the
         matrix durations and with random per-action durations in [1, 3].
random   random STRIPS tasks with planted witnesses (tasks.py).
comm     rank_chain under intention-message delay and loss.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

from core.btp.rank_chain import rank_chain_stats
from examples.tro_unified_benchmark.cases import matrix
from .executor import RULES, simulate
from .ranked import PlanningTimeout, RankedPolicy
from .tasks import random_case


def hetero(case, seed: int) -> dict[str, int]:
    rng = random.Random(seed)
    return {a.name: rng.randint(1, 3) for a in case.actions}


def strip(res: dict) -> dict:
    out = {k: v for k, v in res.items() if k != "events"}
    out["leader_ranks"] = len(res["leader_ranks"])
    out["phase_ranks"] = len(res["phase_ranks"])
    return out


def plan(case, limit: float):
    try:
        policy = RankedPolicy(case, time_limit=limit)
    except PlanningTimeout:
        return None, "planning_timeout"
    except AssertionError as error:
        return None, f"assertion: {error}"
    if not policy.in_roa(case.start):
        return None, "start_outside_roa"
    return policy, "ok"


def run_rules(policy, durations, rules=RULES) -> dict:
    return {r: strip(simulate(policy, durations, r)) for r in rules}


def suite_matrix(limit: float, log) -> list[dict]:
    rows = []
    for trial in matrix():
        if trial.factors["fault"] != "none":
            continue
        case = trial.case
        policy, status = plan(case, limit)
        row = dict(suite="matrix", name=case.name, factors=trial.factors, status=status)
        if policy is not None:
            row.update(branches=len(policy.branches), planning_seconds=policy.planning_seconds,
                       uniform=run_rules(policy, trial.durations),
                       hetero=run_rules(policy, hetero(case, 0)))
        rows.append(row)
        log(f"matrix {case.name} {status} "
            + (" ".join(f"{r}:{row['hetero'][r]['makespan']}" for r in RULES)
               if policy is not None else ""))
    return rows


RANDOM_SETTINGS = {
    "mild": dict(),
    "interfering": dict(literals=6, distractors=10, delete=0.7, dup=0.8),
    "dense": dict(literals=6, distractors=14, delete=0.8, dup=1.0, witness=5),
}


def suite_random(count: int, limit: float, log) -> list[dict]:
    rows = []
    for setting, kwargs in RANDOM_SETTINGS.items():
        for seed in range(count):
            robots = 2 + seed % 3
            case = random_case(seed, robots, **kwargs)
            policy, status = plan(case, limit)
            row = dict(suite="random", setting=setting, name=case.name, robots=robots,
                       status=status)
            if policy is not None:
                row.update(branches=len(policy.branches),
                           hetero=run_rules(policy, hetero(case, seed)))
            rows.append(row)
        log(f"random {setting} done")
    return rows


def suite_comm(policies, delays, losses, seeds, log) -> list[dict]:
    rows = []
    for name, policy, durations in policies:
        base = simulate(policy, durations, "serial")["makespan"]
        for delay in delays:
            for loss in losses:
                for seed in range(seeds if loss else 1):
                    res = strip(simulate(policy, durations, "rank_chain",
                                         delay=delay, loss=loss, seed=seed))
                    rows.append(dict(suite="comm", name=name, serial_makespan=base, **res))
        log(f"comm {name}")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--random", type=int, default=3000)
    ap.add_argument("--limit", type=float, default=30.0)
    ap.add_argument("--random-limit", type=float, default=5.0)
    args = ap.parse_args(argv)
    out = Path(args.out)
    if out.exists():
        print(f"refusing to overwrite {out}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()

    def log(msg: str) -> None:
        print(f"[{time.time()-started:7.1f}s] {msg}", flush=True)

    rows = suite_matrix(args.limit, log)
    rows += suite_random(args.random, args.random_limit, log)
    comm_inputs = []
    for row in rows:
        if row["suite"] == "matrix" and row["status"] == "ok" and row["factors"]["robots"] >= 4 \
                and row["factors"]["coupling"] == "free":
            trial = next(t for t in matrix() if t.case.name == row["name"])
            comm_inputs.append((row["name"], RankedPolicy(trial.case, time_limit=args.limit),
                                hetero(trial.case, 0)))
    rows += suite_comm(comm_inputs, (0, 1, 2, 4), (0.0, 0.2, 0.5), 5, log)
    out.write_text(json.dumps(dict(rules=RULES, rows=rows,
                                   rank_chain_checks=rank_chain_stats(),
                                   seconds=time.time() - started), indent=1))
    log(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
