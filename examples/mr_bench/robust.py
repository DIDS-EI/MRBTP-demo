"""Execution under robot failures.

Failure semantics follow the paper's robustness experiments: when an action
completes, with probability FP its robot leaves the team for the rest of the
trial (``permanent``; the effect is applied), or the action has no effect and
the robot stays (``transient``).

run_psi          sigma^Psi (progress-preserving concurrent rule) restricted to
                 the surviving robots; with FP = 0 it coincides with
                 executor.simulate(..., "pred_progress").
run_independent  BT-Expansion: every robot runs its own independently planned
                 branches on the real state (common gate, no intentions).
run_plan         a sequential plan executed serially: ``fixed`` fails when the
                 assigned robot is gone, ``reassign`` gives the step to another
                 surviving holder of the same label, ``replan`` searches a new
                 plan with the surviving robots after every loss.
"""
from __future__ import annotations

import random
from typing import Callable, Optional

from examples.concurrency_discrimination.model import Action, State
from examples.rank_chain_concurrency.executor import apply_effects, interferes
from examples.rank_chain_concurrency.ranked import Branch, RankedPolicy
from .search import Space


def _predicted(state: State, flights) -> State:
    for _, a, _ in sorted(flights, key=lambda f: f[0]):
        state = (state - a.delete) | a.add
    return state


def _complete(state, flights, t, rng, fp, mode, alive, log):
    for f in sorted([f for f in flights if f[2] == t], key=lambda f: f[0]):
        flights.remove(f)
        a = f[1]
        fail = fp > 0 and rng.random() < fp
        if fail:
            log["failures"] += 1
        if not (fail and mode == "transient"):
            state = (state - a.delete) | a.add
        if fail and mode == "permanent":
            alive.discard(a.robot)
    return state


def run_psi(policy: RankedPolicy, durations: dict, *, fp: float = 0.0,
            mode: str = "permanent", seed: int = 0, horizon: Optional[int] = None,
            progress: bool = True) -> dict:
    case, goal = policy.case, policy.goal
    rng = random.Random(seed)
    alive = set(range(case.robots))
    dmax = max(durations.values())
    if horizon is None:
        horizon = min(8000, 6 * (len(policy.branches) + 2) * dmax + 50)
    state, flights, ids = case.start, [], 0
    locked: Optional[Branch] = None
    goal_time, reason, t = None, "horizon", 0
    log = dict(failures=0)

    def potential(view: State) -> Optional[int]:
        if goal <= view:
            return -1
        b = next((b for b in policy.valid(view) if b.robot in alive), None)
        return None if b is None else b.rank

    def lock(view: State) -> Optional[Branch]:
        if goal <= view:
            return None
        return next((b for b in policy.valid(view) if b.robot in alive), None)

    def start(a: Action) -> None:
        nonlocal ids
        flights.append((ids, a, t + durations[a.name]))
        ids += 1

    while t <= horizon:
        state = _complete(state, flights, t, rng, fp, mode, alive, log)
        if goal <= state:
            if goal_time is None:
                goal_time = t
            if not flights:
                reason = "goal"
                break
            t += 1
            continue
        goal_time = None
        busy = {f[1].robot for f in flights}
        pred = _predicted(state, flights)
        # As in executor.simulate, a locked leader is kept until it starts; it
        # is re-chosen only when its robot has left the team.
        if locked is not None and locked.robot not in alive:
            locked = None
        if locked is None:
            locked = lock(pred)
        while (locked is not None and locked.robot not in busy
               and locked.action.pre <= state
               and not any(interferes(locked.action, f[1]) for f in flights)):
            start(locked.action)
            busy.add(locked.robot)
            pred = _predicted(state, flights)
            locked = lock(pred)
        if locked is not None and not goal <= pred:
            for robot in sorted(alive):
                if robot in busy or robot == locked.robot:
                    continue
                for b in policy.branches:
                    if (b.robot != robot or not b.guard <= pred
                            or not b.action.pre <= state or b.target <= pred
                            or any(interferes(b.action, f[1]) for f in flights)
                            or interferes(b.action, locked.action)):
                        continue
                    if progress:
                        psi = potential(apply_effects(apply_effects(pred, b.action),
                                                      locked.action))
                        if psi is None or psi >= locked.rank:
                            continue
                    start(b.action)
                    busy.add(robot)
                    pred = _predicted(state, flights)
                    break
        if not flights:
            reason = "stalled"
            break
        t += 1
    return dict(success=reason == "goal", reason=reason,
                makespan=goal_time if reason == "goal" else None,
                failures=log["failures"], alive=len(alive), state=state,
                alive_set=frozenset(alive))


def run_independent(branches: list[list[tuple[State, Action]]], case, durations: dict, *,
                    fp: float = 0.0, mode: str = "permanent", seed: int = 0,
                    horizon: Optional[int] = None) -> dict:
    goal = case.goal
    rng = random.Random(seed)
    alive = set(range(case.robots))
    dmax = max(durations.values())
    if horizon is None:
        horizon = min(8000, 6 * (sum(map(len, branches)) + 2) * dmax + 50)
    state, flights, ids = case.start, [], 0
    goal_time, reason, t = None, "horizon", 0
    log = dict(failures=0)
    seen: dict[tuple, int] = {}
    while t <= horizon:
        state = _complete(state, flights, t, rng, fp, mode, alive, log)
        if goal <= state:
            if goal_time is None:
                goal_time = t
            if not flights:
                reason = "goal"
                break
            t += 1
            continue
        goal_time = None
        busy = {f[1].robot for f in flights}
        for robot in sorted(alive):
            if robot in busy:
                continue
            a = next((a for guard, a in branches[robot]
                      if guard <= state and a.pre <= state), None)
            if a is None or any(interferes(a, f[1]) for f in flights):
                continue
            flights.append((ids, a, t + durations[a.name]))
            ids += 1
        if not flights:
            reason = "stalled"
            break
        key = (state, tuple(sorted((f[1].name, f[2] - t) for f in flights)))
        if fp == 0 and key in seen:
            reason = "livelock"
            break
        seen[key] = t
        t += 1
    return dict(success=reason == "goal", reason=reason,
                makespan=goal_time if reason == "goal" else None,
                failures=log["failures"], alive=len(alive))


def run_plan(task, plan: list[Action], *, strategy: str, fp: float, mode: str,
             seed: int, replanner: Optional[Callable] = None,
             horizon: int = 8000) -> dict:
    case = task.case
    rng = random.Random(seed)
    alive = set(range(case.robots))
    by_label: dict[str, list[Action]] = {}
    for a in case.actions:
        by_label.setdefault(task.labels[a.name], []).append(a)
    state, t, queue = case.start, 0, list(plan)
    replans = failures = 0
    reason = "plan_exhausted"
    while True:
        if case.goal <= state:
            reason = "goal"
            break
        if not queue or t > horizon:
            reason = "plan_exhausted" if not queue else "horizon"
            break
        a = queue[0]
        if a.robot not in alive or not a.pre <= state:
            if strategy == "reassign":
                alt = [b for b in by_label[task.labels[a.name]]
                       if b.robot in alive and b.pre <= state]
                if not alt:
                    reason = "no_holder"
                    break
                a = queue[0] = alt[0]
            else:
                reason = "robot_lost"
                break
        t += task.durations[a.name]
        fail = fp > 0 and rng.random() < fp
        if fail:
            failures += 1
            if mode == "transient":
                continue
        state = (state - a.delete) | a.add
        queue.pop(0)
        if fail and mode == "permanent":
            alive.discard(a.robot)
            if strategy == "replan" and not case.goal <= state:
                replans += 1
                new = replanner(state, alive)
                if new is None:
                    reason = "replan_failed"
                    break
                queue = new
    return dict(success=reason == "goal", reason=reason,
                makespan=t if reason == "goal" else None,
                failures=failures, replans=replans, alive=len(alive))


def make_replanner(case, cap: int = 20000) -> Callable:
    def replan(state, alive):
        space = Space(case.actions, state, case.goal, alive)
        return space.gbfs(cap=cap)
    return replan


__all__ = ["run_psi", "run_independent", "run_plan", "make_replanner"]
