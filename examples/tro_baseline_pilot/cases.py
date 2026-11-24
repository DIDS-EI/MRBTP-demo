"""Small controlled fixtures; all action semantics shared by every method."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from examples.concurrency_discrimination.model import Action, Case, State, action, facts


@dataclass(frozen=True)
class Disturbance:
    tick: int
    add: State = frozenset()
    delete: State = frozenset()


@dataclass(frozen=True)
class Episode:
    case: Case
    family: str
    disturbance: Disturbance | None = None


def available(robot: int) -> State:
    return facts(f"available{robot}")


def act(robot: int, label: str, pre: State, add: State, delete: State = frozenset()) -> Action:
    return action(robot, label, pre | available(robot), add, delete)


def build(family: str, robots: int) -> Episode:
    initial = facts("seed").union(*(available(i) for i in range(robots)))
    actions = [act(0, "Setup", facts("seed"), facts("ready", "free"), facts("seed"))]
    witness = [actions[0].name]
    if family == "independent":
        for i in range(robots):
            actions.append(act(i, f"Do{i}", facts("ready"), facts(f"done{i}")))
            witness.append(actions[-1].name)
        goal = facts(*(f"done{i}" for i in range(robots)))
    elif family == "cross_support":
        for i in range(robots):
            if i % 2 == 0:
                actions.append(act(i, "Open", facts("ready"), facts("open")))
            else:
                actions.append(act(i, "Deliver", facts("ready", "open"), facts("goal")))
        witness += [actions[1].name, actions[2].name]
        goal = facts("goal")
    elif family == "resource":
        for i in range(robots):
            actions.append(act(i, "Acquire", facts("ready", "free"), facts(f"held{i}"), facts("free")))
            actions.append(act(i, "Finish", facts(f"held{i}"), facts(f"done{i}", "free"), facts(f"held{i}")))
            witness += [actions[-2].name, actions[-1].name]
        goal = facts("free", *(f"done{i}" for i in range(robots)))
    elif family == "takeover":
        actions += [act(0, "Provide", facts("ready"), facts("provided")),
                    act(1, "Consume", facts("provided"), facts("goal")),
                    act(2, "Provide", facts("ready"), facts("provided"))]
        witness += [actions[1].name, actions[2].name]
        goal = facts("goal")
    else:
        raise ValueError(family)
    case = Case(f"{family}_{robots}", tuple(actions), initial, goal, tuple(witness),
                facts("ready", "free").union(*(available(i) for i in range(robots))),
                "TRO baseline pilot, explicit symbolic model; not original paper benchmark")
    disturbance = Disturbance(1, delete=available(0)) if family == "takeover" else None
    return Episode(case, family, disturbance)


def episodes() -> tuple[Episode, ...]:
    return tuple(build(family, n) for family in ("independent", "cross_support", "resource")
                 for n in (2, 4)) + (build("takeover", 3),)


def witness_from(case: Case, state: State, limit: int = 10000) -> tuple[str, ...] | None:
    seen = {state}
    queue = deque([(state, ())])
    while queue:
        current, plan = queue.popleft()
        if case.goal <= current:
            return plan
        for a in case.actions:
            if a.pre <= current:
                nxt = a.apply(current)
                if nxt not in seen:
                    if len(seen) >= limit:
                        raise RuntimeError("BFS oracle budget exhausted; unknown")
                    seen.add(nxt)
                    queue.append((nxt, plan + (a.name,)))
    return None
