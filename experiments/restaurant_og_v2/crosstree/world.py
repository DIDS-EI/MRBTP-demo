"""Restaurant world adapted for scheduler experiments.

Differences from sim.restaurant_world.RestaurantWorld, all opt-in:
  * observe() is cached per physics instant (it is a pure function of the
    MuJoCo state and the contact read of the last audit); the original
    recomputes it ~30 times per 20 ms tick through shadow-data copies;
  * skill failures are local: a failure raised while advancing one robot's job
    (IK/grasp/navigation timeout, lost grasp) fails that job, sends the robot
    to a safe pose and leaves the rest of the world running. Safety violations
    raised by the audit (collisions, cargo falling, carrier tilt, solver
    warnings, global timeout) remain fatal, as before;
  * seeded domain randomization (initial poses, cargo mass/friction, robot
    speed limits), applied before the world settles.
No physics, contact model, controller law or success check is changed.
"""
from __future__ import annotations

import math
import random

import mujoco
import numpy as np

from scenes.restaurant_brunch import RestaurantBrunchScene
from sim.restaurant_world import RestaurantWorld

FATAL_PREFIXES = ("Unexpected collision", "Carrier lost", "Cargo fell", "Cargo left", "MuJoCo solver",
                  "Task simulation timeout", "Initial physical state", "Tree ", "Active action")


class Randomization:
    """Seeded perturbation. ``level=0`` reproduces the nominal scene exactly."""

    def __init__(self, seed: int, level: float = 1.0):
        self.seed, self.level = seed, level
        rng = random.Random(seed)
        u = lambda a: level * rng.uniform(-a, a)
        self.base_xy = {}
        self.base_yaw = {}
        self._u = u
        self.object_xy = {}
        self.mass_scale = 1 + u(.2)
        self.friction_scale = 1 + u(.15)
        self.base_speed = {}
        self.arm_speed = {}
        self.rng = rng

    def for_robot(self, rid: str):
        if rid not in self.base_xy:
            self.base_xy[rid] = (self._u(.02), self._u(.02))
            self.base_yaw[rid] = self._u(math.radians(2))
            self.base_speed[rid] = 1 + self._u(.25)
            self.arm_speed[rid] = 1 + self._u(.25)
        return self.base_xy[rid], self.base_yaw[rid]

    def for_object(self, oid: str):
        if oid not in self.object_xy:
            self.object_xy[oid] = (self._u(.005), self._u(.005))
        return self.object_xy[oid]

    def manifest(self):
        return dict(seed=self.seed, level=self.level, mass_scale=self.mass_scale,
                    friction_scale=self.friction_scale, base_xy=self.base_xy, base_yaw=self.base_yaw,
                    object_xy=self.object_xy, base_speed=self.base_speed, arm_speed=self.arm_speed)


def apply_randomization(m, data, spec, R):
    if R is None or R.level == 0:
        return data
    for o in spec["objects"]:
        body = m.body("object_" + o["id"]).id
        geom = m.geom("object_" + o["id"] + "_geom").id
        m.body_mass[body] = m.body_mass[body] * R.mass_scale
        m.geom_friction[geom, 0] = m.geom_friction[geom, 0] * R.friction_scale
        jnt = m.body_jntadr[body]
        if jnt >= 0 and m.jnt_type[jnt] == mujoco.mjtJoint.mjJNT_FREE:
            dx, dy = R.for_object(o["id"])
            adr = m.jnt_qposadr[jnt]
            data.qpos[adr] += dx
            data.qpos[adr + 1] += dy
    for r in spec["robots"]:
        if r["kind"] != "fetch":
            continue
        (dx, dy), dyaw = R.for_robot(r["id"])
        for name, delta in (("_nav_x", dx), ("_nav_y", dy), ("_nav_yaw", dyaw)):
            j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, r["id"] + name)
            if j >= 0:
                data.qpos[m.jnt_qposadr[j]] += delta
    mujoco.mj_forward(m, data)
    return data


class RandomizedScene(RestaurantBrunchScene):
    """Applies Randomization to the compiled model and initial qpos (before settling)."""

    def __init__(self, task_id, randomization: Randomization | None):
        super().__init__(task_id)
        self.randomization = randomization

    def initialize(self, scene_spec, data=None):
        data = super().initialize(scene_spec, data)
        return apply_randomization(scene_spec.compile(), data, scene_spec.spec, self.randomization)


class CrossTreeWorld(RestaurantWorld):
    def __init__(self, scene_spec, *, scene, randomization: Randomization | None = None,
                 local_failures: bool = True, **kwargs):
        self._obs_key, self._obs_val = None, None
        self._job_ctx = None
        self.local_failures = local_failures
        self.skill_failures = []
        self.randomization = randomization
        self.info_facts = set()
        super().__init__(scene_spec, scene=scene, **kwargs)
        if randomization is not None and randomization.level:
            for rid, kind in self.kind.items():
                if kind not in ("fetch", "panda"):
                    continue
                randomization.for_robot(rid)
                if kind == "fetch":
                    base = self.bases[rid]
                    base.max_v = base.max_v * randomization.base_speed[rid]
                self._scale_arm(rid, randomization.arm_speed[rid])

    def _scale_arm(self, rid, factor):
        c = self.controllers[rid]
        original = c.move

        def move(data=None, target_xyz=None, speed=.15):
            return original(data, target_xyz, speed * factor)
        c.move = move

    # -- cached observation ----------------------------------------------
    def observe(self):
        key = (float(self.data.time), self.control_world.physics_steps if hasattr(self, "control_world") else -1)
        if key != self._obs_key:
            self._obs_val = frozenset(super().observe())
            self._obs_key = key
        return set(self._obs_val) | self.info_facts

    # -- local skill failures --------------------------------------------
    def advance_job(self, j):
        self._job_ctx = j
        try:
            if j["status"] == "running" and j["type"] == "Inspect":
                self._advance_inspect(j)
            else:
                super().advance_job(j)
        finally:
            self._job_ctx = None

    def _advance_inspect(self, j):
        """Camera inspection: hover 12 cm above the part, dwell, return home. No contact."""
        r, o, c = j["robot"], j["object"], self.controllers[j["robot"]]
        age = self.sim_time - j["phase_started"]
        if j["phase"] == "init":
            p = self.object_position(o) + np.array([0., 0., .12])
            c.move(self.data, p, .15)
            self._phase(j, "hover")
        elif j["phase"] == "hover":
            if c.arrived(self.data):
                self._phase(j, "look")
            elif age > 15:
                self.fail(f"{r}/inspect: hover timeout")
        elif j["phase"] == "look":
            if age > j["definition"].get("dwell", 1.5):
                c.go_home(self.data)
                self._phase(j, "home")
        elif j["phase"] == "home":
            if c.at_home(self.data):
                j["stable"] = j["stable"] + .02
                if j["stable"] > .3:
                    self.info_facts |= set(j["definition"].get("records", ()))
                    self.finish(j)
            elif age > 15:
                self.fail(f"{r}/inspect: home timeout")

    def _job_for(self, reason):
        if self._job_ctx is not None:
            return self._job_ctx
        head = reason.split("/", 1)[0].split(":", 1)[0]
        j = self.jobs.get(head)
        return j if j is not None and j["status"] == "running" else None

    def fail(self, reason):
        j = None if (not self.local_failures or getattr(self, "settling", True)
                     or reason.startswith(FATAL_PREFIXES)) else self._job_for(reason)
        if j is None:
            return super().fail(reason)
        j["status"] = "failure"
        j["failure"] = reason
        for res in j.get("resources", ()):
            self.resources.pop(res, None)
        self.skill_failures.append(dict(time=self.sim_time, robot=j["robot"], action=j["key"], reason=reason))
        self.events.append({"time": self.sim_time, "event": "skill_failure", "robot": j["robot"],
                            "action": j["key"], "reason": reason})
        self._safe_pose(j["robot"])

    def _safe_pose(self, rid):
        kind, c = self.kind[rid], self.controllers[rid]
        if kind in ("fetch", "panda"):
            c.go_home(self.data)
        if kind == "fetch":
            self.bases[rid].command(self.bases[rid].position(self.data), 0.)
        elif kind in ("go2", "spot"):
            c.command(self.data.xpos[c.base, :2].copy(), 0.)

    def robot_settled(self, rid):
        """No job running and the arm (if any) at home: the robot is quiescent."""
        j = self.jobs.get(rid)
        if j is not None and j["status"] == "running":
            return False
        if self.kind[rid] in ("fetch", "panda"):
            return bool(self.controllers[rid].at_home(self.data))
        return True


def nominal_or_random(task_id, seed, level):
    R = Randomization(seed, level) if level else None
    scene = RandomizedScene(task_id, R)
    return scene, R


__all__ = ["CrossTreeWorld", "Randomization", "RandomizedScene", "nominal_or_random"]
