"""Analytical sanity checks of proposed problems, not MRBTP/robot experiments."""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
from fractions import Fraction
import hashlib
from itertools import product
import json
from pathlib import Path


def safe(state):
    holders, phase = state
    return phase != "active" or holders != 0


def transitions(state):
    holders, phase = state
    for bit in (1, 2):
        if holders & bit:
            yield f"release_{bit}", (holders ^ bit, phase)
        else:
            yield f"support_{bit}", (holders | bit, phase)
    if phase == "waiting" and holders:
        yield "enter", (holders, "active")
    if phase == "active":
        yield "exit", (holders, "done")


def a_check():
    states = list(product(range(4), ("waiting", "active", "done")))
    valid = {s for s in states if safe(s)}
    admissible = {(s, event, target) for s in valid for event, target in transitions(s) if safe(target)}
    formula = {(s, event, target) for s in valid for event, target in transitions(s)
               if not event.startswith("release_") or s[1] != "active" or target[0] != 0}
    assert admissible == formula
    reachable_goal = {(0, "done")}
    while True:
        updated = reachable_goal | {s for s, _, target in admissible if target in reachable_goal}
        if updated == reachable_goal:
            break
        reachable_goal = updated
    assert reachable_goal == valid
    observations = defaultdict(list)
    for s in valid:
        if s[0] & 1:
            observations[bool(s[0])].append((s, safe((s[0] ^ 1, s[1]))))
    alias = [dict(state=list(s), release_a_safe=allowed)
             for s, allowed in observations[True]]
    assert len({item["release_a_safe"] for item in alias}) == 2
    trace = [(1, "waiting"), (1, "active"), (3, "active"), (2, "active"), (2, "done"), (0, "done")]
    events = ["enter", "support_2", "release_1", "exit", "release_2"]
    assert all((s, event, target) in admissible for s, event, target in zip(trace, events, trace[1:]))
    abrupt_failure = (0, "active")
    assert not safe(abrupt_failure)
    concurrent_source = (3, "active")
    individual_targets = [(2, "active"), (1, "active")]
    assert all(safe(s) for s in individual_targets)
    assert not safe((0, "active"))
    assert (concurrent_source, "release_1", individual_targets[0]) in admissible
    assert (individual_targets[0], "release_2", (0, "active")) not in admissible
    return dict(model="explicitly invented two-provider/one-consumer finite sanity model; no physical task evidence",
                assumptions=["atomic observable support/release events", "voluntary releases controllable",
                             "no exogenous failure in nominal supervisor", "exit can complete if scheduled"],
                states=len(states), safe_states=len(valid), safe_edges=len(admissible),
                weak_observation="only support_present, same observation for all illustrated states",
                aliased_release_decisions=alias,
                exact_local_guard_matches_full_state_enumeration=True,
                every_safe_state_has_path_to_done=True,
                universal_liveness_not_proved="scheduler can refuse exit forever; safety and coaccessibility are not liveness",
                transfer_trace=[dict(state=list(s), event=event) for s,event in zip(trace, events+["goal"])],
                last_provider_uncontrollable_failure_is_unsafe=True,
                concurrent_release=dict(initial=[3,"active"], individual_release_safe=[True,True],
                                        simultaneous_release_safe=False, serialized_recheck_blocks_second_release=True,
                                        interpretation="ordinary synchronization resolves this toy race; separate local guards do not compose automatically"),
                interpretation="need dependency/ownership information, but classical state-based safety supervision fully solves this model; no novel algorithm established")


def b_check():
    rows = []
    for distance, speed, transfer, deadline in product(range(6), (1, 2), (1, 2), (1, 2, 4)):
        arrival = Fraction(distance, speed) + transfer
        closed_form = arrival <= deadline
        target = 2 * distance
        queue = deque([(0, 0, 0)])
        seen = {(0, 0, 0)}
        success = False
        while queue:
            position, handoff_ticks, ticks = queue.popleft()
            if position == target and handoff_ticks == 2 * transfer:
                success = True
                break
            if ticks >= 2 * deadline:
                continue
            successors = [(position, handoff_ticks, ticks+1)]
            if position < target:
                successors.append((min(target, position+speed), handoff_ticks, ticks+1))
            else:
                successors.append((position, min(2*transfer, handoff_ticks+1), ticks+1))
            for successor in successors:
                if successor not in seen:
                    seen.add(successor)
                    queue.append(successor)
        assert success == closed_form
        rows.append(dict(distance=distance, speed=speed, transfer_seconds=transfer, deadline_seconds=deadline,
                         arrival_fraction=str(arrival), feasible=success))
    near = next(r for r in rows if (r["distance"], r["speed"], r["transfer_seconds"], r["deadline_seconds"]) == (1,1,1,2))
    far = next(r for r in rows if (r["distance"], r["speed"], r["transfer_seconds"], r["deadline_seconds"]) == (3,1,1,2))
    assert near["feasible"] and not far["feasible"]
    return dict(model="invented obstacle-free 1D bounded-speed arrival plus deterministic handoff; not rigid-body dynamics",
                assumptions=["original support persists through deadline", "handoff has known duration",
                             "no contact, collision, acceleration or disturbance uncertainty"],
                configurations=len(rows), exact_half_second_reachability_matches_formula=True,
                feasible=sum(r["feasible"] for r in rows), examples=[near,far], rows=rows,
                interpretation="skill identity alone misses time/geometry, but elementary reachability already gives the exact answer; not a new handover theorem")


def c_check():
    models = {
        "spring_supported": {"normal_success": {"open":True}, "running": {"open":True},
                             "abort": {"open":False}},
        "latched_open": {"normal_success": {"open":True}, "running": {"open":True},
                         "abort": {"open":True}},
    }
    outcomes = []
    for model, consumer_active in product(models, (False,True)):
        abstraction = dict(running=models[model]["running"], nominal_post=models[model]["normal_success"])
        allowed = not consumer_active or models[model]["abort"]["open"]
        interface_answer = not consumer_active or models[model]["abort"]["open"]
        assert interface_answer == allowed
        outcomes.append(dict(model=model, consumer_active=consumer_active, nominal_interface=abstraction,
                             interrupt_post=models[model]["abort"], immediate_abort_safe=allowed))
    active = [r for r in outcomes if r["consumer_active"]]
    assert active[0]["nominal_interface"] == active[1]["nominal_interface"]
    assert active[0]["immediate_abort_safe"] != active[1]["immediate_abort_safe"]
    return dict(model="invented two-skill interruption truth table, not a measured door task",
                rows=outcomes, nominal_interface_aliases_different_abort_results=True,
                explicit_abort_outcome_suffices_in_this_model=True,
                interpretation="normal pre/post alone insufficient; ProSkill-style explicit interrupt effects/full state machine express the distinction; no new interface synthesis/minimality result")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = dict(schema_version=1, date="2026-11-11", kind="analytical_problem_discrimination",
                  not_robot_benchmarks=True, invented_examples_explicit=True,
                  A=a_check(), B=b_check(), C=c_check(),
                  tests="assertions enabled and passed for full finite transition enumeration, exact rational reachability and interruption truth table",
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  decision="A retained only as structural synthesis research hypothesis; none of A/B/C has established algorithmic novelty")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps(dict(output=str(args.out), A=dict(states=report["A"]["states"],safe=report["A"]["safe_states"],edges=report["A"]["safe_edges"]),
                          B=dict(cases=report["B"]["configurations"],feasible=report["B"]["feasible"]),
                          C=dict(rows=len(report["C"]["rows"])), all_assertions_passed=True,
                          new_robot_experiments=0, novelty_proven=False), ensure_ascii=False))


if __name__ == "__main__":
    main()
