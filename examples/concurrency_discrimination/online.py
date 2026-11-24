"""Local monitoring plus fresh MRBTP replanning, without a reachability oracle."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from time import perf_counter

from .bt import GeneratedPolicy
from .coordination import choose_local
from .model import Case, State, batch_successor
from .validation import replay


def run_monitor_replan(case: Case, priority: tuple[int, ...], *,
                       structure_sharing: bool = False, max_rounds: int = 100,
                       max_replans: int = 2, start: State | None = None) -> dict:
    if max_rounds < 0 or max_replans < 0:
        raise ValueError("execution budgets must be nonnegative")
    if sorted(priority) != list(range(case.robots)):
        raise ValueError("priority must be a permutation of robot IDs")
    initial = case.start if start is None else start
    state = initial
    trace, planning, policies = [], [], []
    seen: set[tuple[State, str, str]] = set()
    terminal = "budget_unknown"
    replans = 0
    epoch = 0
    mode = "read_write"
    started = perf_counter()

    def plan(reason: str) -> GeneratedPolicy:
        policy = GeneratedPolicy(case, structure_sharing=structure_sharing,
                                 planning_start=state)
        policies.append(policy)
        planning.append(dict(tick=len(trace), epoch=epoch, reason=reason,
                             state=sorted(state), mode=mode,
                             tree_sha256=hashlib.sha256("\n".join(policy.trees).encode()).hexdigest(),
                             trees=policy.trees, seconds=policy.planning_seconds,
                             expanded=policy.expanded))
        return policy

    policy = plan("initial")
    while True:
        if case.goal <= state:
            terminal = "goal"
            break
        if len(trace) >= max_rounds:
            break
        fingerprint = planning[-1]["tree_sha256"]
        configuration = (state, fingerprint, mode)
        batch, reasons = choose_local(policy, state, mode, priority)
        reason = None
        successor = state
        if configuration in seen:
            reason = "repeated_local_configuration"
        elif not batch:
            reason = "no_enabled_selection"
        else:
            try:
                successor = batch_successor(state, batch)
                if successor == state:
                    reason = "no_state_progress"
            except ValueError:
                reason = "invalid_local_batch"
        if reason is not None:
            if replans >= max_replans:
                terminal = "replan_budget_unknown"
                break
            replans += 1
            epoch += 1
            mode = "same_action"
            old = fingerprint
            policy = plan(reason)
            recovery, _ = choose_local(policy, state, mode, priority)
            if not recovery:
                terminal = "blocked_after_replan"
                break
            if planning[-1]["tree_sha256"] == old and configuration in seen and mode == configuration[2]:
                terminal = "blocked_after_replan"
                break
            continue
        seen.add(configuration)
        tick = len(trace)
        trace.append(dict(
            tick=tick, state=sorted(state), selected=[asdict(s) for s in policy.select(state)],
            policy_epoch=epoch, local_method=mode, intention_queue=[], running_before=[],
            batch=[a.name for a in batch],
            started=[dict(action=a.name, robot=a.robot, progress=0) for a in batch],
            committed=[dict(action=a.name, robot=a.robot, progress=1) for a in batch],
            finish_tick=tick + 1, running_after=[], next_state=sorted(successor), decisions=reasons,
        ))
        state = successor
    return dict(
        method="monitor_replan", priority=priority, start=sorted(initial),
        status=terminal, final_state=sorted(state), rounds=len(trace),
        actions=sum(len(e["batch"]) for e in trace),
        peak_batch=max((len(e["batch"]) for e in trace), default=0),
        cycle=None, trace=trace, planning_events=planning, replans=replans,
        settings=dict(initial_rule="read_write", recovery_rule="same_action",
                      max_rounds=max_rounds, max_replans=max_replans,
                      structure_sharing=structure_sharing, oracle_queries=0,
                      planning_budget_seconds_per_call=10.0),
        costs=dict(planning_seconds=sum(p.planning_seconds for p in policies),
                   expanded=sum(p.expanded for p in policies),
                   fresh_tree_ticks=sum(p.ticks for p in policies),
                   cached_states=sum(len(p.cache) for p in policies),
                   selection_query_seconds=sum(p.query_seconds for p in policies),
                   online_seconds=perf_counter() - started),
    )


def replay_online(case: Case, result: dict) -> None:
    replay(case, result)
    plans = result["planning_events"]
    if len(plans) != result["replans"] + 1 or not plans:
        raise AssertionError("missing replan event")
    boundaries = [result["start"]] + [e["next_state"] for e in result["trace"]]
    current = -1
    policies = {}
    for index, event in enumerate(plans):
        if event["epoch"] != index or not 0 <= event["tick"] < len(boundaries):
            raise AssertionError("invalid replan epoch/time")
        if event["tick"] < current or event["state"] != boundaries[event["tick"]]:
            raise AssertionError("replan must use the actual boundary state")
        if event["reason"] not in {"initial", "repeated_local_configuration", "no_enabled_selection",
                                   "no_state_progress", "invalid_local_batch"}:
            raise AssertionError("unknown monitor reason")
        if event["mode"] != ("read_write" if index == 0 else "same_action"):
            raise AssertionError("incorrect recovery mode")
        policy = GeneratedPolicy(case, planning_start=frozenset(event["state"]),
                                 structure_sharing=result["settings"]["structure_sharing"])
        fingerprint = hashlib.sha256("\n".join(policy.trees).encode()).hexdigest()
        if fingerprint != event["tree_sha256"] or list(policy.trees) != list(event["trees"]):
            raise AssertionError("recorded replan does not match fresh MRBTP")
        policies[index] = policy
        current = event["tick"]
    for event in result["trace"]:
        epoch = max(p["epoch"] for p in plans if p["tick"] <= event["tick"])
        if event["policy_epoch"] != epoch:
            raise AssertionError("incorrect active policy epoch")
        policy = policies[epoch]
        state = frozenset(event["state"])
        expected = [asdict(s) for s in policy.select(state)]
        if json.dumps(expected, sort_keys=True) != json.dumps(event["selected"], sort_keys=True):
            raise AssertionError("forged BT selection")
        mode = "read_write" if epoch == 0 else "same_action"
        batch, _ = choose_local(policy, state, mode, tuple(result["priority"]))
        if event["batch"] != [a.name for a in batch] or event["local_method"] != mode:
            raise AssertionError("forged local batch")
    rebuilt = run_monitor_replan(
        case, tuple(result["priority"]), start=frozenset(result["start"]),
        structure_sharing=result["settings"]["structure_sharing"],
        max_rounds=result["settings"]["max_rounds"], max_replans=result["settings"]["max_replans"],
    )

    def deterministic_fields(record):
        keys = ("method", "priority", "start", "status", "final_state", "rounds", "actions",
                "peak_batch", "cycle", "replans", "settings")
        fields = {key: record[key] for key in keys}
        fields["trace"] = [{key: value for key, value in event.items()
                            if not key.startswith("posthoc_")} for event in record["trace"]]
        fields["planning_events"] = [{key: value for key, value in event.items()
                                     if key != "seconds"} for event in record["planning_events"]]
        return json.dumps(fields, sort_keys=True)

    if deterministic_fields(result) != deterministic_fields(rebuilt):
        raise AssertionError("monitor trigger, budget or terminal control flow does not reproduce")
