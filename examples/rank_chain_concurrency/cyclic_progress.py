"""Isolate the progress inequality on a fixed cyclic hand-over task.

This is a symbolic diagnostic, not physical data or an estimate over random
planning problems. Paired runs differ only in the progress test; no robot
failure, randomized candidate selection or exogenous perturbation is used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics

from examples.real_robot_tasks.tasks import draw_durations, t2
from .evidence import check_execution, paired, provenance
from .executor import simulate
from .ranked import PlanningTimeout, RankedPolicy
from .run import hetero
from .tasks import random_case

RULES = ("pred_progress", "pred_noprogress")
GUARANTEED = ("pred_progress", "psi_action_candidates")


def replay_cycle(policy, durations, result):
    cycle = result["repeated_configuration"]
    models = {a.name: a for a in policy.case.actions}
    endpoints = []
    for tick in (cycle["first_tick"], cycle["repeat_tick"]):
        state, active = policy.case.start, {}
        for kind, time, name, leader in result["events"]:
            if time > tick or (time == tick and kind == "start"):
                break
            if kind == "start":
                active[name] = (time + durations[name], leader)
            else:
                del active[name]
                a = models[name]
                state = (state - a.delete) | a.add
        endpoints.append((state, tuple((name, due - tick, leader)
                                      for name, (due, leader) in active.items())))
    recorded = (frozenset(cycle["state"]),
                tuple((name, remaining, leader) for name, _, remaining, leader in cycle["running"]))
    if endpoints[0] != endpoints[1] or endpoints[0] != recorded or policy.goal <= endpoints[0][0]:
        raise AssertionError("cycle endpoints disagree with independent event replay")
    return True


def evaluate(policy, durations, horizon):
    results = {}
    for rule in RULES:
        result = simulate(policy, durations, rule, horizon=horizon, detect_cycles=True)
        result["replay"] = check_execution(policy, durations, result,
                                           guaranteed=rule in GUARANTEED)
        cycle = result["repeated_configuration"]
        if cycle:
            cycle["period_events"] = [e for e in result["events"]
                if (e[0] == "start" and cycle["first_tick"] <= e[1] < cycle["repeat_tick"])
                or (e[0] == "commit" and cycle["first_tick"] < e[1] <= cycle["repeat_tick"])]
            cycle["endpoints_replayed"] = replay_cycle(policy, durations, result)
            if result["success"]:
                raise AssertionError("deterministic non-goal cycle later reported success")
        results[rule] = result
    return results


def summarize(rows):
    planned = [r for r in rows if r["status"] == "planned"]
    out = dict(attempts=len(rows), planned=len(planned),
               planning_unknown=sum(r["status"] != "planned" for r in rows), rules={})
    for rule in RULES:
        values = [r["results"][rule] for r in planned]
        ok = [r for r in values if r["success"]]
        out["rules"][rule] = dict(success=len(ok), execution_trials=len(values),
            mean_success_ticks=statistics.mean(r["makespan"] for r in ok) if ok else None,
            progress_rejections=sum(r["progress_rejections"] for r in values),
            rejection_trials=sum(r["progress_rejections"] > 0 for r in values),
            invariant_violation_observations=sum(r["invariant_violations"] for r in values),
            invariant_violation_trials=sum(r["invariant_violations"] > 0 for r in values),
            repeated_non_goal_trials=sum(r["repeated_configuration"] is not None for r in values),
            horizon_trials=sum(r["reason"] == "horizon" for r in values))
    out["paired_on_common_successes"] = paired(
        [r["results"][RULES[0]]["makespan"] for r in planned],
        [r["results"][RULES[1]]["makespan"] for r in planned])
    return out


def main():
    global RULES
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--count", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--horizon", type=int, default=4000)
    ap.add_argument("--rules", nargs=2, default=list(RULES), metavar=("GUARANTEED", "ABLATION"),
                    help="paired rules that differ only in the progress test")
    args = ap.parse_args()
    if args.count < 1 or args.horizon < 1:
        ap.error("count and horizon must be positive")
    RULES = tuple(args.rules)
    args.out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    source = Path(__file__).resolve().parents[1] / "real_robot_tasks" / "tasks.py"
    meta["sources"]["examples/real_robot_tasks/tasks.py"] = hashlib.sha256(source.read_bytes()).hexdigest()
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=meta, arguments=vars(args) | {"out_dir": str(args.out_dir)},
        note="one fixed cyclic task, paired duration draws; all durations are logical ticks"), indent=2))
    case = t2()
    try:
        policy = RankedPolicy(case, time_limit=60)
    except PlanningTimeout:
        policy = None
    if policy is not None:
        snapshot = dict(start=sorted(case.start), goal=sorted(case.goal),
            actions=[dict(name=a.name, robot=a.robot, pre=sorted(a.pre), add=sorted(a.add),
                          delete=sorted(a.delete)) for a in case.actions],
            branches=[dict(index=b.index, guard=sorted(b.guard), target=sorted(b.target),
                           action=b.action.name, robot=b.robot, rank=b.rank, position=b.position)
                      for b in policy.branches], rank_certificate=policy.rank_certificate)
        (args.out_dir / "policy.json").write_text(json.dumps(snapshot, indent=1))
    rng, rows = random.Random(args.seed), []
    with (args.out_dir / "trials.jsonl").open("x") as handle:
        for index in range(args.count):
            durations = draw_durations(case, rng)
            row = dict(suite="cyclic_handover", draw_index=index, rng_seed=args.seed,
                       durations=durations, status="planning_timeout", results={})
            if policy is not None:
                row.update(status="planned", results=evaluate(policy, durations, args.horizon))
            rows.append(row)
            handle.write(json.dumps(row) + "\n")
            handle.flush()
        diagnostic = random_case(392, 4)
        try:
            random_policy = RankedPolicy(diagnostic, time_limit=5)
        except PlanningTimeout:
            extra = dict(suite="archived_J2_diagnostic", seed=392, status="planning_timeout")
        else:
            durations = hetero(diagnostic, 392)
            extra = dict(suite="archived_J2_diagnostic", seed=392, status="planned",
                         durations=durations, rank_certificate=random_policy.rank_certificate,
                         results=evaluate(random_policy, durations, args.horizon))
        handle.write(json.dumps(extra) + "\n")
    summary = dict(cyclic=summarize(rows), archived_diagnostic=extra, provenance=meta)
    (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary["cyclic"], indent=2))


if __name__ == "__main__":
    main()
