"""RQ1: planning scalability in team and task size.

For each (team size, task size) cell the script generates grounded STRIPS
cases with a planted witness, plans them with the verified CrossTree loop, and
records planning time, expanded conditions, branch and BT-node counts, and
timeouts. Fast Downward A*(LM-cut) solves the same case with a wall-clock cap.
Unknown results are counted separately and never treated as unsolvable.

    .venv/bin/python -m examples.rank_chain_concurrency.scalability \
        --out outputs/rank_chain_concurrency/scalability.json --count 20
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from examples.mr_bench.search import Space, fd_optimal
from .evidence import provenance
from .ranked import PlanningTimeout, RankedPolicy
from .tasks import random_case

TEAMS = (2, 4, 8, 16, 32)
SIZES = {
    "small": dict(literals=8, witness=4, distractors=6),
    "medium": dict(literals=12, witness=6, distractors=10),
    "large": dict(literals=16, witness=8, distractors=14),
}


def btml_nodes(policy) -> int:
    total = 0
    for btml in policy.planner.get_btml_list():
        stack = [btml.anytree_root]
        while stack:
            node = stack.pop()
            if node is None:
                continue
            total += 1
            stack.extend(node.children)
    return total


def case_for(seed: int, robots: int, size: dict):
    return random_case(seed, robots, literals=size["literals"],
                       witness=size["witness"], distractors=size["distractors"],
                       dup=0.5, delete=0.5)


def run_case(seed: int, robots: int, size_name: str, limit: float,
             fd_limit: float) -> dict:
    size = SIZES[size_name]
    case = case_for(seed, robots, size)
    row = dict(seed=seed, robots=robots, size=size_name, actions=len(case.actions),
               literals=len(set(case.start) | set(case.goal) |
                            set().union(*(a.pre | a.add | a.delete for a in case.actions))))
    started = time.perf_counter()
    try:
        policy = RankedPolicy(case, time_limit=limit)
        row.update(ct_status="ok", ct_seconds=policy.planning_seconds,
                   expanded=policy.expanded, branches=len(policy.branches),
                   btml_nodes=btml_nodes(policy), rank_certificate=policy.rank_certificate)
    except PlanningTimeout:
        row.update(ct_status="timeout", ct_seconds=time.perf_counter() - started,
                   expanded=None, branches=None, btml_nodes=None)
    except AssertionError as error:
        row.update(ct_status=f"assertion:{error}", ct_seconds=time.perf_counter() - started,
                   expanded=None, branches=None, btml_nodes=None)
    space = Space(case.actions, case.start, case.goal)
    fd = fd_optimal(space, case.start, case.goal, timeout=fd_limit)
    row.update(fd_status=fd["status"], fd_seconds=fd["seconds"], fd_h=fd["h"])
    return row


def quantile(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    ys = sorted(xs)
    return ys[min(len(ys) - 1, int(q * (len(ys) - 1)))]


def summarize(rows: list[dict]) -> dict:
    out = {}
    for robots in TEAMS:
        for size in SIZES:
            subset = [r for r in rows if r["robots"] == robots and r["size"] == size]
            ok = [r for r in subset if r["ct_status"] == "ok"]
            fd = [r for r in subset if r["fd_status"] == "solved"]
            out[f"n{robots}_{size}"] = dict(
                n=len(subset), ct_ok=len(ok),
                ct_timeout=sum(r["ct_status"] == "timeout" for r in subset),
                ct_assert=sum(str(r["ct_status"]).startswith("assertion") for r in subset),
                ct_p50=round(quantile([r["ct_seconds"] for r in ok], .5), 3),
                ct_p90=round(quantile([r["ct_seconds"] for r in ok], .9), 3),
                expanded=round(statistics.mean(r["expanded"] for r in ok), 1) if ok else None,
                branches=round(statistics.mean(r["branches"] for r in ok), 1) if ok else None,
                btml_nodes=round(statistics.mean(r["btml_nodes"] for r in ok), 1) if ok else None,
                fd_solved=len(fd),
                fd_p50=round(quantile([r["fd_seconds"] for r in fd], .5), 3),
                fd_p90=round(quantile([r["fd_seconds"] for r in fd], .9), 3))
    return out


def pooled_summary(rows: list[dict]) -> dict:
    out = {}
    for robots in sorted({r["robots"] for r in rows}):
        subset = [r for r in rows if r["robots"] == robots]
        ok = [r for r in subset if r["ct_status"] == "ok"]
        fd = [r for r in subset if r["fd_status"] == "solved"]
        out[str(robots)] = dict(
            attempts=len(subset), ct_solved=len(ok), fd_solved=len(fd),
            ct_p50_s=quantile([r["ct_seconds"] for r in ok], .5) if ok else None,
            ct_p90_s=quantile([r["ct_seconds"] for r in ok], .9) if ok else None,
            fd_p50_s=quantile([r["fd_seconds"] for r in fd], .5) if fd else None,
            fd_p90_s=quantile([r["fd_seconds"] for r in fd], .9) if fd else None,
            expanded=statistics.mean(r["expanded"] for r in ok) if ok else None,
            branches=statistics.mean(r["branches"] for r in ok) if ok else None,
            btml_nodes=statistics.mean(r["btml_nodes"] for r in ok) if ok else None,
            optimal_length_min=min((r["fd_h"] for r in fd), default=None),
            optimal_length_max=max((r["fd_h"] for r in fd), default=None))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--limit", type=float, default=10.0)
    ap.add_argument("--fd-limit", type=float, default=5.0)
    args = ap.parse_args(argv)
    out = Path(args.out)
    if out.exists():
        print(f"refusing to overwrite {out}", file=sys.stderr)
        return 2
    started, rows = time.time(), []
    for robots in TEAMS:
        for size in SIZES:
            for seed in range(args.count):
                rows.append(run_case(1000 + seed, robots, size, args.limit,
                                     args.fd_limit))
            print(f"[{time.time()-started:6.1f}s] n={robots} {size}", flush=True)
    report = dict(provenance=provenance(), teams=list(TEAMS), sizes=list(SIZES), rows=rows,
                  total_attempts=len(rows), pooled=pooled_summary(rows),
                  quantile_definition="sorted samples at floor(q*(N-1))",
                  summary=summarize(rows), seconds=time.time() - started)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report["summary"], indent=1))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
