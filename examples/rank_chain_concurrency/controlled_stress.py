"""Paired fixed-size continuation-conflict fixtures with necessary plan depth.

Only the number of stages with cross-part inspection prerequisites varies
within (robots, depth, seed). Actions, initial facts, goal, holders and durations
are fixed. Each stage needs Setup, Change and Finish: optimum length is 3*depth.
These synthetic diagnostic fixtures are not estimates of real-world frequency.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path

from examples.concurrency_discrimination.model import Case, action, facts
from examples.mr_bench.search import Space, fd_optimal
from .evidence import check_execution, paired, provenance, wilson
from .executor import simulate
from .ranked import PlanningTimeout, RankedPolicy
from .scalability import btml_nodes

RULES = ("serial", "pred_progress", "pred_noprogress", "rank_chain", "bt_gate", "bt_gate_is")


def fixture(robots: int, depth: int, conflicts: int, seed: int):
    if robots < 2 or depth < 1 or not 0 <= conflicts <= depth:
        raise ValueError("invalid fixture dimensions")
    rng = random.Random(seed)
    risky = set(rng.sample(range(depth), conflicts))
    acts, witness, durations = [], [], {}
    for stage in range(depth):
        prev = facts(f"done{stage}")
        done = facts(f"done{stage+1}")
        a0, a1, b0, b1 = (facts(f"{x}_{stage}") for x in ("A0", "A1", "B0", "B1"))
        specs = (("FinishA", a1 | (b0 if stage in risky else frozenset()), done, frozenset(), 0),
                 ("ChangeA", a0, a1, a0, 0),
                 ("Setup", prev, a0 | b0, prev, 0),
                 ("FinishB", b1 | (a0 if stage in risky else frozenset()), done, frozenset(), 1),
                 ("ChangeB", b0, b1, b0, 1))
        for label, pre, add, delete, side in specs:
            duration = random.Random(f"{seed}:{stage}:{label}").randint(1, 3)
            holders = list(range(side, robots, 2))
            for robot in holders:
                a = action(robot, f"{label}_{stage}", pre, add, delete)
                acts.append(a)
                durations[a.name] = duration
        witness.extend(f"Step(r0,{label}_{stage})" for label in ("Setup", "ChangeA", "FinishA"))
    start, goal = facts("done0"), facts(f"done{depth}")
    case = Case(f"stages_n{robots}_d{depth}_k{conflicts}_s{seed}", tuple(acts),
                start, goal, tuple(witness), start, "fixed-size staged continuation conflict")
    return case, durations


def trial(robots, depth, conflicts, seed, limit, fd_limit):
    case, durations = fixture(robots, depth, conflicts, seed)
    row = dict(robots=robots, depth=depth, conflicts=conflicts, seed=seed,
               case=case.name, actions=len(case.actions), required_steps=3*depth,
               results={}, durations=durations)
    space = Space(case.actions, case.start, case.goal)
    fd = fd_optimal(space, case.start, case.goal, timeout=fd_limit)
    row["fd"] = {k: v for k, v in fd.items() if k != "plan"}
    if fd["status"] == "solved" and fd["h"] != 3 * depth:
        raise AssertionError("fixture has an unintended shortcut")
    try:
        policy = RankedPolicy(case, time_limit=limit)
    except PlanningTimeout:
        return dict(row, status="planning_timeout")
    row.update(status="planned", planning_seconds=policy.planning_seconds,
               rank_certificate=policy.rank_certificate, expanded=policy.expanded,
               branches=len(policy.branches), btml_nodes=btml_nodes(policy))
    if not policy.in_roa(case.start):
        return dict(row, status="start_outside_roa")
    for rule in RULES:
        result = simulate(policy, durations, rule)
        result["replay"] = check_execution(policy, durations, result,
                                           guaranteed=rule in ("serial", "pred_progress"))
        row["results"][rule] = result
    return row


def summarize(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["robots"], r["depth"], r["conflicts"]), []).append(r)
    out = []
    for (robots, depth, conflicts), cells in sorted(groups.items()):
        planned = [r for r in cells if r["status"] == "planned"]
        block = dict(robots=robots, depth=depth, conflicts=conflicts, attempts=len(cells),
                     planned=len(planned), planning_timeouts=sum(r["status"] == "planning_timeout"
                                                                for r in cells), rules={})
        for rule in RULES:
            values = [r["results"][rule] for r in planned]
            ok = [r for r in values if r["success"]]
            block["rules"][rule] = dict(success=len(ok), execution_trials=len(values),
                execution_ci95=wilson(len(ok), len(values)),
                mean_ticks=statistics.mean(r["makespan"] for r in ok) if ok else None,
                progress_rejections=sum(r["progress_rejections"] for r in values),
                progress_rejection_tasks=sum(r["progress_rejections"] > 0 for r in values),
                invariant_violation_tasks=sum(r["invariant_violations"] > 0 for r in values),
                paired_vs_serial=paired([r["makespan"] for r in values],
                                        [r["results"]["serial"]["makespan"] for r in planned]))
        out.append(block)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--teams", type=int, nargs="+", default=[2, 4, 8])
    ap.add_argument("--depths", type=int, nargs="+", default=[4, 8, 12])
    ap.add_argument("--limit", type=float, default=3.0)
    ap.add_argument("--fd-limit", type=float, default=5.0)
    args = ap.parse_args()
    if args.count < 1:
        ap.error("count must be positive")
    args.out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=meta, arguments=vars(args) | {"out_dir": str(args.out_dir)}), indent=2))
    rows = []
    with (args.out_dir / "trials.jsonl").open("x") as handle:
        for n in args.teams:
            for depth in args.depths:
                for k in sorted({0, depth // 2, depth}):
                    for seed in range(args.count):
                        row = trial(n, depth, k, seed, args.limit, args.fd_limit)
                        rows.append(row)
                        handle.write(json.dumps(row) + "\n")
                        handle.flush()
                    print(f"n={n},depth={depth},conflicts={k}: {len(rows)} attempts", flush=True)
    (args.out_dir / "summary.json").write_text(json.dumps(dict(
        attempts=len(rows), cells=summarize(rows), provenance=meta), indent=2))


if __name__ == "__main__":
    main()
