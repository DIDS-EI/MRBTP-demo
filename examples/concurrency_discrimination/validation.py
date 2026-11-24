"""Replay batch events without using the coordinator's transition function."""
from __future__ import annotations

from .model import Case


def replay(case: Case, result: dict) -> None:
    state = frozenset(result["start"])
    models = {a.name: a for a in case.actions}
    boundaries = [state]
    for tick, event in enumerate(result["trace"]):
        if event["tick"] != tick or event["finish_tick"] != tick + 1:
            raise AssertionError("invalid event time")
        if frozenset(event["state"]) != state:
            raise AssertionError("state discontinuity")
        names = event["batch"]
        acts = [models[n] for n in names]
        if len(set(names)) != len(names) or len({a.robot for a in acts}) != len(acts):
            raise AssertionError("duplicate execution or robot")
        selected = {s["robot"]: s["action"] for s in event["selected"]}
        adds, deletes = set(), set()
        for act in acts:
            if selected.get(act.robot) != act.name or not act.pre <= state:
                raise AssertionError("not the chosen enabled action")
            adds.update(act.add)
            deletes.update(act.delete)
        if adds & deletes:
            raise AssertionError("write conflict")
        for phase, progress in (("started", 0), ("committed", 1)):
            expected = [dict(action=a.name, robot=a.robot, progress=progress) for a in acts]
            if event[phase] != expected:
                raise AssertionError("missing or repeated start/commit")
        state = frozenset((state - deletes) | adds)
        if state != frozenset(event["next_state"]):
            raise AssertionError("incorrect effects")
        if event["running_before"] or event["running_after"] or event["intention_queue"]:
            raise AssertionError("nonempty boundary execution context")
        if result["method"] == "rank_shield":
            before, after = event["rank_before"], event["rank_after"]
            if before is None or after is None or not after < before:
                raise AssertionError("rank does not strictly decrease")
        boundaries.append(state)
    if state != frozenset(result["final_state"]) or result["rounds"] != len(result["trace"]):
        raise AssertionError("invalid terminal summary")
    if result["actions"] != sum(len(e["batch"]) for e in result["trace"]):
        raise AssertionError("incorrect action count")
    if (case.goal <= state) != (result["status"] == "goal"):
        raise AssertionError("false success or missed goal")
    if result["status"] == "repeated_configuration":
        cycle = result["cycle"]
        first, repeated = cycle["first"], cycle["repeated"]
        if not 0 <= first < repeated == len(result["trace"]):
            raise AssertionError("bad cycle interval")
        if cycle["period"] != repeated - first or boundaries[first] != boundaries[repeated]:
            raise AssertionError("no repeated boundary configuration")
        if frozenset(cycle["state"]) != state or cycle["running"] or cycle["intention_queue"]:
            raise AssertionError("bad cycle context")


def replay_reference(case: Case, result: dict, *, structure_sharing: bool = False,
                     max_states: int = 4096) -> None:
    from dataclasses import asdict
    import json

    from .bt import GeneratedPolicy
    from .coordination import Reference

    replay(case, result)
    ref = Reference(GeneratedPolicy(case, structure_sharing=structure_sharing),
                    max_states=max_states, priority=tuple(result["priority"]))
    for event in result["trace"]:
        state = frozenset(event["state"])
        successor = frozenset(event["next_state"])
        if event["rank_before"] != ref.ranks.get(state) or event["rank_after"] != ref.ranks.get(successor):
            raise AssertionError("rank does not belong to the recorded priority certificate")
        selected = [asdict(s) for s in ref.policy.select(state)]
        if json.dumps(selected, sort_keys=True) != json.dumps(event["selected"], sort_keys=True):
            raise AssertionError("forged reference BT selection")
        batch, _ = ref.choose(state, result["method"])
        if event["batch"] != [a.name for a in batch]:
            raise AssertionError("batch does not match the recorded rule/priority")
    rebuilt = ref.run(result["method"], frozenset(result["start"]), result["max_rounds"])
    if json.dumps(rebuilt, sort_keys=True) != json.dumps(result, sort_keys=True):
        raise AssertionError("reference controller trace or terminal state does not reproduce")
