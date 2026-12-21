"""RQ3: external state perturbations inside and outside R_Phi.

At decision point t=0 an exogenous event adds or deletes one literal. The
already planned CrossTree branch set is kept unchanged; the state-space
replanner is allowed one new search from the perturbed state. Each pair uses
the same perturbed state and the same action durations.

    .venv/bin/python -m examples.rank_chain_concurrency.perturbation \
        --out outputs/rank_chain_concurrency/perturbation.json --count 300
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

from examples.mr_bench.search import Space
from .evidence import provenance
from .executor import apply_effects, simulate
from .ranked import PlanningTimeout, RankedPolicy
from .run import RANDOM_SETTINGS, hetero, strip
from .tasks import random_case

RULES = ("serial", "pred_progress", "pred_noprogress")


def choose_perturbation(policy, seed: int) -> tuple[str, frozenset[str], frozenset[str]]:
    rng = random.Random(seed)
    case = policy.case
    pool = sorted({x for a in case.actions for x in a.pre | a.add | a.delete})
    guards = {x for b in policy.branches for x in b.guard}
    undo = sorted((case.start & guards) - case.goal)
    advance = sorted((x for x in pool if x not in case.start
                      and any(x in a.pre for a in case.actions)))
    if undo and (not advance or rng.random() < 0.5):
        return "undo", frozenset(), frozenset({rng.choice(undo)})
    if advance:
        return "advance", frozenset({rng.choice(advance)}), frozenset()
    return "none", frozenset(), frozenset()


def replan(case, state, durations, cap: int = 20000) -> dict:
    started = time.perf_counter()
    space = Space(case.actions, state, case.goal)
    plan = space.gbfs(start=state, cap=cap)
    seconds = time.perf_counter() - started
    if plan is None:
        return dict(success=False, reason="no_plan", planning_seconds=seconds,
                    makespan=None, replay_seconds=0, replans=1)
    t, cur = 0, state
    for action in plan:
        if not action.pre <= cur:
            return dict(success=False, reason="plan_inapplicable",
                        planning_seconds=seconds, makespan=None,
                        replay_seconds=0, replans=1)
        t += durations[action.name]
        cur = apply_effects(cur, action)
    return dict(success=bool(case.goal <= cur),
                reason="goal" if case.goal <= cur else "plan_incomplete",
                planning_seconds=seconds, makespan=t if case.goal <= cur else None,
                replay_seconds=0, replans=1, plan_length=len(plan))


def run_case(policy, durations, seed: int) -> dict:
    kind, add, dele = choose_perturbation(policy, seed)
    expected = (policy.case.start - dele) | add
    row = dict(name=policy.case.name, kind=kind, add=sorted(add), delete=sorted(dele),
               perturbed_state=sorted(expected), in_roa=int(policy.in_roa(expected)),
               branches=len(policy.branches))
    for rule in RULES:
        res = simulate(policy, durations, rule, perturb_at=0,
                       perturb_add=add, perturb_del=dele)
        row[rule] = strip(res)
    row["replan"] = replan(policy.case, expected, durations)
    return row


def summarize(rows: list[dict]) -> dict:
    out = {}
    for in_roa in (0, 1):
        subset = [r for r in rows if r["in_roa"] == in_roa]
        entry = {"n": len(subset)}
        for rule in RULES:
            ok = [r for r in subset if r[rule]["success"]]
            entry[rule] = dict(success=len(ok),
                               makespan=sum(r[rule]["makespan"] for r in ok) / len(ok)
                               if ok else None,
                               roa_violations=sum(r[rule]["roa_violations"] for r in subset))
        ok = [r for r in subset if r["replan"]["success"]]
        entry["replan"] = dict(success=len(ok),
                               execution_ticks=sum(r["replan"]["makespan"]
                                                   for r in ok) / len(ok)
                               if ok else None,
                               planning_seconds=sum(r["replan"]["planning_seconds"]
                                                    for r in subset) / len(subset)
                               if subset else None)
        out[f"in_roa={in_roa}"] = entry
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--count", type=int, default=300)
    ap.add_argument("--limit", type=float, default=5.0)
    args = ap.parse_args(argv)
    out = Path(args.out)
    if out.exists():
        print(f"refusing to overwrite {out}", file=sys.stderr)
        return 2
    started = time.time()
    rows, status = [], {}
    for seed in range(args.count):
        setting = tuple(RANDOM_SETTINGS)[seed % len(RANDOM_SETTINGS)]
        case = random_case(seed, 2 + seed % 3, **RANDOM_SETTINGS[setting])
        try:
            policy = RankedPolicy(case, time_limit=args.limit)
        except PlanningTimeout:
            status["planning_timeout"] = status.get("planning_timeout", 0) + 1
            continue
        rows.append(dict(setting=setting, **run_case(policy, hetero(case, seed), seed)))
        if (seed + 1) % 50 == 0:
            print(f"[{time.time()-started:6.1f}s] {seed+1}/{args.count}", flush=True)
    report = dict(provenance=provenance(), rules=RULES, settings=list(RANDOM_SETTINGS), rows=rows,
                  planning_status=status, summary=summarize(rows),
                  seconds=time.time() - started)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report["summary"], indent=1))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
