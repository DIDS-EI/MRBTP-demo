"""Rerun deep-stage, carried-literal and Example 1/2 tasks with the action-candidate selector.

The task set is that of an earlier run: every task that the earlier run planned
is replanned with a generous limit (planning is deterministic; the wall-clock
limit only decides whether it finishes), its branch count is checked against the
earlier run, and every rule of RULES is executed on it.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.replan_ac \
        --family stress --previous outputs/controlled_stress_20261128 \
        --out-dir outputs/controlled_stress_ac_20261203
"""
from __future__ import annotations

import argparse
import itertools
import json
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from examples.concurrency_discrimination.model import conflict_case
from . import carried_literal, controlled_stress
from .evidence import check_execution, paired, provenance
from .executor import simulate
from .ranked import RankedPolicy

RULES = ("serial", "pred_progress", "pred_noprogress", "psi_action_candidates",
         "noprogress_action_candidates", "rank_chain", "leader_gate", "gate_rank",
         "bt_gate", "bt_gate_is")
GUARANTEED = ("serial", "pred_progress", "psi_action_candidates")
KEEP = ("success", "reason", "makespan", "bound", "bound_exceeded", "progress_rejections",
        "chain_rejections", "invariant_violations", "leader_target_missed", "roa_violations",
        "commit_pre_violations", "goal_lost", "admitted", "max_parallel")


def run_rules(policy, durations) -> dict:
    out = {}
    for rule in RULES:
        res = simulate(policy, durations, rule)
        try:
            check_execution(policy, durations, res, guaranteed=rule in GUARANTEED)
            replay = "ok"
        except AssertionError as error:
            replay = str(error)
        started = {e[2] for e in res["events"] if e[0] == "start"}
        out[rule] = {k: res[k] for k in KEEP} | dict(replay=replay, started=sorted(started))
    return out


def replan(args):
    family, old, limit = args
    if family == "stress":
        case, durations = controlled_stress.fixture(old["robots"], old["depth"],
                                                    old["conflicts"], old["seed"])
    else:
        case, durations = carried_literal.fixture(old["robots"], old["depth"],
                                                  old["risky"], old["seed"])
    policy = RankedPolicy(case, time_limit=limit)
    if len(policy.branches) != old["branches"]:
        raise AssertionError(f"{case.name}: {len(policy.branches)} != {old['branches']} branches")
    row = {k: old[k] for k in ("robots", "depth", "seed", "case") if k in old}
    row["risky"] = old.get("risky", old.get("conflicts"))
    row.update(branches=len(policy.branches), rank_certificate=policy.rank_certificate,
               results=run_rules(policy, durations))
    for rule, res in old["results"].items():
        if rule in row["results"] and (res["success"], res["makespan"]) != (
                row["results"][rule]["success"], row["results"][rule]["makespan"]):
            row.setdefault("differs_from_previous", []).append(rule)
    return row


def examples() -> dict:
    out = {}
    case = carried_literal.example2()
    policy = RankedPolicy(case, time_limit=30.0)
    names = [a.name for a in case.actions]
    trials = [run_rules(policy, dict(zip(names, v)))
              for v in itertools.product((1, 2, 3), repeat=len(names))]
    out["example2"] = {rule: dict(success=sum(t[rule]["success"] for t in trials),
                                  trials=len(trials),
                                  rejected_by_progress=sum(t[rule]["progress_rejections"] > 0
                                                           for t in trials),
                                  replay_failures=sum(t[rule]["replay"] != "ok" for t in trials))
                       for rule in RULES}
    for kind in ("equal", "subset", "overlap"):
        case = conflict_case(kind)
        policy = RankedPolicy(case, time_limit=30.0)
        names = [a.name for a in case.actions]
        trials = [run_rules(policy, dict(zip(names, v)))
                  for v in itertools.product((1, 2, 3), repeat=len(names))]
        out[f"example1_{kind}"] = {
            rule: dict(success=sum(t[rule]["success"] for t in trials), trials=len(trials),
                       both_changes_started=sum({"Step(r0,ChangeA)", "Step(r1,ChangeB)"}
                                                <= set(t[rule]["started"]) for t in trials),
                       roa_exits=sum(t[rule]["roa_violations"] > 0 for t in trials),
                       replay_failures=sum(t[rule]["replay"] != "ok" for t in trials))
            for rule in RULES}
    return out


def summarize(rows):
    out = {}
    for key in sorted({r["risky"] == 0 and "none" or (r["risky"] == r["depth"] and "all")
                       or "some" for r in rows}) + ["total"]:
        cells = [r for r in rows if key == "total" or (r["risky"] == 0 and "none" or (
            r["risky"] == r["depth"] and "all") or "some") == key]
        block = dict(tasks=len(cells), rules={})
        for rule in RULES:
            values = [r["results"][rule] for r in cells]
            block["rules"][rule] = dict(
                success=sum(v["success"] for v in values),
                progress_rejection_tasks=sum(v["progress_rejections"] > 0 for v in values),
                invariant_violation_tasks=sum(v["invariant_violations"] > 0 for v in values),
                leader_target_missed_tasks=sum(v["leader_target_missed"] > 0 for v in values),
                replay_failures=sum(v["replay"] != "ok" for v in values),
                mean_ticks=statistics.mean(v["makespan"] for v in values if v["success"])
                if any(v["success"] for v in values) else None,
                paired_vs_serial=paired([v["makespan"] for v in values],
                                        [r["results"]["serial"]["makespan"] for r in cells]),
                paired_vs_pred_progress=paired(
                    [v["makespan"] for v in values],
                    [r["results"]["pred_progress"]["makespan"] for r in cells]))
        out[key] = block
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", choices=("stress", "carried"), required=True)
    ap.add_argument("--previous", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--limit", type=float, default=600.0)
    ap.add_argument("--workers", type=int, default=10)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=meta, arguments={k: str(v) for k, v in vars(args).items()}), indent=2))
    old = [json.loads(line) for line in (args.previous / "trials.jsonl").open()]
    planned = [r for r in old if r["status"] == "planned"]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(replan, [(args.family, r, args.limit) for r in planned]))
    with (args.out_dir / "trials.jsonl").open("x") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    summary = dict(previous_attempts=len(old), tasks=len(rows),
                   differs_from_previous=[(r["case"], r["differs_from_previous"])
                                          for r in rows if r.get("differs_from_previous")],
                   groups=summarize(rows), provenance=meta)
    if args.family == "carried":
        summary["examples"] = examples()
    (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "provenance"}, indent=1))


if __name__ == "__main__":
    main()
