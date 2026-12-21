"""Finite STRIPS fixtures reconstructed from the supplied concurrency figures."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations

State = frozenset[str]


@dataclass(frozen=True)
class Action:
    name: str
    robot: int
    pre: State
    add: State
    delete: State

    def apply(self, state: State) -> State:
        if not self.pre <= state:
            raise ValueError(f"unmet preconditions: {self.name}")
        return (state - self.delete) | self.add


@dataclass(frozen=True)
class Case:
    name: str
    actions: tuple[Action, ...]
    start: State
    goal: State
    witness: tuple[str, ...]
    focus: State
    source: str
    team_size: int | None = None

    def __post_init__(self) -> None:
        if len({a.name for a in self.actions}) != len(self.actions):
            raise ValueError("duplicate action names")
        for action in self.actions:
            if action.add & action.delete or action.robot < 0:
                raise ValueError("invalid action")
        if self.team_size is None:
            if sorted({a.robot for a in self.actions}) != list(range(self.robots)):
                raise ValueError("noncontiguous robot IDs")
        elif self.team_size < 1 or any(a.robot >= self.team_size for a in self.actions):
            raise ValueError("action robot outside declared team")
        state = self.start
        lookup = {a.name: a for a in self.actions}
        for name in self.witness:
            state = lookup[name].apply(state)
        if not self.goal <= state:
            raise ValueError("witness does not reach goal")

    @property
    def robots(self) -> int:
        return self.team_size if self.team_size is not None else max(a.robot for a in self.actions) + 1


def facts(*labels: str) -> State:
    return frozenset(f"P({label})" for label in labels)


def action(robot: int, label: str, pre: State, add: State,
           delete: State = frozenset()) -> Action:
    return Action(f"Step(r{robot},{label})", robot, pre, add, delete)


def conflict_case(kind: str) -> Case:
    left = facts("C") if kind in {"subset", "overlap"} else frozenset()
    right = facts("D") if kind == "overlap" else frozenset()
    initial = facts("A2", "B2") | left | right
    actions = (
        action(0, "FinishA", facts("A1", "B2"), facts("G")),
        action(0, "ChangeA", facts("A2") | left, facts("A1"), facts("A2")),
        action(0, "Setup", facts("S"), initial, facts("S")),
        action(1, "FinishB", facts("A2", "B1"), facts("G")),
        action(1, "ChangeB", facts("B2") | right, facts("B1"), facts("B2")),
    )
    return Case(kind, actions, facts("S"), facts("G"),
                tuple(actions[i].name for i in (2, 1, 0)), initial,
                f"figure 4.{ {'equal': 3, 'subset': 4, 'overlap': 5}[kind] } symbolic reconstruction")


def independent_case() -> Case:
    actions = (
        action(0, "Finish", facts("A", "B"), facts("G")),
        action(0, "MakeA", facts("C"), facts("A")),
        action(0, "Setup", facts("S"), facts("C"), facts("S")),
        action(1, "MakeB", facts("C"), facts("B")),
    )
    return Case("independent", actions, facts("S"), facts("G"),
                tuple(actions[i].name for i in (2, 1, 3, 0)), facts("C"),
                "figure 4.6 positive control; exact action tables were not supplied")


def occurrence_case() -> Case:
    actions = (
        action(0, "Finish", facts("A1", "B1"), facts("G")),
        action(0, "ChangeA", facts("A2"), facts("A1"), facts("A2")),
        action(0, "Setup", facts("S"), facts("A2", "B2"), facts("S")),
        action(1, "ChangeB", facts("B2"), facts("B1"), facts("B2")),
    )
    return Case("occurrence_switch", actions, facts("S"), facts("G"),
                tuple(actions[i].name for i in (2, 1, 3, 0)), facts("A2", "B2"),
                "figure 4.7 symbolic reconstruction; node identity vs grounded action identity")


def all_cases() -> tuple[Case, ...]:
    return tuple(conflict_case(k) for k in ("equal", "subset", "overlap")) + (
        independent_case(), occurrence_case(),
    )


def minimal_domain_cases() -> tuple[Case, ...]:
    off = frozenset({"IsSwitchedOff(microwave)"})
    closed = frozenset({"IsClose(cabinet)"})
    opened = frozenset({"IsOpen(cabinet)"})
    intact = frozenset({"IsIntact(microwave)"})
    raw = frozenset({"Available(bread)"})
    sliced = frozenset({"IsSliced(bread)"})
    compatible = frozenset({"Compatible(bread,toaster)"})
    meal = frozenset({"Prepared(meal)"})
    setup = facts("Setup")
    focus = closed | raw | off | intact | compatible
    actions = (
        action(0, "ServeOpenRaw", opened | raw | off | intact, meal),
        action(0, "OpenCabinet", closed | off, opened, closed),
        action(0, "Setup", setup, focus, setup),
        action(1, "ServeOpenRaw", opened | raw | off | intact, meal),
        action(1, "ToastClosed", closed | sliced | compatible, meal),
        action(1, "SliceBread", raw, sliced, raw),
        action(1, "ToastOpen", opened | sliced | compatible, meal),
    )
    prohibition = Case("prohibition_compatibility", actions, setup, meal,
                       tuple(actions[i].name for i in (2, 1, 0)), focus,
                       "new discrete fixture: opening requires explicit off; toast requires sliced compatible bread")

    knob_off = frozenset({"KnobOff(knob)"})
    knob_on = frozenset({"KnobOn(knob)"})
    burner_off = frozenset({"BurnerOff(burner)"})
    burner_on = frozenset({"BurnerOn(burner)"})
    supplies = frozenset({"Available(coffee)"})
    cup = frozenset({"Filled(mug)"})
    drink = frozenset({"Served(drink)"})
    focus = knob_off | burner_off | supplies
    actions = (
        action(0, "ServeHot", burner_on | supplies, drink),
        action(0, "TurnKnob", knob_off | burner_off, knob_on | burner_on,
               knob_off | burner_off),
        action(0, "Setup", setup, focus, setup),
        action(1, "ServeHot", burner_on | supplies, drink),
        action(1, "ServeCold", burner_off | cup, drink),
        action(1, "FillMug", supplies, cup, supplies),
        action(1, "ServeFilledHot", burner_on | cup, drink),
    )
    coupled = Case("coupled_effects", actions, setup, drink,
                   tuple(actions[i].name for i in (2, 1, 0)), focus,
                   "new discrete fixture: one knob action updates two objects; different serving branches")

    left = frozenset({"Available(flour)"})
    right = frozenset({"Available(yeast)"})
    dough = frozenset({"Prepared(dough)"})
    starter = frozenset({"Prepared(starter)"})
    bread = frozenset({"Baked(bread)"})
    focus = left | right
    actions = (
        action(0, "BakeDough", dough | right, bread),
        action(0, "MixFlour", left, dough, left),
        action(0, "Setup", setup, focus, setup),
        action(1, "BakeDough", dough | right, bread),
        action(1, "BakeStarter", left | starter, bread),
        action(1, "ActivateYeast", right, starter, right),
    )
    consumption = Case("irreversible_consumption", actions, setup, bread,
                       tuple(actions[i].name for i in (2, 1, 0)), focus,
                       "new discrete fixture: consuming both ingredients destroys both recipes; no recovery action")
    return prohibition, coupled, consumption


def batch_successor(state: State, batch: tuple[Action, ...]) -> State:
    if not batch or len({a.robot for a in batch}) != len(batch):
        raise ValueError("empty batch or repeated robot")
    if any(not a.pre <= state for a in batch):
        raise ValueError("batch requires real initial preconditions")
    adds = frozenset().union(*(a.add for a in batch))
    deletes = frozenset().union(*(a.delete for a in batch))
    if adds & deletes:
        raise ValueError("incompatible concurrent writes")
    return (state - deletes) | adds


def order_safe(state: State, batch: tuple[Action, ...]) -> bool:
    try:
        expected = batch_successor(state, batch)
        for order in permutations(batch):
            current = state
            for act in order:
                current = act.apply(current)
            if current != expected:
                return False
        return True
    except ValueError:
        return False
