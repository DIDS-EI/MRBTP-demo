"""Closed-loop MuJoCo experiment; each completed trial is atomically checkpointed."""
import argparse
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import product
from time import perf_counter

from cell import model, Cell, DT, PASS
from domain import OUT, RULES, CASES, kitchen, portion, register, write
from crosstree.dispatch import Dispatcher, Flight
from dispatchers import PSI, audit, Baseline, EXTRA
from examples.rank_chain_concurrency.executor import interferes
from examples.rank_chain_concurrency.ranked import RankedPolicy
from examples.concurrency_discrimination.model import facts
from examples.mr_bench.search import Space


def observe(cell, order):
    labels = [x for i, x in enumerate(cell.labels) if cell.stock(i)]
    for r, job in enumerate(order):
        received = [x for i, x in enumerate(cell.labels) if cell.in_bowl(r, i)]
        if not received:
            labels.append("empty"+job)
        elif len(received) == 1 and received[0] in kitchen.MENU[job].split():
            at_pass = abs(cell.bowl[r].xpos[0]-PASS) < .01
            labels.append(("done" if at_pass else "ready")+job)
    return facts(*labels)


@lru_cache(maxsize=1)
def compiled():
    return model()


def run(policy, rule, seed, render=False, terminal=None):
    start = perf_counter()
    c = policy.case
    order, stock = c.name.split("_")[:3], c.name.split("_")[3:]
    cell = Cell(compiled(), seed, stock)
    initial = cell.snapshot()
    state = observe(cell, order)
    assert state == c.start
    base = rule in EXTRA
    disp = Baseline(policy, rule) if base else Dispatcher(
        policy, rule, seed=seed, progress_ref="locked", unlock="none")
    flights, log, checks = [], [], []
    completed, seen = set(), {state}
    stall, hold, t = 0, 0, 0
    reason, mismatch, snap = "time_limit", [], False
    if render:
        cell.render(OUT / "initial.png")
    while t < 45000:
        now = t/50
        epoch = t == 0 or bool(completed)
        if completed:
            for f in list(flights):
                if f.action.robot not in completed:
                    continue
                flights.remove(f)
                state = f.action.apply(state)
                f.meta.update(end=now, status="committed", measurement=cell.snapshot())
                if base:
                    disp.commit(f.action)
            touched = set()
            for f in flights:
                touched.update(f.action.pre | f.action.add | f.action.delete)
            mismatch = sorted((observe(cell, order) ^ state) - touched)
            if mismatch:
                reason = "physical_mismatch"
                break
            if state in seen:
                reason = "cycle"
                break
            seen.add(state)
        if any(job["age"] >= 750 for job in cell.active.values()):
            reason = "skill_timeout"
            break
        if c.goal <= state and not flights:
            hold = hold+1 if c.goal <= observe(cell, order) else 0
            if hold == 50:
                reason = "goal"
                break
        else:
            if base:
                new = [Flight(len(log)+i, a, None, False) for i, a in enumerate(
                    disp.ready(state, [g.action for g in flights]))]
            else:
                new = disp.decide(state, flights)
                if rule == PSI and epoch:
                    checks.extend(dict(t=now, **item) for item in audit(
                        policy, state, flights, new, disp.locked))
            for f in new:
                a = f.action
                assert a.pre <= state and not any(interferes(a, g.action) for g in flights)
                x = portion(a)
                cell.start(a.robot, None if x is None else stock.index(x))
                f.meta.update(action=a.name, robot=a.robot, fruit=x, start=now, leader=f.leader,
                              rank=f.branch.rank if f.branch else None, end=None, status="running")
                flights.append(f)
                log.append(f.meta)
            stall = 0 if flights else stall+1
            if stall > 101:
                reason = "stalled"
                break
        completed = cell.tick()
        t += 1
        if render and not snap and any(.39 < b.xpos[2] < .48 for b in cell.food):
            cell.render(OUT / "drop.png")
            snap = True
    final = observe(cell, order)
    if terminal is not None:
        terminal.append(cell)
    if render:
        cell.render(OUT / f"{rule}_end.png")
    if base:
        info = dict(disp.log, auctions=disp.records)
        if rule == "fd":
            info.update(plan=disp.fd.plan_names, calls=disp.fd.calls, status=disp.fd.status)
    else:
        info = disp.summary()
    makespan = max(a["end"] for a in log) if reason == "goal" else None
    busy = sum((a["end"] or t*DT)-a["start"] for a in log)
    return dict(task=c.name, rule=rule, seed=seed, reason=reason, success=reason == "goal",
                makespan_s=makespan, elapsed_s=t/50, busy_s=busy, wall_s=perf_counter()-start,
                idle=1-busy/(3*makespan) if makespan else None,
                randomization=cell.params, initial=initial, final=cell.snapshot(), drops=cell.drops,
                timeline=log, checks=checks, dispatcher=info, mismatch=mismatch,
                final_state=sorted(state), final_observed=sorted(final), goal_samples=hold,
                dead_end=Space(c.actions, final, c.goal).bfs()["proven_unsolvable"]
                if reason == "stalled" else None)


def batch(arg):
    name, lo, hi = arg
    c = CASES[name]
    register(c)
    p = RankedPolicy(c)
    counts = Counter()
    for seed, rule in product(range(lo, hi), RULES):
        path = OUT / "raw" / name / f"{rule}__s{seed}.json"
        if path.exists():
            counts["cached"] += 1
            continue
        result = run(p, rule, seed)
        write(path, result)
        counts[result["reason"]] += 1
    print(name, dict(counts), flush=True)
    return counts


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--seeds", type=int, nargs=2, default=(0, 10))
    ap.add_argument("--cases", nargs="+", default=list(CASES))
    ap.add_argument("--render", action="store_true")
    args = ap.parse_args()
    assert os.environ.get("PYTHONHASHSEED") == "0"
    if args.render:
        OUT.mkdir(parents=True, exist_ok=True)
        p = RankedPolicy(CASES["dice_press_zest_apple_banana_orange"])
        for r in (PSI, "noprogress_action_candidates"):
            print(r, run(p, r, 0, render=True)["reason"])
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            print(sum(pool.map(batch, [(name, *args.seeds) for name in args.cases]), Counter()))
