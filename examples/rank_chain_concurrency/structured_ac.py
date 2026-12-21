"""Structured tasks of exp_psi_is_efficiency under both selectors of sigma^Psi.

Same 1440 instances (3 structures, 4/8/12 robots, homogeneity grid, 20
capability assignments) and planner as exp_psi_is_efficiency.py.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.structured_ac \
        --out-dir outputs/structured_ac_20261203
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from examples.paper_reproduction.repro.exp_psi_is_efficiency import (
    DOMAINS, P_LIST, ROBOT_GROUPS, make_case)
from .evidence import check_execution, provenance
from .executor import simulate
from .ranked import PlanningTimeout, RankedPolicy

RULES = ("serial", "pred_progress", "pred_noprogress", "psi_action_candidates",
         "noprogress_action_candidates", "psi_is", "bt_gate", "bt_gate_is")
GUARANTEED = ("serial", "pred_progress", "psi_action_candidates", "psi_is")
KEEP = ("success", "reason", "makespan", "bound", "progress_rejections", "invariant_violations",
        "leader_target_missed", "roa_violations", "commit_pre_violations", "goal_lost",
        "max_parallel", "leader_ranks_strictly_decreasing")


def job(j):
    domain, n, p, assignment = j
    row = dict(domain=domain, n_robots=n, p=round(p, 4), assignment=assignment, results={})
    try:
        case, durations = make_case(domain, n, p, assignment)
        policy = RankedPolicy(case, time_limit=20.0)
    except PlanningTimeout as error:
        return dict(row, status="planning_timeout", detail=str(error))
    row.update(status="planned", branches=len(policy.branches),
               rank_certificate=policy.rank_certificate)
    for rule in RULES:
        res = simulate(policy, durations, rule)
        try:
            check_execution(policy, durations, res, guaranteed=rule in GUARANTEED)
            replay = "ok"
        except AssertionError as error:
            replay = str(error)
        row["results"][rule] = {k: res[k] for k in KEEP} | dict(replay=replay)
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--assignments", type=int, default=20)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=meta, arguments={k: str(v) for k, v in vars(args).items()}), indent=2))
    jobs = [(d, n, p, a) for d, _, _ in DOMAINS for n in ROBOT_GROUPS
            for p in P_LIST[n] for a in range(args.assignments)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(job, jobs, chunksize=4))
    with (args.out_dir / "trials.jsonl").open("x") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    print(json.dumps(dict(attempts=len(rows),
                          planned=sum(r["status"] == "planned" for r in rows))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
