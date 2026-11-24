"""Time every evaluation stage of a few tasks.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.mr_bench.profile_task n=24 W=3
"""
from __future__ import annotations

import sys
import time

from examples.rank_chain_concurrency.executor import simulate
from examples.rank_chain_concurrency.ranked import PlanningTimeout, RankedPolicy
from .descriptors import describe
from .evaluate import RULES, bt_expansion
from .generator import build
from .space import config


def _parse(items):
    out = {}
    for item in items:
        key, value = item.split("=")
        try:
            out[key] = float(value) if "." in value else int(value)
        except ValueError:
            out[key] = value
    return out


def main(argv=None) -> int:
    overrides = _parse(argv if argv is not None else sys.argv[1:])
    cfg = config(**overrides)
    for seed in range(3):
        times = {}
        t = time.time()
        task = build(cfg, seed)
        times["gen"] = time.time() - t
        t = time.time()
        desc, _ = describe(task)
        times["desc"] = time.time() - t
        t = time.time()
        try:
            policy = RankedPolicy(task.case, time_limit=10)
            status = policy.termination_reason
        except PlanningTimeout:
            policy, status = None, "timeout"
        times["crosstree"] = time.time() - t
        t = time.time()
        bt_expansion(task.case, 1.0)
        times["bte"] = time.time() - t
        if policy is not None and status == "start_reached":
            for rule in RULES:
                t = time.time()
                simulate(policy, task.durations, rule)
                times[rule] = time.time() - t
        print(overrides, seed, status, task.meta["actions"], desc["states"],
              {k: round(v, 2) for k, v in times.items()}, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
