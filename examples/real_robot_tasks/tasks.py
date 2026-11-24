"""STRIPS models of the real-robot tasks T1-T3 (AgileX LIMO Pro + arm).

Each STRIPS action corresponds to one ROS skill (navigation goal, grasp,
place, inspection) or to a short skill sequence (move a part from its bin to
the table). Durations are estimates in seconds for drawing random runs.

T1  cross-tree delivery: r0 works in zone 1, r1 in zone 2, both reach the
    transfer table T. Objects o1, o2 start on shelf S1 (zone 1) and must end
    in the goal area G2 (zone 2), so every delivery needs a hand-over.
T2  takeover: T1 plus r2, which works in zone 1 and at T; r0 is stopped at
    some step and the others continue with their planned BTs.
T3  protected concurrency (Example 1): parts A and B are in their bins
    (A2, B2) or on a single inspection table (A1, B1). Inspecting a part adds
    G and needs the other part in its bin; parts are never returned.
"""
from __future__ import annotations

from examples.concurrency_discrimination.model import Action, Case, State

F = frozenset


def act(name: str, robot: int, pre, add, delete=()) -> Action:
    return Action(name, robot, F(pre), F(add), F(delete))


def _nav(r: int, a: str, b: str) -> Action:
    return act(f"Step(Nav,r{r},{a},{b})", r, [f"At(r{r},{a})"], [f"At(r{r},{b})"], [f"At(r{r},{a})"])


def _pick(r: int, o: str, l: str) -> Action:
    return act(f"Step(Pick,r{r},{o},{l})", r, [f"At(r{r},{l})", f"Free(r{r})", f"On({o},{l})"],
               [f"Holding(r{r},{o})"], [f"Free(r{r})", f"On({o},{l})"])


def _place(r: int, o: str, l: str) -> Action:
    return act(f"Step(Place,r{r},{o},{l})", r, [f"At(r{r},{l})", f"Holding(r{r},{o})"],
               [f"On({o},{l})", f"Free(r{r})"], [f"Holding(r{r},{o})"])


def _zone_robot(r: int, zone: tuple[str, str], objects: tuple[str, ...]) -> list[Action]:
    here, there = zone
    out = [_nav(r, here, there), _nav(r, there, here)]
    for o in objects:
        for l in zone:
            out += [_pick(r, o, l), _place(r, o, l)]
    return out


def _delivery(objects: tuple[str, ...], generalist: bool) -> tuple[list[Action], State, State]:
    actions = _zone_robot(0, ("S1", "T"), objects) + _zone_robot(1, ("G2", "T"), objects)
    start = {"At(r0,S1)", "At(r1,G2)", "Free(r0)", "Free(r1)"} | {f"On({o},S1)" for o in objects}
    if generalist:
        actions += _zone_robot(2, ("S1", "T"), objects)
        start |= {"At(r2,T)", "Free(r2)"}
    goal = F(f"On({o},G2)" for o in objects)
    return actions, F(start), goal


def _witness(objects: tuple[str, ...]) -> tuple[str, ...]:
    out: list[str] = []
    for o in objects:
        out += [f"Step(Pick,r0,{o},S1)", "Step(Nav,r0,S1,T)", f"Step(Place,r0,{o},T)",
                "Step(Nav,r0,T,S1)", "Step(Nav,r1,G2,T)", f"Step(Pick,r1,{o},T)",
                "Step(Nav,r1,T,G2)", f"Step(Place,r1,{o},G2)"]
    return tuple(out)


def t1(objects: tuple[str, ...] = ("o1", "o2")) -> Case:
    actions, start, goal = _delivery(objects, generalist=False)
    return Case("T1", tuple(actions), start, goal, _witness(objects), start, "real T1")


def t2(objects: tuple[str, ...] = ("o1", "o2")) -> Case:
    actions, start, goal = _delivery(objects, generalist=True)
    return Case("T2", tuple(actions), start, goal, _witness(objects), start, "real T2")


def t3(kind: str = "equal") -> Case:
    left = ["Ready(fixtureA)"] if kind in {"subset", "overlap"} else []
    right = ["Ready(fixtureB)"] if kind == "overlap" else []
    parts = ["InBin(A)", "InBin(B)"] + left + right
    actions = (
        act("Step(Inspect,r0,A)", 0, ["OnTable(A)", "InBin(B)"], ["Done(inspection)"]),
        act("Step(MoveToTable,r0,A)", 0, ["InBin(A)"] + left, ["OnTable(A)"], ["InBin(A)"]),
        act("Step(OpenDrawer,r0)", 0, ["Closed(drawer)"], parts, ["Closed(drawer)"]),
        act("Step(Inspect,r1,B)", 1, ["InBin(A)", "OnTable(B)"], ["Done(inspection)"]),
        act("Step(MoveToTable,r1,B)", 1, ["InBin(B)"] + right, ["OnTable(B)"], ["InBin(B)"]),
    )
    return Case(f"T3-{kind}", actions, F({"Closed(drawer)"}), F({"Done(inspection)"}),
                ("Step(OpenDrawer,r0)", "Step(MoveToTable,r0,A)", "Step(Inspect,r0,A)"), F(parts), "real T3")


DURATION_RANGE = {"Nav": (15, 30), "Pick": (20, 30), "Place": (15, 20),
                  "MoveToTable": (40, 60), "Inspect": (10, 15), "OpenDrawer": (10, 15)}


def draw_durations(case: Case, rng) -> dict[str, int]:
    return {a.name: rng.randint(*DURATION_RANGE[a.name[5:].split(",")[0].rstrip(")")]) for a in case.actions}
