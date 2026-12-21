"""Re-run the structure efficiency study under σΨ and σΨ+IS.

The old Figure 7/Table V used the conference BT+gate intention-sharing
runtime, which has no progress guarantee. This script uses the same 20
capability assignments and the same three structures, but evaluates the
atomic execution layer:

  serial        σρ (one action at a time);
  sigma_psi     σΨ without an intention-sharing selection heuristic;
  sigma_psi_is  σΨ where each robot ticks its planned BT on the predicted
                state before applying the σΨ admission test;
  bt_gate_is    BT+gate with intention sharing, no σΨ guarantee.

FP=0 is deterministic within a fixed assignment. --out-dir is required and
must be new. Every attempted assignment is saved to trials.jsonl, including
planning timeouts; summary.json/cells.csv separate planning coverage from
conditional execution success. At p=1 assignments are identical, not
independent task repetitions. Intervals describe within-cell allocation
variability only, not the distribution of task structures.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parents[3]))
sys.path.insert(0, str(_HERE.parents[1]))

from examples.concurrency_discrimination.model import Action as ModelAction  # noqa: E402
from examples.concurrency_discrimination.model import Case                   # noqa: E402
from examples.mr_bench.search import Space                                  # noqa: E402
from examples.rank_chain_concurrency.executor import simulate               # noqa: E402
from examples.rank_chain_concurrency.ranked import PlanningTimeout, RankedPolicy  # noqa: E402
from repro.exp_robust_structures import DOMAINS, P_LIST, ROBOT_GROUPS, make_cell  # noqa: E402
from examples.rank_chain_concurrency.evidence import (                     # noqa: E402
    bootstrap_mean, check_execution, paired, provenance, wilson,
)

RULES = ("serial", "sigma_psi", "sigma_psi_is", "bt_gate_is")
ASSIGNMENT_SEED = 991


def make_case(domain: str, n: int, p: float, assignment: int) -> tuple[Case, dict]:
    rt = make_cell(domain, n, p, ASSIGNMENT_SEED + assignment)
    acts, durations = [], {}
    for robot, action_lists in enumerate(rt.action_lists):
        for a in action_lists:
            name = f"Step(r{robot},{a.name})"
            acts.append(ModelAction(name, robot, a.pre, a.add, a.del_set))
            durations[name] = int(a.duration)
    space = Space(acts, rt.start, rt.goal)
    witness = space.gbfs(cap=50000)
    if witness is None:
        raise ValueError("witness not found")
    case = Case(f"{domain}_n{n}_p{p:.3f}_a{assignment}", tuple(acts),
                rt.start, rt.goal, tuple(a.name for a in witness), rt.start,
                "paper structure cell converted to atomic STRIPS", team_size=n)
    return case, durations


def job(j):
    domain, n, p, assignment = j
    row = dict(domain=domain, n_robots=n, p=round(p, 4), assignment=assignment,
               assignment_seed=ASSIGNMENT_SEED + assignment, results={})
    try:
        case, durations = make_case(domain, n, p, assignment)
        policy = RankedPolicy(case, time_limit=20.0)
    except PlanningTimeout as error:
        return dict(row, status="planning_timeout", detail=str(error))
    except ValueError as error:
        return dict(row, status="input_or_witness_error", detail=str(error))
    if not policy.in_roa(case.start):
        return dict(row, status="start_outside_roa", rank_certificate=policy.rank_certificate)
    row.update(status="planned", rank_certificate=policy.rank_certificate,
               branches=len(policy.branches), planning_seconds=policy.planning_seconds)
    for rule, exec_rule in zip(RULES, ("serial", "pred_progress", "psi_is", "bt_gate_is")):
        res = simulate(policy, durations, exec_rule)
        res["replay"] = check_execution(policy, durations, res, guaranteed=rule != "bt_gate_is")
        row["results"][rule] = res
    row["psi_is_same_events"] = (row["results"]["sigma_psi"]["events"] ==
                                  row["results"]["sigma_psi_is"]["events"])
    return row


def summarize(raw):
    groups = {}
    for r in raw:
        groups.setdefault((r["domain"], r["n_robots"], r["p"]), []).append(r)
    rows = []
    for (domain, n, p), cells in sorted(groups.items()):
        planned = [r for r in cells if r["status"] == "planned"]
        for rule in RULES:
            results = [r["results"][rule] for r in planned]
            values = [r["makespan"] for r in results if r["success"]]
            rows.append(dict(domain=domain, n_robots=n, p=p, rule=rule,
                             attempts=len(cells), planned=len(planned), success=len(values),
                             planning_timeout=sum(r["status"] == "planning_timeout" for r in cells),
                             other_unknown=sum(r["status"] not in ("planned", "planning_timeout")
                                               for r in cells),
                             completion_fraction=len(values) / len(cells),
                             completion_ci95=wilson(len(values), len(cells)),
                             conditional_execution_sr=len(values) / len(planned) if planned else None,
                             mean_ticks=mean(values) if values else None,
                             mean_ticks_ci95=bootstrap_mean(values),
                             psi_is_same_events=sum(r["psi_is_same_events"] for r in planned),
                             paired_vs_serial=paired(
                                 [r["results"][rule]["makespan"] for r in planned],
                                 [r["results"]["serial"]["makespan"] for r in planned])))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--assignments", type=int, default=20)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    if args.assignments < 1 or args.workers < 1:
        ap.error("assignments and workers must be positive")
    args.out_dir.mkdir(parents=True, exist_ok=False)
    metadata = provenance()
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=metadata, arguments=vars(args) | {"out_dir": str(args.out_dir)}), indent=2))
    jobs = [(d, n, p, a) for d, _, _ in DOMAINS for n in ROBOT_GROUPS
            for p in P_LIST[n] for a in range(args.assignments)]
    workers = min(args.workers, len(jobs), os.cpu_count() or 1)
    print(f"{len(jobs)} planning jobs, {workers} workers", flush=True)
    raw = []
    with (args.out_dir / "trials.jsonl").open("x") as trace:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for row in ex.map(job, jobs):
                trace.write(json.dumps(row) + "\n")
                trace.flush()
                raw.append(row)
                if len(raw) % 100 == 0:
                    print(f"recorded {len(raw)}/{len(jobs)} attempts", flush=True)
    rows = summarize(raw)
    report = dict(attempts=len(raw), planned=sum(r["status"] == "planned" for r in raw),
                  cells=rows, provenance=metadata,
                  scope="Within-cell intervals resample assignments; no pooled independence claim.")
    (args.out_dir / "summary.json").write_text(json.dumps(report, indent=2))
    with (args.out_dir / "cells.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({k: report[k] for k in ("attempts", "planned")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
