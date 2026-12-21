"""Quiescent mid-execution perturbations against explicit plan baselines.

A common FD nominal prefix determines the checkpoint for every method. CT's
branch set is unchanged. DAG keeps completed occurrences; the subsequence
library can replay any subsequence of the entire original plan. FD replans
using all actions. Online selection time, planning seconds and logical ticks
are separate. No in-flight, sensing, hardware or robot-loss claims are made.
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from time import perf_counter

from examples.mr_bench.search import Space, fd_optimal
from examples.paper_reproduction.repro.exp_psi_is_efficiency import make_case
from examples.tro_unified_benchmark.controllers import FDController
from .evidence import check_execution, provenance, wilson
from .executor import simulate
from .ranked import PlanningTimeout, RankedPolicy


def signature(a):
    return a.pre, a.add, a.delete


def execute_plan(case, state, plan, durations):
    current, ticks = state, 0
    events = []
    for a in plan:
        if not a.pre <= current:
            raise AssertionError("baseline returned an inapplicable action")
        current = a.apply(current)
        ticks += durations[a.name]
        events.append(a.name)
        if case.goal <= current:
            break
    return dict(success=case.goal <= current, execution_ticks=ticks,
                actions=events, final_state=sorted(current))


def candidate_dag(case, initial, plan, prefix_len, state, durations):
    started = perf_counter()
    dag = FDController(case, initial, tuple(a.name for a in plan), use_bt=False)
    dag.done.update(range(prefix_len))
    current, chosen = state, []
    while not case.goal <= current:
        ready = [i for i in range(len(plan)) if dag.ready(i, current)]
        if not ready:
            break
        index = min(ready)
        candidates = [a for a in case.actions if signature(a) == signature(plan[index])]
        a = min(candidates, key=lambda x: (durations[x.name], x.robot, x.name))
        current = a.apply(current)
        chosen.append(a)
        dag.done.add(index)
    elapsed = perf_counter() - started
    result = execute_plan(case, state, chosen, durations)
    result.update(selection_seconds=elapsed, planning_seconds=0.0,
                  replan_calls=0, completed_occurrences=sorted(dag.done))
    return result


def subsequence_library(case, state, plan, durations, cap=50000):
    started = perf_counter()
    frontier = {state: (0, ())}
    complete = True
    best = (0, ()) if case.goal <= state else None
    for nominal in plan:
        a = min((x for x in case.actions if signature(x) == signature(nominal)),
                key=lambda x: (durations[x.name], x.robot, x.name))
        next_frontier = dict(frontier)
        for current, (ticks, chosen) in frontier.items():
            if not a.pre <= current:
                continue
            successor = a.apply(current)
            candidate = (ticks + durations[a.name], chosen + (a,))
            if successor not in next_frontier or candidate[0] < next_frontier[successor][0]:
                next_frontier[successor] = candidate
            if case.goal <= successor and (best is None or candidate[0] < best[0]):
                best = candidate
        frontier = next_frontier
        if len(frontier) > cap:
            complete = False
            break
    result = execute_plan(case, state, best[1] if best else (), durations)
    result.update(selection_seconds=perf_counter()-started, planning_seconds=0.0,
                  replan_calls=0, lookup_complete=complete, lookup_states=len(frontier),
                  status="lookup_complete" if complete else "lookup_cap_unknown")
    return result


def changed_states(plan, prefix_len, checkpoint, initial):
    previous = initial
    for a in plan[:prefix_len - 1]:
        previous = a.apply(previous)
    if plan[prefix_len - 1].apply(previous) != checkpoint:
        raise AssertionError("checkpoint does not match the nominal prefix")
    return [("undo", previous, plan[prefix_len - 1].name),
            ("advance", plan[prefix_len].apply(checkpoint), plan[prefix_len].name)]


def run_assignment(domain, p, assignment, ct_limit, fd_limit):
    base = dict(domain=domain, p=p, assignment=assignment, robots=4)
    case, durations = make_case(domain, 4, p, assignment)
    initial_started = perf_counter()
    fd = fd_optimal(Space(case.actions, case.start, case.goal), case.start, case.goal,
                    timeout=fd_limit)
    base["nominal_fd"] = {k:v for k,v in fd.items() if k != "plan"}
    base["nominal_fd_wall_seconds"] = perf_counter() - initial_started
    if fd["status"] != "solved":
        return [dict(base, status="nominal_plan_unknown", kind=k) for k in ("undo", "advance")]
    plan = tuple(fd["plan"])
    prefix_len = len(plan) // 2
    if not 0 < prefix_len < len(plan):
        return [dict(base, status="no_interior_checkpoint", kind=k) for k in ("undo", "advance")]
    checkpoint = case.start
    for a in plan[:prefix_len]:
        checkpoint = a.apply(checkpoint)
    base.update(prefix=[a.name for a in plan[:prefix_len]], nominal_plan=[a.name for a in plan],
                checkpoint=sorted(checkpoint), checkpoint_ticks=sum(durations[a.name] for a in plan[:prefix_len]))
    try:
        policy = RankedPolicy(case, time_limit=ct_limit)
        base.update(ct_status="planned", rank_certificate=policy.rank_certificate,
                    ct_planning_seconds=policy.planning_seconds)
    except PlanningTimeout:
        policy = None
        base["ct_status"] = "planning_timeout"
    rows = []
    for kind, state, action_name in changed_states(plan, prefix_len, checkpoint, case.start):
        row = dict(base, kind=kind, perturbed_action=action_name,
                   removed=sorted(checkpoint - state), added=sorted(state - checkpoint), results={})
        if state is None:
            rows.append(dict(row, status="no_eligible_literal"))
            continue
        row.update(status="evaluated", post_state=sorted(state),
                   in_roa=policy.in_roa(state) if policy else None,
                   checkpoint_in_roa=policy.in_roa(checkpoint) if policy else None)
        for rule in ("serial", "pred_progress"):
            if policy is None:
                row["results"][rule] = dict(status="planning_timeout", success=False,
                                           execution_ticks=None, planning_seconds=0.0)
                continue
            result = simulate(policy, durations, rule, initial_state=state)
            result["replay"] = check_execution(policy, durations, result, initial_state=state,
                                               guaranteed=policy.in_roa(state))
            result.update(execution_ticks=result["makespan"], planning_seconds=0.0,
                          replan_calls=0, status="executed")
            row["results"][rule] = result
        row["results"]["candidate_dag"] = candidate_dag(case, case.start, plan, prefix_len, state, durations)
        row["results"]["subsequence_library"] = subsequence_library(case, state, plan, durations)
        start = perf_counter()
        replanned = fd_optimal(Space(case.actions, state, case.goal), state, case.goal, timeout=fd_limit)
        seconds = perf_counter() - start
        result = execute_plan(case, state, replanned["plan"] or (), durations)
        result.update(status=replanned["status"], planning_seconds=seconds,
                      replan_calls=1, planner_reported_seconds=replanned["seconds"])
        row["results"]["fd_replan"] = result
        rows.append(row)
    return rows


def summarize(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["kind"], r.get("in_roa")), []).append(r)
    out = []
    for (kind, inside), group in groups.items():
        evaluated = [r for r in group if r["status"] == "evaluated"]
        block = dict(kind=kind, in_roa=inside, attempts=len(group), evaluated=len(evaluated), methods={})
        for method in ("serial", "pred_progress", "candidate_dag", "subsequence_library", "fd_replan"):
            vals = [r["results"][method] for r in evaluated]
            ok = [r for r in vals if r["success"]]
            block["methods"][method] = dict(success=len(ok), evaluated=len(vals),
                success_ci95=wilson(len(ok), len(vals)),
                mean_success_ticks=statistics.mean(r["execution_ticks"] for r in ok) if ok else None,
                mean_planning_seconds=statistics.mean(r["planning_seconds"] for r in vals) if vals else None,
                mean_selection_seconds=statistics.mean(r.get("selection_seconds", 0) for r in vals) if vals else None,
                unknown=sum(r.get("status") in ("timeout", "error", "planning_timeout", "lookup_cap_unknown")
                            for r in vals))
        out.append(block)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--domains", nargs="+", choices=["flat", "room_package", "pipeline"],
                    default=["flat", "room_package", "pipeline"])
    ap.add_argument("--probabilities", nargs="+", type=float, default=[.25, .5, 1.0])
    ap.add_argument("--ct-limit", type=float, default=5.0)
    ap.add_argument("--fd-limit", type=float, default=5.0)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=meta, arguments=vars(args) | {"out_dir": str(args.out_dir)}), indent=2))
    rows = []
    with (args.out_dir / "trials.jsonl").open("x") as handle:
        for domain in args.domains:
            for p in args.probabilities:
                for assignment in range(args.count):
                    for row in run_assignment(domain, p, assignment, args.ct_limit, args.fd_limit):
                        rows.append(row)
                        handle.write(json.dumps(row) + "\n")
                        handle.flush()
                print(f"{domain},p={p}: {len(rows)} attempts", flush=True)
    (args.out_dir / "summary.json").write_text(json.dumps(dict(
        attempts=len(rows), evaluated=sum(r["status"] == "evaluated" for r in rows),
        cells=summarize(rows), provenance=meta,
        caveats="Effect-consistent symbolic undo/advance at a common FD checkpoint; baseline execution is serial; no network model."
    ), indent=2))


if __name__ == "__main__":
    main()
