"""One duration, interference, cancellation and monitor contract for all groups."""
from __future__ import annotations

from time import perf_counter
from typing import Any

from examples.concurrency_discrimination.model import State
from examples.tro_baseline_pilot.execution import conflicts
from .cases import Trial
from .controllers import Repository, MRController, FDController
from .rebinding import METHOD as REBINDING_METHOD, RebindingController, verify_evidence

METHODS = ("mrbtp_no_is", "mrbtp_atomic_is", "fd_native_dag", "fd_plan_bt")


def prediction(state: State, active: dict[int, dict[str, Any]], models: Any) -> State:
    for flight in sorted(active.values(), key=lambda f: f["id"]):
        action = models[flight["name"]]
        state = (state - action.delete) | action.add
    return state


def run(trial: Trial, method: str, repository: Repository, *, horizon: int = 120,
        max_replans: int = 2, compute_budget: float = 30.0) -> dict[str, Any]:
    if method not in (*METHODS, REBINDING_METHOD) or horizon <= 0 or compute_budget <= 0:
        raise ValueError("invalid method or budget")
    if method == REBINDING_METHOD:
        max_replans = 0
    case, state = trial.case, trial.case.start
    models = {a.name: a for a in case.actions}
    kind = "mr" if method.startswith("mrbtp") else "fd"
    sharing = method == "mrbtp_atomic_is"
    active: dict[int, dict[str, Any]] = {}
    disabled: set[int] = set()
    events, generations, costs = [], [], []
    controller = None
    generation, next_id, replans, comm = 0, 0, 0, 0
    execution_seconds = 0.0
    terminal = "horizon_unknown"
    fault_exposed = False
    first_post_fault = None
    seen: set[Any] = set()

    def compute_used() -> float:
        return sum(c["planning_seconds"] + c["construction_seconds"] for c in costs) + execution_seconds

    def construct() -> str:
        nonlocal controller
        artifact = repository.get(kind, case, state)
        entry = dict(generation=generation, planning_seconds=artifact.seconds,
                     construction_seconds=0.0, artifact=artifact.detail,
                     status=artifact.status)
        costs.append(entry)
        if artifact.status not in ("solved", "generated_not_solvability_proof"):
            return artifact.status
        start = perf_counter()
        controller = (RebindingController(case, state, artifact.payload) if method == REBINDING_METHOD else
                      MRController(case, artifact.payload) if kind == "mr" else
                      FDController(case, state, artifact.payload, method == "fd_plan_bt"))
        entry["construction_seconds"] = perf_counter()-start
        generations.append(dict(generation=generation, state=sorted(state), evidence=controller.evidence()))
        return "ready"

    status = construct()
    if status != "ready":
        terminal = status
    tick = 0
    if status == "ready":
        for tick in range(horizon + 1):
            step_start = perf_counter()
            if trial.fault_tick == tick:
                before = state
                disabled.update(trial.disabled)
                state -= frozenset(f"P(available{r})" for r in trial.disabled)
                cancelled = []
                for robot in sorted(disabled):
                    if robot in active:
                        cancelled.append(active.pop(robot))
                        if method == REBINDING_METHOD:
                            controller.cancel(cancelled[-1]["token"])
                        comm += int(sharing)
                events.append(dict(kind="fault", tick=tick, disabled=sorted(disabled),
                                   before=sorted(before), after=sorted(state), cancelled=cancelled))
                fault_exposed = True
                seen.clear()
            for flight in sorted(list(active.values()), key=lambda f: f["id"]):
                if flight["due"] > tick:
                    continue
                action = models[flight["name"]]
                if action.robot in disabled or not action.pre <= state:
                    raise AssertionError("admission invariant was broken before completion")
                before = state
                state = action.apply(state)
                del active[action.robot]
                assert controller is not None
                controller.commit(flight["token"])
                comm += int(sharing)
                events.append(dict(kind="finish", tick=tick, flight=flight,
                                   before=sorted(before), after=sorted(state)))
                if fault_exposed and first_post_fault is None:
                    first_post_fault = tick
            if case.goal <= state:
                for flight in sorted(active.values(), key=lambda f: f["id"]):
                    events.append(dict(kind="cancel_on_goal", tick=tick, flight=flight))
                    if method == REBINDING_METHOD:
                        controller.cancel(flight["token"])
                    comm += int(sharing)
                active.clear()
                terminal = "goal"
                execution_seconds += perf_counter()-step_start
                break
            if tick == horizon or compute_used() >= compute_budget:
                terminal = "horizon_unknown" if tick == horizon else "compute_budget_unknown"
                execution_seconds += perf_counter()-step_start
                break
            while True:
                assert controller is not None
                selected = []
                for robot in range(case.robots):
                    if robot in disabled or robot in active:
                        continue
                    predicted = prediction(state, active, models) if sharing else state
                    proposal = controller.propose(robot, state, predicted)
                    if proposal is None:
                        continue
                    action = models[proposal[1]]
                    if action.robot != robot:
                        raise AssertionError("controller selected another robot's action")
                    reason = "accepted"
                    if not action.pre <= state:
                        reason = "real_precondition_wait"
                    elif any(conflicts(action, models[f["name"]]) for f in active.values()):
                        reason = "interference_wait"
                    selected.append(dict(robot=robot, name=action.name, token=proposal,
                                         predicted=sorted(predicted), reason=reason))
                    if reason != "accepted":
                        continue
                    flight = dict(id=next_id, generation=generation, robot=robot,
                                  name=action.name, token=proposal, start=tick,
                                  due=tick + trial.durations[action.name])
                    next_id += 1
                    active[robot] = flight
                    if method == REBINDING_METHOD:
                        controller.admit(proposal)
                    comm += int(sharing)
                    events.append(dict(kind="start", tick=tick, flight=flight, state=sorted(state),
                                       predicted=sorted(predicted)))
                events.append(dict(kind="selection", tick=tick, proposals=selected,
                                   active=sorted(f["id"] for f in active.values())))
                execution_seconds += perf_counter()-step_start
                if active:
                    break
                key = (state, tuple(sorted(disabled)))
                if replans >= max_replans or key in seen:
                    terminal = "stalled_unknown"
                    break
                seen.add(key)
                replans += 1
                generation += 1
                events.append(dict(kind="replan", tick=tick, generation=generation, state=sorted(state)))
                status = construct()
                if status != "ready":
                    terminal = status
                    break
                if compute_used() >= compute_budget:
                    terminal = "compute_budget_unknown"
                    break
                step_start = perf_counter()
            if terminal != "horizon_unknown":
                break
    return dict(method=method, terminal=terminal, success=case.goal <= state,
                budgets=dict(horizon=horizon, max_replans=max_replans, compute_budget=compute_budget),
                active=list(active.values()),
                fault_exposed=fault_exposed, disabled=sorted(disabled),
                finish_tick=tick if case.goal <= state else None, stopped_tick=tick,
                first_post_fault_finish=first_post_fault, replans=replans,
                communication=comm, events=events, generations=generations, costs=costs,
                metrics=dict(started=sum(e["kind"] == "start" for e in events),
                             completed=sum(e["kind"] == "finish" for e in events),
                             cancelled=sum(len(e["cancelled"]) for e in events if e["kind"] == "fault") +
                             sum(e["kind"] == "cancel_on_goal" for e in events),
                             logical_makespan=tick if case.goal <= state else None,
                             planning_seconds=sum(c["planning_seconds"] for c in costs),
                             construction_seconds=sum(c["construction_seconds"] for c in costs),
                             execution_seconds=execution_seconds,
                             charged_compute_seconds=compute_used()),
                final_state=sorted(state))


def replay(trial: Trial, report: dict[str, Any]) -> dict[str, Any]:
    if not __debug__:
        raise RuntimeError("replay requires Python without -O")
    models = {a.name: a for a in trial.case.actions}
    generations = {g["generation"]: g for g in report["generations"]}
    state = trial.case.start
    active: dict[int, dict[str, Any]] = {}
    disabled: set[int] = set()
    last_tick, next_id, faults, comm = -1, 0, 0, 0
    completed_occurrences = set()
    sharing = report["method"] == "mrbtp_atomic_is"
    if report["method"] == REBINDING_METHOD:
        assert report["replans"] == 0 and report["budgets"]["max_replans"] == 0
        assert len(generations) == len(report["generations"]) <= 1
        if generations:
            assert set(generations) == {0} and generations[0]["state"] == sorted(trial.case.start)
            verify_evidence(trial.case, trial.case.start, generations[0]["evidence"])
    for event in report["events"]:
        tick = event["tick"]
        assert tick >= last_tick
        last_tick = tick
        kind = event["kind"]
        if trial.fault_tick is not None and tick >= trial.fault_tick and not faults:
            assert kind == "fault", "scheduled fault must precede same-boundary execution"
        if kind == "fault":
            assert tick == trial.fault_tick and faults == 0
            faults += 1
            assert event["before"] == sorted(state)
            disabled.update(trial.disabled)
            assert event["disabled"] == sorted(disabled)
            expected = [active[r] for r in sorted(disabled) if r in active]
            assert event["cancelled"] == expected
            for robot in disabled:
                active.pop(robot, None)
            state -= frozenset(f"P(available{r})" for r in disabled)
            assert event["after"] == sorted(state)
            comm += len(expected) * int(sharing)
        elif kind == "start":
            flight = event["flight"]
            action = models[flight["name"]]
            assert event["state"] == sorted(state)
            assert flight["id"] == next_id
            next_id += 1
            assert flight["robot"] == action.robot and action.robot not in disabled
            assert action.robot not in active and action.pre <= state
            assert flight["start"] == tick
            assert flight["due"] == tick + trial.durations[action.name]
            assert not any(conflicts(action, models[f["name"]]) for f in active.values())
            assert event["predicted"] == sorted(prediction(state, active, models) if sharing else state)
            assert not any(f["due"] <= tick for f in active.values()), "finishes must precede starts"
            if report["method"].startswith("fd"):
                evidence = generations[flight["generation"]]["evidence"]
                index = flight["token"][0]
                if report["method"] == REBINDING_METHOD:
                    assert flight["generation"] == 0
                    assert type(index) is int and 0 <= index < len(evidence["plan"])
                    assert flight["name"] == flight["token"][1]
                    assert flight["name"] in evidence["candidates"][index]
                else:
                    assert evidence["plan"][index] == flight["name"] == flight["token"][1]
                assert all((flight["generation"], p) in completed_occurrences
                           for p in evidence["predecessors"][index])
                assert (flight["generation"], index) not in completed_occurrences
                assert not any(f["generation"] == flight["generation"] and f["token"][0] == index
                               for f in active.values())
            active[action.robot] = flight
            comm += int(sharing)
        elif kind == "finish":
            flight = event["flight"]
            action = models[flight["name"]]
            assert active[action.robot] == flight and tick == flight["due"]
            assert action.robot not in disabled and action.pre <= state
            assert event["before"] == sorted(state)
            state = action.apply(state)
            assert event["after"] == sorted(state)
            del active[action.robot]
            if report["method"].startswith("fd"):
                key = (flight["generation"], flight["token"][0])
                assert key not in completed_occurrences
                completed_occurrences.add(key)
            comm += int(sharing)
        elif kind == "cancel_on_goal":
            assert trial.case.goal <= state
            flight = event["flight"]
            assert active.pop(flight["robot"]) == flight
            comm += int(sharing)
        elif kind == "selection":
            assert event["active"] == sorted(f["id"] for f in active.values())
        elif kind == "replan":
            assert not active and event["state"] == sorted(state)
        else:
            raise AssertionError("unknown event")
    assert sorted(state) == report["final_state"]
    assert report["success"] == (trial.case.goal <= state)
    assert report["fault_exposed"] == bool(faults)
    assert report["communication"] == comm
    assert report["replans"] == sum(e["kind"] == "replan" for e in report["events"])
    assert report["replans"] <= report["budgets"]["max_replans"]
    assert report["stopped_tick"] <= report["budgets"]["horizon"]
    assert report["active"] == list(active.values())
    assert all(f["due"] > report["stopped_tick"] for f in active.values())
    metrics = report["metrics"]
    assert metrics["started"] == sum(e["kind"] == "start" for e in report["events"])
    assert metrics["completed"] == sum(e["kind"] == "finish" for e in report["events"])
    assert metrics["cancelled"] == (sum(len(e["cancelled"]) for e in report["events"] if e["kind"] == "fault") +
                                    sum(e["kind"] == "cancel_on_goal" for e in report["events"]))
    assert metrics["started"] == metrics["completed"] + metrics["cancelled"] + len(active)
    assert metrics["logical_makespan"] == report["finish_tick"]
    assert metrics["planning_seconds"] == sum(c["planning_seconds"] for c in report["costs"])
    assert metrics["construction_seconds"] == sum(c["construction_seconds"] for c in report["costs"])
    assert abs(metrics["charged_compute_seconds"] - sum(metrics[k] for k in
               ("planning_seconds", "construction_seconds", "execution_seconds"))) < 1e-8
    finishes = [e["tick"] for e in report["events"] if e["kind"] == "finish" and faults and e["tick"] >= trial.fault_tick]
    assert report["first_post_fault_finish"] == (finishes[0] if finishes else None)
    if report["success"]:
        assert not active and report["terminal"] == "goal"
        assert report["finish_tick"] == max(0, last_tick)
    else:
        assert report["finish_tick"] is None
    if report["terminal"] == "horizon_unknown":
        assert report["stopped_tick"] == report["budgets"]["horizon"]
    from examples.tro_baseline_pilot.mechanism_audit import remaining_plan
    oracle_models = {a.name: dict(robot=a.robot, pre=list(a.pre), add=list(a.add),
                                delete=list(a.delete)) for a in trial.case.actions}
    fault_oracle = None
    for event in report["events"]:
        if event["kind"] == "fault":
            try:
                path = remaining_plan(oracle_models, set(event["after"]), set(trial.case.goal), disabled)
                fault_oracle = dict(status="solvable" if path is not None else "unreachable", witness=path)
            except RuntimeError:
                fault_oracle = dict(status="oracle_budget_unknown", witness=None)
    return dict(verified=True, fault_oracle=fault_oracle)
