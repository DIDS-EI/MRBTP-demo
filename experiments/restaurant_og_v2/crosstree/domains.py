"""Pure STRIPS action models for the physical tasks (no completion milestones).

planning/mrbtp.py adds a ``Completed(...)`` literal to every action and puts it
in the preconditions of later actions; that hard-codes the execution order and
would make every scheduler look the same. Here each action carries only the
physical literals that observe() can measure, so ordering comes from the
planner's regression and the scheduler, as in the paper's model.
"""
from __future__ import annotations

from examples.concurrency_discrimination.model import Action, Case


def _phys(robot, typ, **kw):
    a = dict(robot=robot, type=typ, resources=(), **kw)
    args = [robot] + [str(kw[k]) for k in ("object", "src", "dst", "dock", "target") if k in kw]
    a["name"] = typ + "(" + ",".join(args) + ")"
    return a


def fetch_go2(task):
    """og_fetch_go2: fetch0 loads the parcel on the Go2 tray, Go2 walks, fetch1 unloads."""
    c = task["carrier"]
    pick, deliv, empty, on = f"Docked({c},pickup)", f"Docked({c},delivery)", f"TrayEmpty({c})", f"On(parcel,{c})"
    rows = []

    def add(phys, pre, add_, delete=()):
        rows.append((phys, frozenset(pre), frozenset(set(add_) - set(pre)), frozenset(delete)))

    for f, dock in (("fetch0", "load_bay"), ("fetch1", "unload_bay")):
        add(_phys(f, "NavigateDock", bay=dock), {f"AtBase({f},start)", f"HandEmpty({f})"},
            {f"Docked({f},work)"}, {f"AtBase({f},start)", f"AtBase({f},initial)", f"AtBase({f},retreat)"})
        add(_phys(f, "Retreat"), {f"Docked({f},work)", f"HandEmpty({f})"},
            {f"AtBase({f},retreat)", f"AtBase({f},start)", f"AtBase({f},initial)"}, {f"Docked({f},work)"})
    add(_phys("fetch0", "Load", object="parcel"),
        {"Docked(fetch0,work)", "At(parcel,source)", pick, empty, "HandEmpty(fetch0)"},
        {on, "Clear(source)"}, {"At(parcel,source)", empty})
    add(_phys(c, "WalkLoaded", object="parcel", dock="delivery"), {on, pick},
        {deliv, f"AtBase({c},retreat)"}, {pick})
    add(_phys("fetch1", "Unload", object="parcel", target="goal"),
        {"Docked(fetch1,work)", deliv, on, "Clear(goal)", "HandEmpty(fetch1)"},
        {"At(parcel,goal)", empty}, {on, "Clear(goal)"})
    return rows


def _protect_rows(task):
    from .protect_scene import strips_rows
    return strips_rows(task)


DOMAINS = {"og_fetch_go2": fetch_go2, "franka_protect": _protect_rows, "franka_carried": _protect_rows}


def build_case(task, observed_start):
    rows = DOMAINS[task["id"]](task)
    robots = [r["id"] for r in task["robots"] if any(p["robot"] == r["id"] for p, *_ in rows)]
    index = {r: i for i, r in enumerate(robots)}
    actions, phys = [], {}
    for p, pre, add, delete in rows:
        a = Action(p["name"], index[p["robot"]], pre, add, delete)
        actions.append(a)
        phys[a.name] = p
    vocab = set(task["goal"])
    for a in actions:
        vocab |= a.pre | a.add | a.delete
    start = frozenset(observed_start) & frozenset(vocab)
    goal = frozenset(task["goal"])
    case = _case(task["id"], actions, start, goal, len(robots))
    return case, phys, robots, frozenset(vocab)


def _case(name, actions, start, goal, n):
    """Case without a witness (Case.__post_init__ replays the witness; we verify by planning instead)."""
    obj = object.__new__(Case)
    for k, v in dict(name=name, actions=tuple(actions), start=start, goal=goal, witness=(),
                     focus=frozenset(), source="physical STRIPS model", team_size=n).items():
        object.__setattr__(obj, k, v)
    return obj


__all__ = ["DOMAINS", "build_case"]
