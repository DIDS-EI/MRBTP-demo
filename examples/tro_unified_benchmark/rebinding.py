"""Executor rebinding without adding alternative task continuations."""
from __future__ import annotations

from collections import defaultdict
import re
from typing import Any

from examples.concurrency_discrimination.model import Action, Case, State
from examples.tro_baseline_pilot.external import validate_plan

METHOD = "fd_rebinding_dag"


def normalized(action: Action) -> tuple[State, State, State]:
    def convert(facts: State) -> State:
        result = set()
        for fact in facts:
            if fact == f"P(available{action.robot})":
                result.add("@executor_available")
                continue
            match = re.fullmatch(r"P\(spent_(\d+)_(\d+)_(\d+)\)", fact)
            if match and int(match[3]) == action.robot:
                result.add(f"@spent_{match[1]}_{match[2]}")
            else:
                result.add(fact)
        return frozenset(result)

    return convert(action.pre), convert(action.add), convert(action.delete)


def dependencies(case: Case, state: State, plan: tuple[str, ...]) -> tuple[frozenset[int], ...]:
    models = {a.name: a for a in case.actions}
    signatures = [normalized(models[name]) for name in plan]
    origins: dict[str, int | None] = {}
    for fact in state:
        if re.fullmatch(r"P\(available\d+\)", fact):
            origins["@executor_available"] = None
        else:
            match = re.fullmatch(r"P\(spent_(\d+)_(\d+)_(\d+)\)", fact)
            origins[f"@spent_{match[1]}_{match[2]}" if match else fact] = None
    edges = []
    for index, (pre, add, delete) in enumerate(signatures):
        previous = {j for j, (p, a, d) in enumerate(signatures[:index])
                    if d & (pre | add) or delete & (p | a)}
        for fact in pre:
            if fact not in origins:
                raise ValueError("normalized plan has an unsupported precondition")
            if origins[fact] is not None:
                previous.add(origins[fact])
        edges.append(frozenset(previous))
        for fact in delete:
            origins.pop(fact, None)
        for fact in add:
            origins[fact] = index
    return tuple(edges)


class RebindingController:
    def __init__(self, case: Case, state: State, plan: tuple[str, ...]):
        validate_plan(case, state, plan)
        self.models = {a.name: a for a in case.actions}
        self.plan = plan
        groups: dict[Any, list[str]] = defaultdict(list)
        for action in case.actions:
            if "@executor_available" in normalized(action)[1] | normalized(action)[2]:
                raise ValueError("executor availability must not be an action effect")
            groups[normalized(action)].append(action.name)
        self.candidates = tuple(tuple(sorted(groups[normalized(self.models[name])],
                                            key=lambda n: (self.models[n].robot, n)))
                                for name in plan)
        self.predecessors = dependencies(case, state, plan)
        self.done: set[int] = set()
        self.pending: dict[int, str] = {}
        self.robot_steps = {r: [(i, name) for i, names in enumerate(self.candidates)
                               for name in names if self.models[name].robot == r]
                            for r in range(case.robots)}

    def propose(self, robot: int, real: State, predicted: State) -> tuple[int, str] | None:
        return next(((i, name) for i, name in self.robot_steps[robot]
                     if i not in self.done and i not in self.pending
                     and self.predecessors[i] <= self.done and self.models[name].pre <= real), None)

    def admit(self, token: Any) -> None:
        index, name = token
        if type(index) is not int or not 0 <= index < len(self.plan):
            raise AssertionError("invalid occurrence index")
        if index in self.done or index in self.pending or name not in self.candidates[index]:
            raise AssertionError("occurrence cannot be admitted twice")
        self.pending[index] = name

    def cancel(self, token: Any) -> None:
        index, name = token
        if self.pending.pop(index) != name:
            raise AssertionError("cancelled binding differs from admitted binding")

    def commit(self, token: Any) -> None:
        index, name = token
        if index in self.done or self.pending.pop(index) != name:
            raise AssertionError("committed binding differs from admitted binding")
        self.done.add(index)

    def evidence(self) -> dict[str, Any]:
        return dict(plan=self.plan, candidates=self.candidates,
                    predecessors=[sorted(p) for p in self.predecessors],
                    normalization="exact pre/add/delete modulo own availability and declared spent-chain-stage-owner facts",
                    ordering="causal and threat DAG; earliest real-ready occurrence; reservation at admission",
                    binding="concrete Step and Release guards retain spent owner; cancellation releases only occurrence reservation",
                    node_count=len(self.plan),
                    candidate_count=sum(map(len, self.candidates)),
                    edge_count=sum(map(len, self.predecessors)))


def verify_evidence(case: Case, state: State, evidence: dict[str, Any]) -> None:
    plan = tuple(evidence["plan"])
    validate_plan(case, state, plan)
    models = {a.name: a for a in case.actions}
    expected = [sorted((a.name for a in case.actions if normalized(a) == normalized(models[name])),
                       key=lambda n: (models[n].robot, n)) for name in plan]
    if [list(names) for names in evidence["candidates"]] != expected:
        raise AssertionError("candidate set does not match full normalized action semantics")
    if evidence["predecessors"] != [sorted(p) for p in dependencies(case, state, plan)]:
        raise AssertionError("candidate DAG dependencies differ from the initial plan")
    if evidence["node_count"] != len(plan) or evidence["candidate_count"] != sum(map(len, expected)):
        raise AssertionError("invalid candidate artifact counts")
