"""Carried-literal conflicts: Example 2 of the paper and a staged family.

``example2`` runs paper Example 2 under every rule for all 3^5 duration
assignments in {1, 2, 3}.

The staged family chains ``depth`` copies of the Example 2 gadget. In stage k,
side A runs Prep1, Prep2 and Finish and side B runs Use and FinishB, both after
a shared Setup. In a *risky* stage Finish also requires Q_k, which Use deletes:
Q_k is carried in the guard of the Prep2 branch for its continuation but is
used by no action of side A before Finish, so no interference test against the
running or the pending leader action detects the conflict. A *safe* stage is
identical except that Finish does not require Q_k. Within (robots, depth, seed)
only the set of risky stages varies; actions, holders and durations are fixed.
These synthetic diagnostic fixtures are not estimates of real-world frequency.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.carried_literal \
        --out-dir outputs/carried_literal_20261202
"""
from __future__ import annotations

import argparse
import itertools
import json
import random
import statistics
from pathlib import Path

from examples.concurrency_discrimination.model import Case, action, facts
from examples.mr_bench.search import Space, fd_optimal
from .evidence import check_execution, paired, provenance, wilson
from .executor import simulate
from .ranked import PlanningTimeout, RankedPolicy

RULES = ("serial", "pred_progress", "pred_noprogress", "rank_chain", "leader_gate",
         "gate_rank", "bt_gate", "bt_gate_is", "psi_is", "psi_action_candidates")
GUARANTEED = ("serial", "pred_progress", "psi_is", "psi_action_candidates")
KEEP = ("success", "reason", "makespan", "bound", "bound_exceeded", "progress_rejections",
        "chain_rejections", "invariant_violations", "roa_violations", "commit_pre_violations",
        "goal_lost", "admitted", "max_parallel")


def example2() -> Case:
    acts = (
        action(0, "Prep1", facts("R"), facts("P1"), facts("R")),
        action(0, "Prep2", facts("P1"), facts("P2"), facts("P1")),
        action(0, "Finish", facts("P2", "Q"), facts("G")),
        action(1, "Use", facts("Q"), facts("U"), facts("Q")),
        action(1, "FinishB", facts("U", "P1"), facts("G")),
    )
    return Case("example2_carried", acts, facts("R", "Q"), facts("G"),
                tuple(acts[i].name for i in (0, 1, 2)), facts("P1", "Q"), "paper Example 2")


def fixture(robots: int, depth: int, risky_count: int, seed: int):
    if robots < 2 or depth < 1 or not 0 <= risky_count <= depth:
        raise ValueError("invalid fixture dimensions")
    risky = set(random.Random(seed).sample(range(depth), risky_count))
    acts, witness, durations = [], [], {}
    for k in range(depth):
        done, nxt = facts(f"done{k}"), facts(f"done{k+1}")
        r, q, p1, p2, u = (facts(f"{x}_{k}") for x in ("R", "Q", "P1", "P2", "U"))
        specs = (("Setup", done, r | q, done, 0),
                 ("Prep1", r, p1, r, 0),
                 ("Prep2", p1, p2, p1, 0),
                 ("Finish", p2 | (q if k in risky else frozenset()), nxt, frozenset(), 0),
                 ("Use", q, u, q, 1),
                 ("FinishB", u | p1, nxt, frozenset(), 1))
        for label, pre, add, delete, side in specs:
            duration = random.Random(f"{seed}:{k}:{label}").randint(1, 3)
            for robot in range(side, robots, 2):
                a = action(robot, f"{label}_{k}", pre, add, delete)
                acts.append(a)
                durations[a.name] = duration
        witness.extend(f"Step(r0,{label}_{k})" for label in ("Setup", "Prep1", "Prep2", "Finish"))
    case = Case(f"carried_n{robots}_d{depth}_k{risky_count}_s{seed}", tuple(acts),
                facts("done0"), facts(f"done{depth}"), tuple(witness), facts("done0"),
                "staged carried-literal conflict")
    return case, durations


def run_rules(policy, durations) -> dict:
    out = {}
    for rule in RULES:
        res = simulate(policy, durations, rule)
        try:
            check_execution(policy, durations, res, guaranteed=rule in GUARANTEED)
            replay = "ok"
        except AssertionError as error:
            replay = str(error)
        out[rule] = {k: res[k] for k in KEEP} | dict(replay=replay)
    return out


def run_example2() -> dict:
    case = example2()
    policy = RankedPolicy(case, time_limit=30.0)
    branches = [dict(rank=b.rank, robot=b.robot, action=b.action.name, guard=sorted(b.guard),
                     target=sorted(b.target)) for b in policy.branches]
    names = [a.name for a in case.actions]
    trials = []
    for values in itertools.product((1, 2, 3), repeat=len(names)):
        durations = dict(zip(names, values))
        trials.append(dict(durations=values, results=run_rules(policy, durations)))
    summary = {}
    for rule in RULES:
        rows = [t["results"][rule] for t in trials]
        summary[rule] = dict(
            success=sum(r["success"] for r in rows), trials=len(rows),
            stalled=sum(r["reason"] == "stalled" for r in rows),
            horizon=sum(r["reason"] == "horizon" for r in rows),
            progress_rejection_trials=sum(r["progress_rejections"] > 0 for r in rows),
            replay_failures=sum(r["replay"] != "ok" for r in rows),
            final_reasons=sorted({r["reason"] for r in rows}))
    return dict(case=case.name, branches=branches, planning_seconds=policy.planning_seconds,
                rank_certificate=policy.rank_certificate, summary=summary, trials=trials)


def trial(robots, depth, risky_count, seed, limit, fd_limit):
    case, durations = fixture(robots, depth, risky_count, seed)
    row = dict(robots=robots, depth=depth, risky=risky_count, seed=seed, case=case.name,
               actions=len(case.actions), results={})
    fd = fd_optimal(Space(case.actions, case.start, case.goal), case.start, case.goal,
                    timeout=fd_limit)
    row["fd"] = {k: v for k, v in fd.items() if k != "plan"}
    try:
        policy = RankedPolicy(case, time_limit=limit)
    except PlanningTimeout:
        return dict(row, status="planning_timeout")
    row.update(status="planned", planning_seconds=policy.planning_seconds,
               branches=len(policy.branches), rank_certificate=policy.rank_certificate)
    if not policy.in_roa(case.start):
        return dict(row, status="start_outside_roa")
    row["results"] = run_rules(policy, durations)
    return row


def summarize(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["robots"], r["depth"], r["risky"]), []).append(r)
    out = []
    for (robots, depth, risky), cells in sorted(groups.items()):
        planned = [r for r in cells if r["status"] == "planned"]
        block = dict(robots=robots, depth=depth, risky=risky, attempts=len(cells),
                     planned=len(planned), rules={})
        for rule in RULES:
            values = [r["results"][rule] for r in planned]
            ok = [v for v in values if v["success"]]
            block["rules"][rule] = dict(
                success=len(ok), trials=len(values), ci95=wilson(len(ok), len(values)),
                stalled=sum(v["reason"] == "stalled" for v in values),
                horizon=sum(v["reason"] == "horizon" for v in values),
                mean_ticks=statistics.mean(v["makespan"] for v in ok) if ok else None,
                progress_rejection_tasks=sum(v["progress_rejections"] > 0 for v in values),
                replay_failures=sum(v["replay"] != "ok" for v in values),
                paired_vs_serial=paired([v["makespan"] for v in values],
                                        [r["results"]["serial"]["makespan"] for r in planned]))
        out.append(block)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--teams", type=int, nargs="+", default=[2, 4, 8])
    ap.add_argument("--depths", type=int, nargs="+", default=[1, 2, 4])
    ap.add_argument("--limit", type=float, default=10.0)
    ap.add_argument("--fd-limit", type=float, default=5.0)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=meta, arguments=vars(args) | {"out_dir": str(args.out_dir)}), indent=2))

    ex2 = run_example2()
    (args.out_dir / "example2.json").write_text(json.dumps(ex2, indent=1))
    print(json.dumps(ex2["summary"], indent=1), flush=True)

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
                    print(f"n={n} depth={depth} risky={k}: {len(rows)} attempts", flush=True)
    (args.out_dir / "summary.json").write_text(json.dumps(dict(
        attempts=len(rows), example2=ex2["summary"], cells=summarize(rows), provenance=meta),
        indent=2))


if __name__ == "__main__":
    main()
