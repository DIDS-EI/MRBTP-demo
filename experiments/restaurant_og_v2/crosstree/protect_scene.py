"""Physical twins of the paper's Examples 1 and 2 on two Franka arms.

franka_protect (Example 1, protected concurrency)
  Parts A and B start in their bins; arm0 handles only A, arm1 only B. Each arm
  moves its part to its slot on a shared inspection desk (PickPlace) and can
  inspect it there (camera hover, no contact). Inspection requires the other
  part to be still in its bin (one part in the camera field of view) and the
  desk fixture clamps parts, so no action returns a part to its bin.
    PickPlace(arm0,A,binA,deskA): A2 -> A1       Inspect(arm0,A): {A1, B2} -> G
    PickPlace(arm1,B,binB,deskB): B2 -> B1       Inspect(arm1,B): {B1, A2} -> G
  Under a common gate both PickPlace actions are admitted together and the
  team ends in {A1, B1}, from which no action applies.

franka_carried (Example 2, carried literal)
    arm0: Prep1 = PickPlace A binA->deskA (R -> P1), Prep2 = PickPlace A
          deskA->outA (P1 -> P2), Finish = Inspect A at outA, needs B in binB (P2, Q -> G)
    arm1: Use = PickPlace B binB->deskB (Q -> U), FinishB = Inspect B on the desk
          next to A (U, P1 -> G)
  Q is carried in the guard of Prep2 for Finish; Use threatens it. binB is
  placed farther from arm1 than binA from arm0, so Use outlasts Prep1, the
  timing under which the common gate fails symbolically.
"""
from __future__ import annotations

import json
import math
from copy import deepcopy

import mujoco

from planning.legacy import load_module
from scenes.base import ROOT, SceneSpec

from .world import apply_randomization

_ARMS = [{"id": "arm0", "kind": "panda", "initial": [-0.48, -0.45, 0.72], "yaw": math.pi / 2},
         {"id": "arm1", "kind": "panda", "initial": [0.48, -0.45, 0.72], "yaw": math.pi / 2}]
_PART = {"shape": "box", "half_size": [0.023, 0.023, 0.023], "mass": 0.07}
_HOME = ["HandEmpty(arm0)", "HandEmpty(arm1)", "Home(arm0)", "Home(arm1)"]

TASKS = {
    "franka_protect": {
        "title": "Two-arm protected inspection (Example 1 twin)",
        "stations": {"binA": [-0.50, 0.02, 0.72], "deskA": [-0.17, 0.10, 0.72],
                     "deskB": [0.17, 0.10, 0.72], "binB": [0.50, 0.02, 0.72]},
        "parts": {"partA": ("binA", [0.12, 0.55, 0.85, 1]), "partB": ("binB", [0.92, 0.45, 0.12, 1])},
    },
    "franka_carried": {
        "title": "Two-arm carried-literal staging (Example 2 twin)",
        "stations": {"binA": [-0.50, 0.02, 0.72], "deskA": [-0.17, 0.10, 0.72],
                     "outA": [-0.40, 0.25, 0.72], "deskB": [0.17, 0.10, 0.72],
                     "binB": [0.70, 0.18, 0.72]},
        "parts": {"partA": ("binA", [0.12, 0.55, 0.85, 1]), "partB": ("binB", [0.92, 0.45, 0.12, 1])},
    },
}


def task(task_id):
    t = deepcopy(TASKS[task_id])
    t.update(id=task_id, kind="panda", robots=deepcopy(_ARMS),
             objects=[dict(_PART, id=o, station=s, rgba=c) for o, (s, c) in t["parts"].items()],
             goal=["Inspected(batch)", *_HOME])
    t["initial"] = ([f"At({o},{s})" for o, (s, _) in t["parts"].items()]
                    + [f"Clear({s})" for s in t["stations"] if s not in {s for s, _ in t["parts"].values()}]
                    + _HOME)
    return t


def make_spec(t):
    base = json.loads((ROOT / "baseline/scenes/mujoco/panda_relay.json").read_text())
    base.update(id=t["id"], title=t["title"], kind="panda", stations=t["stations"], objects=t["objects"])
    base["robots"] = [dict(id=r["id"], kind=r["kind"], base=r["initial"], yaw=r["yaw"]) for r in t["robots"]]
    base["robots_by_id"] = {r["id"]: r for r in t["robots"]}
    base["table"] = {"center": [0, -.12, .68], "half_size": [1.0, .55, .04]}
    base["routes"] = []
    base["initial"] = list(t["initial"])
    base["goal"] = list(t["goal"])
    return base


class ArmScene:
    def __init__(self, task_id, randomization=None):
        self.task_id, self.randomization = task_id, randomization

    def build(self, out=None):
        load_module("build.py")  # puts the frozen baseline package on sys.path
        from backends.mujoco.scene_builder import build_scene
        spec = make_spec(task(self.task_id))
        result = SceneSpec(build_scene(spec), spec, {"scene": self.task_id,
                                                     "builder": "baseline scene_builder.build_scene"})
        result.compile()
        return result

    def initialize(self, scene_spec, data=None):
        d = load_module("build.py").initialize(scene_spec.compile(), scene_spec.spec, "panda")
        if data is not None:
            mujoco.mj_copyData(data, scene_spec.compile(), d)
            d = data
        return apply_randomization(scene_spec.compile(), d, scene_spec.spec, self.randomization)


def _pick(arm, part, src, dst):
    return (dict(robot=arm, type="PickPlace", resources=(), object=part, src=src, dst=dst,
                 name=f"PickPlace({arm},{part},{src},{dst})"),
            frozenset({f"At({part},{src})", f"Clear({dst})", f"HandEmpty({arm})", f"Home({arm})"}),
            frozenset({f"At({part},{dst})", f"Clear({src})"}),
            frozenset({f"At({part},{src})", f"Clear({dst})"}))


def _inspect(arm, part, needs):
    return (dict(robot=arm, type="Inspect", resources=(), object=part, records=["Inspected(batch)"],
                 name=f"Inspect({arm},{part})"),
            frozenset({*needs, f"HandEmpty({arm})", f"Home({arm})"}),
            frozenset({"Inspected(batch)"}), frozenset())


def strips_rows(t):
    if t["id"] == "franka_protect":
        return [_pick("arm0", "partA", "binA", "deskA"),
                _inspect("arm0", "partA", {"At(partA,deskA)", "At(partB,binB)"}),
                _pick("arm1", "partB", "binB", "deskB"),
                _inspect("arm1", "partB", {"At(partB,deskB)", "At(partA,binA)"})]
    if t["id"] == "franka_carried":
        return [_pick("arm0", "partA", "binA", "deskA"),
                _pick("arm0", "partA", "deskA", "outA"),
                _inspect("arm0", "partA", {"At(partA,outA)", "At(partB,binB)"}),
                _pick("arm1", "partB", "binB", "deskB"),
                _inspect("arm1", "partB", {"At(partB,deskB)", "At(partA,deskA)"})]
    raise ValueError(t["id"])


__all__ = ["TASKS", "ArmScene", "strips_rows", "task"]
