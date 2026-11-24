"""MRBTP adapter: one generated tree per robot, one shared physical clock."""
from pathlib import Path
import json
import re
import numpy as np
import py_trees

from core.interfaces import register_backend
from core.behavior_tree.behavior_library import BehaviorLibrary
from core.envs.mujoco.behavior_lib.Action.Transfer import Transfer
from .physics import PhysicsWorld

ROOT = Path(__file__).resolve().parents[2]
SCENE_DIR = ROOT / "scenes" / "mujoco"


def load_spec(scene):
    if isinstance(scene, dict):
        return scene
    path = Path(scene)
    if not path.is_file():
        path = SCENE_DIR / f"{scene}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class MuJoCoAgent:
    def __init__(self, env, index, robot_id):
        self.env, self.id, self.robot_id = env, index, robot_id
        self.bt = None
        self.ticks = 0
        self.predict_condition = {"success": set(), "fail": set()}

    @property
    def position(self):
        return tuple(self.env.world.spec["robots"][self.id]["base"][:2])

    @property
    def front_pos(self):
        return tuple(self.env.world.tcp_position(self.robot_id)[:2])

    def step(self, action=None):
        if action is not None:
            raise ValueError("Commands must be issued by the bound behavior tree")
        if self.bt is not None:
            self.bt.tick()
            self.ticks += 1


class MuJoCoBackend:
    def __init__(self, scene="panda_relay", *, seed=0, render=False, **kwargs):
        self.spec = load_spec(scene)
        self.world = PhysicsWorld(self.spec, seed=seed)
        self.print_ticks = False
        self.agents = [MuJoCoAgent(self, i, r["id"]) for i, r in enumerate(self.spec["robots"])]
        self.goal = set(self.spec["goal"])
        self.requested = {}
        self.trace = []
        self.bt_bound = False
        self.planner = None
        self.reset(seed=seed)

    @property
    def state(self):
        return self.world.observe()

    @property
    def width(self):
        return int(np.ceil(2 * self.spec["table"]["half_size"][0] * 100))

    @property
    def height(self):
        return int(np.ceil(2 * self.spec["table"]["half_size"][1] * 100))

    def get_room_index(self, pos):
        # One continuous workcell; no fabricated discrete navigation.
        c, h = self.spec["table"]["center"], self.spec["table"]["half_size"]
        return 0 if all(abs(pos[i] - c[i]) <= h[i] for i in range(2)) else -1

    def reset(self, *, seed=None):
        self.world.reset(seed=0 if seed is None else seed)
        self.requested.clear()
        self.trace.clear()
        for agent in self.agents:
            agent.bt, agent.ticks = None, 0
        self.bt_bound = False
        # The initial predicates are measured after physical settling.
        for _ in range(30):
            self.world.step()
        if self.world.failure_reason:
            raise RuntimeError(self.world.failure_reason)
        self.initial_state = self.state.copy()
        missing = set(self.spec["initial"]) - self.initial_state
        if missing:
            raise ValueError(f"Configured initial state not observed: {sorted(missing)}")
        # NumPy writes now fail; the MuJoCo C solver retains ownership of integration.
        self.world.data.qpos.flags.writeable = False
        self.world.data.qvel.flags.writeable = False
        return self.initial_state.copy()

    def get_initial_state(self):
        return self.initial_state.copy()

    def create_action_model(self):
        self.action_lists = [Transfer.get_planning_action_list(a.robot_id, self.spec) for a in self.agents]
        self.action_by_name = {m.name: m for actions in self.action_lists for m in actions}
        return self.action_lists

    def check_conflict(self, conditions):
        at = {}
        for fact in conditions:
            match = re.fullmatch(r"At\(([^,]+),([^,]+)\)", fact)
            if match:
                obj, station = match.groups()
                if obj in at and at[obj] != station:
                    return True
                at[obj] = station
                if f"Clear({station})" in conditions:
                    return True
        return False

    def plan(self):
        from core.btp import MRBTP
        actions = self.create_action_model()
        library = BehaviorLibrary(ROOT / "core" / "envs" / "mujoco" / "behavior_lib")
        planner = MRBTP(self, self.goal, self.get_initial_state(), actions,
                        num_agent=len(self.agents), with_comp_action=False, max_time_limit=10)
        planner.planning()
        planner.get_btml_and_bt_ls(behavior_lib=[library.clone() for _ in self.agents])
        for agent, bt in zip(self.agents, planner.bt_ls):
            # MRBTP assumes atomic actions. A physical Transfer consumes its start
            # conditions while RUNNING: latch only its local action sequence, not
            # the outer reactive selectors. Safety is rechecked every substep.
            for node in bt.root.iterate():
                if isinstance(node, py_trees.composites.Sequence) and any(type(n).__name__ == "Transfer" for n in node.children):
                    node.memory = True
            bt.bind_agent(agent)
            agent.bt = bt
        self.planner, self.bt_bound = planner, True
        return planner

    def step(self):
        if not self.bt_bound:
            raise RuntimeError("Call plan() to generate/bind one BT per robot first")
        self.requested.clear()
        before = len(self.world.events)
        for agent in self.agents:
            agent.step()
        # Never advance an abandoned physical action behind the tree's back.
        for robot, job in self.world.jobs.items():
            if job["status"] == "running" and self.requested.get(robot) != job["key"]:
                self.world._fail("Running physical action was preempted; safe stop", robot)
        self.world.step()
        self.trace.append({"time": self.world.sim_time, "state": sorted(self.state),
                           "trees": {a.robot_id: a.bt.root.status.name for a in self.agents},
                           "active": {r: j["phase"] for r, j in self.world.jobs.items() if j["status"] == "running"},
                           "events": self.world.events[before:]})
        return self.state

    def success(self):
        return (not self.world.failure_reason and self.goal <= self.state
                and not any(j["status"] == "running" for j in self.world.jobs.values()))

    def export_plan(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        for agent in self.agents:
            agent.bt.save_btml(str(directory / f"{agent.robot_id}.bt"))
        (directory / "task_and_actions.json").write_text(json.dumps({
            "scene": self.spec, "observed_initial": sorted(self.initial_state), "goal": sorted(self.goal),
            "robot_count": len(self.agents), "action_models": {
                a.robot_id: [m.to_dict() for m in self.action_lists[a.id]] for a in self.agents},
            "planner": "core.btp.MRBTP / MABTP", "atomic_action_adapter": "memory at Transfer parent sequence",
            "planning_seconds": self.planner.expanded_time,
            "expanded_conditions": self.planner.record_expanded_num,
        }, ensure_ascii=False, indent=2), encoding="utf-8")


register_backend("mujoco", lambda scene, **kwargs: MuJoCoBackend(scene, **kwargs))
