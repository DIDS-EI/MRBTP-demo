"""Calibrate the base point: CrossTree success rate and time per candidate.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.mr_bench.calibrate --seeds 20
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, median

from examples.rank_chain_concurrency.ranked import PlanningTimeout, RankedPolicy
from .generator import build
from .space import config

CANDIDATES = {
    "cur": dict(),
    "D2": dict(D=2),
    "D2W3": dict(D=2, W=3),
    "D2phi0": dict(D=2, phi=0),
    "D3phi0": dict(phi=0),
    "D3phi0r1": dict(phi=0, r=1),
    "D2K2": dict(D=2, K=2),
    "D2s3": dict(D=2, s=3),
    "D2lam1": dict(D=2, lam=1),
    "D2r4": dict(D=2, r=4),
    "D2n12": dict(D=2, n=12),
    "D2t1": dict(D=2, t=1),
}


def job(args):
    name, seed, limit = args
    task = build(config(**CANDIDATES[name]), seed)
    started = time.perf_counter()
    try:
        policy = RankedPolicy(task.case, time_limit=limit)
        ok = policy.termination_reason == "start_reached"
    except PlanningTimeout:
        ok = False
    return name, ok, time.perf_counter() - started, task.meta["actions"], task.meta["witness_len"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--limit", type=float, default=15.0)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args(argv)
    names = args.only or list(CANDIDATES)
    jobs = [(n, s, args.limit) for n in names for s in range(args.seeds)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(job, jobs))
    for n in names:
        rs = [r for r in rows if r[0] == n]
        print(json.dumps(dict(cand=n, cfg=CANDIDATES[n], success=mean(r[1] for r in rs),
                              success_10s=mean(r[1] and r[2] <= 10 for r in rs),
                              success_3s=mean(r[1] and r[2] <= 3 for r in rs),
                              median_s=round(median(r[2] for r in rs), 2),
                              actions=round(mean(r[3] for r in rs)),
                              witness=round(mean(r[4] for r in rs), 1))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
