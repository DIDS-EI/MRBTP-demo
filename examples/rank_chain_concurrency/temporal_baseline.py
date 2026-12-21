"""Temporal-planner baseline: OPTIC on the same grounded tasks and durations.

Every grounded action ``a`` of robot ``r`` becomes a PDDL2.1 durative action
with duration d(a):

    condition  (at start pre(a)) (over all pre(a)) (at end pre(a)) (at start (free r))
    effect     (at start (not (free r))) (at end (free r))
               (at end add(a)) (at end (not del(a)))

so effects apply at commit, as in the execution model of the paper, one robot
runs one action at a time, and the precondition must hold throughout, including
at commit, where the execution layer checks it again (without the at-end
condition a delete committed at the same instant would be accepted). OPTIC is run in its default
anytime mode under a wall-clock budget; the last plan printed before the
budget is the reported one. Every reported plan is checked with VAL
(``validate -t 0.001``). OPTIC separates dependent happenings by epsilon =
0.001, so the makespan in ticks is floor(end time + 1e-6) as long as fewer than
1000 epsilons accumulate (asserted).

The OPTIC sources (planningfellowship2024/optic, C++17 port of OPTIC from
https://sourceforge.net/projects/tsgp/files/OPTIC/) are built with CLP/CBC
under third_party/optic/release; see third_party/optic/BUILD_MACOS.md.
"""
from __future__ import annotations

import math
import os
import re
import signal
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPTIC = ROOT / "third_party/optic/release/optic/optic-clp"
VALIDATE = ROOT / "third_party/optic/release/VALfiles/validate"
PLAN_LINE = re.compile(r"^\s*(\d+(?:\.\d+)?):\s*\((a\d+)\)\s*\[(\d+(?:\.\d+)?)\]")


def to_pddl(case, durations) -> tuple[str, str, dict[str, str]]:
    facts = set(case.start) | set(case.goal)
    for a in case.actions:
        facts |= a.pre | a.add | a.delete
    code = {f: f"p{i}" for i, f in enumerate(sorted(facts))}
    robots = sorted({a.robot for a in case.actions})
    preds = " ".join(f"({x})" for x in code.values())
    preds += " " + " ".join(f"(free{r})" for r in robots)
    lines = ["(define (domain team) (:requirements :strips :durative-actions)",
             f"(:predicates {preds})"]
    names = {}
    for i, a in enumerate(case.actions):
        op = f"a{i}"
        names[op] = a.name
        cond = [f"(at start (free{a.robot}))"]
        cond += [f"(at start ({code[x]}))" for x in sorted(a.pre)]
        cond += [f"(over all ({code[x]}))" for x in sorted(a.pre)]
        cond += [f"(at end ({code[x]}))" for x in sorted(a.pre)]
        eff = [f"(at start (not (free{a.robot})))", f"(at end (free{a.robot}))"]
        eff += [f"(at end ({code[x]}))" for x in sorted(a.add)]
        eff += [f"(at end (not ({code[x]})))" for x in sorted(a.delete)]
        lines.append(f"(:durative-action {op} :parameters () "
                     f":duration (= ?duration {int(durations[a.name])}) "
                     f":condition (and {' '.join(cond)}) :effect (and {' '.join(eff)}))")
    lines.append(")")
    init = " ".join([f"({code[x]})" for x in sorted(case.start)]
                    + [f"(free{r})" for r in robots])
    goal = " ".join(f"({code[x]})" for x in sorted(case.goal))
    problem = f"(define (problem task) (:domain team)\n(:init {init})\n(:goal (and {goal})))\n"
    return "\n".join(lines) + "\n", problem, names


def _parse(stdout: str):
    """Plans in the order OPTIC printed them, each as (seconds, [(start, op, dur)])."""
    plans, current, found_at = [], None, None
    for line in stdout.splitlines():
        if "Solution Found" in line or "Plan found with metric" in line:
            if current:
                plans.append((found_at, current))
            current = []
            found_at = None
            continue
        if current is None:
            continue
        m = re.match(r";\s*Time\s+(\d+(?:\.\d+)?)", line)
        if m:
            found_at = float(m.group(1))
            continue
        m = PLAN_LINE.match(line)
        if m:
            current.append((float(m.group(1)), m.group(2), float(m.group(3))))
        elif current and not line.startswith(";"):
            plans.append((found_at, current))
            current = None
    if current:
        plans.append((found_at, current))
    return plans


def run_optic(case, durations, budget: float) -> dict:
    out = dict(status="unavailable", budget=budget)
    if not OPTIC.is_file():
        return out
    if set(case.goal) <= set(case.start):
        return dict(out, status="solved", makespan=0, first_makespan=0, plans=0,
                    first_seconds=0.0, wall_seconds=0.0, validated=True)
    domain, problem, names = to_pddl(case, durations)
    with tempfile.TemporaryDirectory(prefix="mrb_optic_") as tmp:
        d = Path(tmp)
        (d / "domain.pddl").write_text(domain)
        (d / "problem.pddl").write_text(problem)
        started = time.perf_counter()
        proc = subprocess.Popen([str(OPTIC), "domain.pddl", "problem.pddl"], cwd=d,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, start_new_session=True)
        try:
            stdout, _ = proc.communicate(timeout=budget)
            ended = "exhausted"
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                proc.kill()
            stdout, _ = proc.communicate()
            ended = "budget"
        wall = time.perf_counter() - started
        plans = _parse(stdout or "")
        if not plans:
            unsolvable = ended == "exhausted" and "Problem unsolvable" in (stdout or "")
            return dict(out, status="unsolvable" if unsolvable else "no_plan",
                        ended=ended, wall_seconds=wall)

        def makespan(plan):
            end = max(s + du for s, _, du in plan)
            ticks = math.floor(end + 1e-6)
            assert end - ticks < 0.999, "too many epsilon separations"
            return ticks, end

        def valid(plan):
            lines = [f"{s:.3f}: ({op}) [{du:.3f}]" for s, op, du in plan]
            (d / "plan.txt").write_text("\n".join(lines) + "\n")
            val = subprocess.run([str(VALIDATE), "-t", "0.001", "domain.pddl", "problem.pddl",
                                  "plan.txt"], cwd=d, capture_output=True, text=True, timeout=60)
            return "Plan valid" in val.stdout or "Successful plans" in val.stdout

        # the best plan that VAL accepts; OPTIC occasionally prints a plan with
        # mutex happenings at the same instant
        ranked = sorted(plans, key=lambda p: makespan(p[1])[1])
        best = next((p for p in ranked if valid(p[1])), None)
        validated = best is not None
        best = best or ranked[0]
        first = plans[0]
        return dict(out, status="solved", ended=ended, wall_seconds=wall,
                    plans=len(plans), validated=validated,
                    makespan=makespan(best[1])[0], end_time=makespan(best[1])[1],
                    first_makespan=makespan(first[1])[0], first_seconds=first[0],
                    best_seconds=best[0], actions=len(best[1]),
                    plan=[(s, names[op], du) for s, op, du in best[1]])


def dispatch_plan(case, plan, durations) -> dict:
    """Execute a temporal plan order-preservingly under the actual durations.

    The plan is serialized in the order of its commits (end times); since every
    precondition is also an at-end condition, interfering commits are
    epsilon-separated and this sequence is valid. Action i then waits for every
    earlier action j of the sequence that uses the same robot, interferes with
    it, or adds one of its preconditions, as in an action dependency graph; it
    starts at the latest commit of these and the plan's times are otherwise
    ignored. Actions that are not ordered commute, so the replay below checks
    every precondition at start and commit against the real state.
    """
    from .executor import apply_effects, interferes

    models = {a.name: a for a in case.actions}
    order = [models[name] for _, name in sorted(((s + du, n) for s, n, du in plan),
                                                 key=lambda x: x[0])]
    start, finish = [], []
    for i, a in enumerate(order):
        deps = [j for j in range(i) if interferes(a, order[j]) or order[j].add & a.pre]
        t = max((finish[j] for j in deps), default=0)
        start.append(t)
        finish.append(t + durations[a.name])
    events = sorted([(finish[i], 0, i) for i in range(len(order))]
                    + [(start[i], 1, i) for i in range(len(order))])
    state = case.start
    for _, kind, i in events:
        a = order[i]
        if not a.pre <= state:
            return dict(success=False, reason="false_precondition", makespan=None)
        if kind == 0:
            state = apply_effects(state, a)
    ok = case.goal <= state
    return dict(success=ok, reason="goal" if ok else "goal_missed",
                makespan=max(finish, default=0) if ok else None)


def run_optic_blind(case, durations, budget: float) -> dict:
    """OPTIC without duration information: unit durations, ADG-style dispatch."""
    planned = run_optic(case, {a.name: 1 for a in case.actions}, budget)
    out = {k: v for k, v in planned.items() if k not in ("plan", "makespan", "end_time",
                                                         "first_makespan")}
    if planned.get("status") != "solved" or not planned.get("validated"):
        return out
    executed = dispatch_plan(case, planned.get("plan", []), durations)
    return dict(out, executed_success=executed["success"], executed_reason=executed["reason"],
                makespan=executed["makespan"])


__all__ = ["to_pddl", "run_optic", "run_optic_blind", "dispatch_plan"]
