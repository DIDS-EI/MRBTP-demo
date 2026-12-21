"""Closed-loop iTHOR kitchen trials. Run with the repository's Python 3.11 planner."""
from __future__ import annotations

import argparse
from collections import deque
from functools import lru_cache
import json
import math
from pathlib import Path
import random
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT.parent / "IEEE-TRO-MRBTP/IEEE-TRO-MRBTP_修改版/new_experiments_20261213/embodied_home"
sys.path[:0] = [str(ROOT), str(HERE.parent), str(ROOT / "experiments/restaurant_og_v2")]
sys.path.append(str(ROOT / ".venv-thor-tro/lib/python3.11/site-packages"))
from ai2thor.controller import Controller
from ai2thor.build import COMMIT_ID
from examples.concurrency_discrimination.model import Case, action, facts
from examples.rank_chain_concurrency.executor import interferes
from crosstree.dispatch import Dispatcher, Flight
from crosstree.runner import PhysicalPolicy
import dispatchers as ext

SCENES = {"chill": ("FloorPlan1", "Apple", "Fridge", "LightSwitch"),
          "heat": ("FloorPlan2", "Potato", "Microwave", "Microwave")}
RULES = ("serial", ext.PSI, ext.ABL, "bt_gate", "bt_gate_is", "separate", *ext.EXTRA)
CAPS = {"disjoint": ({"door", "switch"}, {"pick", "put"}),
        "half": ({"door", "pick", "put"}, {"switch", "pick", "put"}),
        "same": ({"door", "pick", "put", "switch"},) * 2}
SKILL = {"open": "OpenObject", "close": "CloseObject", "pick": "PickupObject",
         "put": "PutObject"}


def op(a):
    return a.name.split(",")[1][:-1]


def domain(scene, level):
    initial = facts("closed", "outside", "unswitched")
    goal = facts("closed", "inside", "switched")
    actions = []
    for r, caps in enumerate(CAPS[level]):
        held = f"held{r}"
        if "door" in caps:
            actions += [action(r, "open", facts("closed", "unloaded"), facts("open"), facts("closed")),
                        action(r, "close", facts("open", "inside"), facts("closed"), facts("open"))]
        if "pick" in caps:
            actions.append(action(r, "pick", facts("outside"), facts(held), facts("outside")))
        if "put" in caps:
            actions.append(action(r, "put", facts(held, "open", "unloaded"), facts("inside"),
                                  facts(held, "unloaded")))
        if "switch" in caps:
            guard = facts("closed", "inside") if scene == "heat" else facts()
            actions.append(action(r, "switch", facts("unswitched") | guard,
                                  facts("switched"), facts("unswitched")))
    # Case requires a valid witness; it is never passed to search/dispatch.
    witness = tuple(next(a.name for a in actions if op(a) == name)
                    for name in ("open", "pick", "put", "close", "switch"))
    return Case(scene, tuple(actions), initial | facts("unloaded"), goal, witness,
                frozenset(), "AI2-THOR", 2)


@lru_cache(None)
def compile_policy(scene, level, independent):
    case = domain(scene, level)
    if not independent:
        return PhysicalPolicy(case)
    # Single-robot regression over the full goal. Tick both partial trees even
    # if neither initial state is covered. Preserve globally unique action IDs.
    local = []
    for r in range(2):
        subset = tuple(a for a in case.actions if a.robot == r)
        local.append(PhysicalPolicy(SimpleNamespace(name=scene, robots=2, start=case.start,
                                                    goal=case.goal, actions=subset)))
    return SimpleNamespace(case=case, goal=case.goal, local=local,
                           bt_select=lambda r, s: local[r].bt_select(r, s))


def jobs(case):
    stages = {"open": 0, "pick": 0, "put": 1, "close": 2,
              "switch": 3 if case.name == "heat" else 0}
    return [(stage, [[a] for a in case.actions if op(a) == name])
            for name, stage in stages.items()]


ext.jobs = jobs
ext.resources = lambda a: {"item"} if op(a) == "pick" else (
    {"item", "door"} if op(a) == "put" else {"switch" if op(a) == "switch" else "door"})


def point(pos):
    return tuple(round(pos[k]*4) for k in ("x", "z"))


def route(grid, start, target):
    """BFS on Unity's initial reachable grid to a near standoff point."""
    paths, queue = {start: []}, deque([start])
    while queue:
        x, z = queue.popleft()
        for child in ((x+1,z), (x-1,z), (x,z+1), (x,z-1)):
            if child in grid and child not in paths:
                paths[child] = paths[x,z] + [child]
                queue.append(child)
    def cost(p):
        d = math.hypot(p[0]/4-target["x"], p[1]/4-target["z"])
        return (max(0., d-1.1, .7-d), len(paths[p]), abs(d-.9), p)
    end = min(paths, key=cost)
    if math.hypot(end[0]/4-target["x"], end[1]/4-target["z"]) > 1.5:
        return None
    return paths[end]


class Kitchen:
    def __init__(self, controller, scene, seed):
        self.c, self.scene = controller, scene
        floor, item, box, switch = SCENES[scene]
        event = self.c.reset(scene=floor)
        objs = {o["objectType"]: o for o in event.events[0].metadata["objects"]}
        self.item, self.box, self.switch = [objs[k]["objectId"] for k in (item, box, switch)]
        self.targets = dict(open=self.box, close=self.box, pick=self.item,
                            put=self.box, switch=self.switch)
        points = self.c.step(action="GetReachablePositions", agentId=0,
                             raise_for_failure=True).metadata["actionReturn"]
        self.grid = {point(p): p for p in points}
        rng = random.Random(seed)
        starts = rng.sample(sorted(self.grid), 2)
        for r, p in enumerate(starts):
            self.c.step(**self.teleport(r, p, 90*r), raise_for_failure=True)
        pos = dict(objs[item]["position"])
        pos["x"] += rng.uniform(-.035, .035)
        pos["z"] += rng.uniform(-.035, .035)
        pos["y"] += .02
        self.c.step(action="PlaceObjectAtPoint", objectId=self.item, agentId=0,
                    position=pos, raise_for_failure=True)
        self.draw = dict(starts=starts, requested=pos, observed=self.objects()[self.item]["position"],
                         reachable=len(self.grid))
        self.trace = []

    def teleport(self, r, p, yaw):
        return dict(action="TeleportFull", agentId=r, position=self.grid[p],
                    rotation=dict(x=0, y=yaw, z=0), standing=True,
                    horizon=15, forceAction=True, renderImage=False)

    def objects(self):
        return {o["objectId"]: o for o in self.c.last_event.events[0].metadata["objects"]}

    def observe(self):
        o = self.objects()
        inside = self.box in (o[self.item]["parentReceptacles"] or [])
        switched = o[self.switch]["isToggled"] == (self.scene == "heat")
        labels = ["open" if o[self.box]["isOpen"] else "closed",
                  "switched" if switched else "unswitched", "inside" if inside else "unloaded"]
        if not inside and not o[self.item]["isPickedUp"]:
            labels.append("outside")
        for r, event in enumerate(self.c.last_event.events):
            if any(x["objectId"] == self.item for x in event.metadata["inventoryObjects"]):
                labels.append(f"held{r}")
        return facts(*labels)

    def position(self, r):
        return self.c.last_event.events[r].metadata["agent"]["position"]

    def commands(self, a):
        name, r = op(a), a.robot
        target = self.targets[name]
        center = self.objects()[target]["axisAlignedBoundingBox"]["center"]
        path = route(self.grid, point(self.position(r)), center)
        if path is None:
            return []
        commands = []
        for p in path:
            yaw = math.degrees(math.atan2(center["x"]-p[0]/4, center["z"]-p[1]/4)) % 360
            commands.append(self.teleport(r, p, yaw))
        act = SKILL.get(name, "ToggleObjectOff" if self.scene == "chill" else "ToggleObjectOn")
        commands.append(dict(action=act, agentId=r, objectId=target, forceAction=True,
                             renderImage=False, **({"placeStationary": True} if name == "put" else {})))
        return commands

    def execute(self, cmd, t):
        e = self.c.step(**cmd)
        meta = e.metadata
        ok = meta["lastActionSuccess"]
        pos = self.position(cmd["agentId"])
        if "position" in cmd:
            ok = ok and point(pos) == point(cmd["position"])
        self.trace.append(dict(t=t, agent=cmd["agentId"], primitive=cmd["action"],
                               xyz=pos, ok=ok, error=meta["errorMessage"], observed=sorted(self.observe())))
        return ok


def run(c, scene, level, seed, rule):
    w = Kitchen(c, scene, seed)
    p = compile_policy(scene, level, rule == "separate")
    case, state = p.case, w.observe()
    assert state == case.start, (state, case.start)
    policies = p.local if rule == "separate" else [p]
    plan = [dict(covered=q.in_roa(state), expanded=q.expanded, certificate=q.rank_certificate)
            for q in policies]
    extra = rule in ext.EXTRA
    d = ext.Baseline(p, rule) if extra else Dispatcher(
        p, "bt_gate_is" if rule == "separate" else rule, progress_ref="locked", unlock="none")
    flights, actions, checks = [], [], []
    reason, t, peak = "horizon", 0, 0
    while t < 180:
        if case.goal <= state and not flights:
            reason = "goal" if case.goal <= w.observe() else "unverified"
            break
        if extra:
            new = [Flight(len(actions)+i, a, None, False)
                   for i, a in enumerate(d.ready(state, [f.action for f in flights]))]
        else:
            new = d.decide(state, flights)
            if rule == ext.PSI:
                checks.extend(dict(t=t, **x) for x in ext.audit(p, state, flights, new, d.locked))
        for f in new:
            a = f.action
            assert a.pre <= state and not any(interferes(a, g.action) for g in flights)
            f.meta = dict(name=a.name, robot=a.robot, start=t, leader=f.leader,
                          rank=None if f.branch is None else f.branch.rank, end=None)
            actions.append(f.meta)
            f.commands = deque(w.commands(a))
            flights.append(f)
        if not flights:
            reason = ("fd_" + d.fd.status if rule == "fd" and d.fd.status != "solved" else "stalled")
            break
        peak = max(peak, len(flights))
        # Unity serializes calls. Only after each active skill has had one
        # primitive do we expose the new joint observation to the dispatcher.
        while flights and all(f.commands for f in flights):
            t += 1
            for f in flights:
                if not w.execute(f.commands.popleft(), t):
                    f.meta["failure"] = True
            if any(f.meta.get("failure") for f in flights) or t >= 180:
                break
        if any(f.meta.get("failure") for f in flights):
            reason = "unity_failure"
            break
        if t >= 180:
            break
        for f in list(flights):
            if not f.commands:
                if not w.trace or f.meta["start"] == t:
                    reason = "unreachable"
                    break
                state = f.action.apply(state)
                f.meta["end"] = t
                flights.remove(f)
                if extra:
                    d.commit(f.action)
        if reason == "unreachable":
            break
        if state != w.observe():
            reason = "model_mismatch"
            break
        state = w.observe()
    log = d.summary() if not extra else dict(d.log)
    if rule == "fd":
        log.update(status=d.fd.status, calls=d.fd.calls, plan=d.fd.plan_names)
    if rule == "auction":
        log.update(auctions=d.records)
    return dict(scene=scene, level=level, seed=seed, rule=rule, unity=COMMIT_ID,
                draw=w.draw, plans=plan, reason=reason, success=reason == "goal",
                rounds=t, makespan=t if reason == "goal" else None, peak=peak,
                messages=len(actions)+sum(a["end"] is not None or a.get("failure", False) for a in actions),
                dispatch=log, actions=actions, checks=checks, trace=w.trace,
                final=sorted(w.observe()), goal=sorted(case.goal))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", nargs="+", default=list(SCENES))
    ap.add_argument("--levels", nargs="+", default=list(CAPS))
    ap.add_argument("--rules", nargs="+", default=RULES)
    ap.add_argument("--seeds", nargs="+", type=int, default=list(range(10)))
    ap.add_argument("--out", type=Path, default=OUT/"raw")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    c = Controller(scene="FloorPlan1", agentCount=2, width=160, height=160, gridSize=.25,
                   allowAgentsToIntersect=True)
    try:
        for scene in args.scenes:
            for seed in args.seeds:
                for level in args.levels:
                    for rule in args.rules:
                        path = args.out/f"{scene}__{level}__{rule}__{seed}.json"
                        if path.exists():
                            continue
                        rec = run(c, scene, level, seed, rule)
                        temp = path.with_suffix(".tmp")
                        temp.write_text(json.dumps(rec, separators=(",", ":")))
                        temp.replace(path)
                        print(path.stem, rec["reason"], rec["rounds"], flush=True)
    finally:
        c.stop()


if __name__ == "__main__":
    main()
