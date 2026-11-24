"""Simulation checks of the real-robot tasks before deployment.

    python -m examples.real_robot_tasks.run [--trials 50] [--seed 0]

For every task: planning statistics; whether a single robot can reach the goal
(T1 must need a hand-over); every dispatch rule on random durations; for T2,
whether the remaining robots finish after r0 is stopped before each of its
nominal steps.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import deque
from pathlib import Path
from statistics import mean

from examples.concurrency_discrimination.model import Case, State
from examples.rank_chain_concurrency.executor import EXTRA_RULES, RULES, simulate
from examples.rank_chain_concurrency.ranked import RankedPolicy
from .tasks import draw_durations, t1, t2, t3


def reachable(case: Case, robots: set[int], start: State) -> bool:
    actions = [a for a in case.actions if a.robot in robots]
    seen, queue = {start}, deque([start])
    while queue:
        s = queue.popleft()
        if case.goal <= s:
            return True
        for a in actions:
            if a.pre <= s:
                n = a.apply(s)
                if n not in seen:
                    seen.add(n)
                    queue.append(n)
    return False


def serial_run(policy: RankedPolicy, state: State, robots: set[int], limit: int = 200):
    trace = []
    for _ in range(limit):
        if policy.goal <= state:
            return True, trace
        valid = [b for b in policy.valid(state) if b.robot in robots]
        if not valid:
            return False, trace
        b = min(valid, key=lambda b: b.priority)
        trace.append(b.action.name)
        state = b.action.apply(state)
    return False, trace


def takeover(policy: RankedPolicy, failed: int) -> list[dict]:
    ok, nominal = serial_run(policy, policy.case.start, set(range(policy.case.robots)))
    assert ok, "nominal serial run fails"
    lookup = {a.name: a for a in policy.case.actions}
    survivors = set(range(policy.case.robots)) - {failed}
    out, state = [], policy.case.start
    for k, name in enumerate(nominal):
        if lookup[name].robot == failed:
            holding = sorted(l for l in state if l.startswith(f"Holding(r{failed}"))
            done, rest = serial_run(policy, state, survivors)
            out.append(dict(step=k, next_action=name, holding=holding,
                            completed=done, steps_after=len(rest)))
        state = lookup[name].apply(state)
    return out


def summarize(runs: list[dict]) -> dict:
    ok = [r for r in runs if r["success"]]
    return dict(
        success=f"{len(ok)}/{len(runs)}",
        stalled=sum(r["reason"] == "stalled" for r in runs),
        left_roa=sum(r["roa_violations"] > 0 for r in runs),
        chain_rejections=sum(r["chain_rejections"] for r in runs),
        makespan=round(mean(r["makespan"] for r in ok), 1) if ok else None,
        max_parallel=max(r["max_parallel"] for r in runs),
    )


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--trials", type=int, default=50)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="outputs/real_robot_tasks/check.json")
    args = p.parse_args()

    report = {}
    for case in (t1(), t2(), t3("equal"), t3("subset"), t3("overlap")):
        policy = RankedPolicy(case, time_limit=60)
        entry = dict(branches=len(policy.branches),
                     planning_seconds=round(policy.planning_seconds, 3),
                     single_robot_reaches_goal={
                         r: reachable(case, {r}, case.start) for r in range(case.robots)})
        rng = random.Random(args.seed)
        draws = [draw_durations(case, rng) for _ in range(args.trials)]
        rules = {}
        for rule in RULES + EXTRA_RULES:
            runs = [simulate(policy, d, rule) for d in draws]
            rules[rule] = summarize(runs)
            if rule in ("rank_chain",) + EXTRA_RULES:
                rules[rule]["invariant_violations"] = sum(r["invariant_violations"] for r in runs)
                rules[rule]["ranks_decreasing"] = all(r["leader_ranks_strictly_decreasing"]
                                                      for r in runs)
                rules[rule]["bound_exceeded"] = sum(r["bound_exceeded"] for r in runs)
                rules[rule]["max_time_to_bound"] = round(
                    max(r["makespan"] / r["bound"] for r in runs if r["success"]), 2)
        serial = rules["serial"]["makespan"]
        for rule in ("rank_chain",) + EXTRA_RULES + ("bt_gate",):
            if serial and rules[rule]["makespan"]:
                rules[rule]["makespan_vs_serial"] = round(rules[rule]["makespan"] / serial, 2)
        entry["rules"] = rules
        if case.name == "T2":
            entry["takeover_r0"] = takeover(policy, failed=0)
        report[case.name] = entry

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
