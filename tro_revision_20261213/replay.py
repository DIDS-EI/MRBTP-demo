"""Fault-free commit-epoch comparisons and an explicit delayed arbiter clock (ms)."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from physical import CASES, RULES, OG, OUT, make_scene, runner, domains
from dispatchers import Baseline, EXTRA, PSI, audit
from crosstree.dispatch import Dispatcher, Flight
from examples.rank_chain_concurrency.executor import interferes, potential
from examples.rank_chain_concurrency.legacy_sweep import run_case

DELTAS = (0, 10, 50, 100, 250, 500, 1000)
ARCHIVE = OG / "outputs/crosstree/batch_l1"
MOBILE = "og_fetch_go2"


def write_csv(name, data):
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for x in data for k in x)))
        writer.writeheader()
        writer.writerows(data)


def source(name, rule, seed):
    stem = f"{name}__{rule}__s{seed}.json"
    base = ARCHIVE if name == MOBILE and rule in RULES else OUT / "closed_loop"
    return json.loads((base / stem).read_text())


def calibrate(name, seed):
    records = [source(name, "serial", seed)]
    if name == "sorting":
        records.append(source(name, "bt_gate_is", seed))
    durations = {}
    for rec in records:
        if not rec["success"] or rec["skill_failures"] or rec["mismatch_literals"]:
            return None
        for event in rec["timeline"]:
            assert event["status"] == "committed"
            durations.setdefault(event["action"], round(1000 * (event["end"] - event["start"])))
    return durations


def build(name):
    start = source(name, "serial", 0)["start_state"]
    task = make_scene(name, 0, 1.)[0]
    case, _, _, _ = domains.build_case(task, start)
    return runner.PhysicalPolicy(case, time_limit=5.)


def run(p, rule, duration, delta=0, horizon=900000):
    """Command received at t+delta, skill ends at t+delta+d, report at t+2delta+d."""
    case, state = p.case, p.case.start
    dispatch = (Baseline(p, rule) if rule in EXTRA else
                Dispatcher(p, rule, progress_ref="locked", unlock="none"))
    flights, events, trials = [], [], []
    seen, now, period = {}, 0, None
    while True:
        for f in list(flights):
            if f.meta["report"] == now:
                state = f.action.apply(state)
                flights.remove(f)
                if rule in EXTRA:
                    dispatch.commit(f.action)
        if p.goal <= state and all(not (f.action.delete & p.goal) for f in flights):
            reason = "goal"
            break
        if rule not in EXTRA:
            key = (state, dispatch.locked.index if dispatch.locked else None,
                   tuple((f.action.name, f.meta["report"] - now) for f in flights))
            if key in seen:
                period = now - seen[key]
                reason = "cycle"
                break
            seen[key] = now
            started = dispatch.decide(state, flights)
            if rule == PSI:
                trials.extend(dict(time=now, **x) for x in audit(p, state, flights, started, dispatch.locked))
        else:
            started = [Flight(len(events) + i, a, None, False)
                       for i, a in enumerate(dispatch.ready(state, [f.action for f in flights]))]
        for f in started:
            a = f.action
            assert a.pre <= state and not any(interferes(a, g.action) for g in flights)
            d = duration[a.name]
            assert d > 0
            f.meta = dict(id=len(events), action=a.name, robot=a.robot, leader=f.leader,
                          grant=now, start=now + delta, end=now + delta + d, report=now + 2*delta + d)
            flights.append(f)
            events.append(f.meta)
        if not flights:
            reason = "stalled"
            break
        now = min(f.meta["report"] for f in flights)
        if now > horizon:
            now, reason = horizon, "budget"
            break
    busy = [sum(max(0, min(now, f["end"]) - f["start"]) for f in events if f["robot"] == r)
            for r in range(case.robots)]
    total = now * case.robots
    summary = dict(scene=case.name, rule=rule, delta_ms=delta, success=reason == "goal",
                   reason=reason, period_ms=period, time_s=now/1000, admissions=len(events),
                   utilization=sum(busy)/total if total else None, busy_ms=busy, checks=len(trials),
                   threats=sum(bool(x["carried"]) for x in trials),
                   rejects=sum(x["reject"] for x in trials),
                   unguarded=sum(not x["guarded"] for x in trials))
    if rule == PSI:
        q, upper = len(dispatch.phase_ranks), potential(p, case.start) + 1
        bound = q * (max(duration.values()) + 2*delta)
        assert all(f["report"] - f["grant"] <= max(duration.values()) + 2*delta for f in events)
        summary.update(q=q, q_upper=upper, bound_s=bound/1000, dmax_s=max(duration.values())/1000,
                       bound_ok=(reason == "goal" and now <= bound and q <= upper
                                 and not dispatch.log["invariant_violations"]
                                 and dispatch.summary()["phase_ranks_strictly_decreasing"]),
                       arbiter_messages=2*len(events), broadcasts=0, ranks=dispatch.phase_ranks)
    if rule == "bt_gate_is":
        summary.update(broadcasts=2*len(events))
    if rule == "fd":
        summary.update(fd_calls=dispatch.fd.calls, fd_plan=dispatch.fd.plan_names, fd_status=dispatch.fd.status)
    if rule == "auction":
        summary.update(auctions=dispatch.records)
    return summary, events, trials


def main(no_fd=False):
    data, audit_log, legacy, inputs = [], [], [], []
    for name in (*CASES, MOBILE):
        p = build(name)
        for seed in range(20 if name == MOBILE else 10):
            duration = calibrate(name, seed)
            inputs.append(dict(scene=name, seed=seed, durations_ms=duration,
                               reason="complete" if duration else "non-clean calibration"))
            if duration is None:
                continue
            assert set(duration) == {a.name for a in p.case.actions}
            for rule in (*RULES, *EXTRA):
                if no_fd and rule == "fd":
                    continue
                for delta in (DELTAS if rule == PSI else (0,)):
                    row, events, checks = run(p, rule, duration, delta)
                    row["seed"] = seed
                    data.append(row)
                    audit_log.append(dict(scene=name, seed=seed, rule=rule, delta_ms=delta,
                                          events=events, checks=checks))
            # The native IS runtime has its own step/commit semantics, not seconds.
            counts = run_case(p.case, {k: round(v/20) for k, v in duration.items()}, 45000, 5.)
            legacy.append(dict(scene=name, seed=seed, **counts))
        print(name, "complete", flush=True)
    write_csv("replay.csv", data)
    for name, x in [("clocks", inputs), ("replay_events", audit_log), ("native_is", legacy)]:
        (OUT / f"{name}.json").write_text(json.dumps(x, indent=1))
    print("Bound checks", sum(r.get("bound_ok", 0) for r in data), "/", sum(r["rule"] == PSI for r in data))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fd", action="store_true")
    main(ap.parse_args().no_fd)
