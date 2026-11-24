"""Persistent real-BT audit under explicit serial robot-priority contracts.

No handwritten BT, reachability-oracle-guided switching, replanning or rank
shield is used. Baseline uses fixed robot order. The rank_robot comparator
uses the ALREADY EXISTING sigma_rho planner branch rank to choose only a robot,
then ticks its entire real BT and independently checks action matching and
strict rank decrease. It does not bypass the tree or claim general equivalence
between symbolic sigma_rho dispatch and arbitrary generated BT control flow.
Actions are deterministic, fully observed, 1 or 2 selected updates;
effects are committed by the action leaf. The baseline returns RUNNING after
commit, matching the symbolic executor. A SUCCESS-on-completion diagnosis uses
an explicit one-action-per-robot-round gate so parent actions cannot commit in
the same tick. Both contracts keep persistent node state and converge to stable
all-root SUCCESS after goal. Positive conditions read actual state only.

The paper says 'appropriate order' / 'highest priority robot' but does not
fully define priority construction in the cited passage. Fixed robot ID order
is an explicit interpretation, NOT a certified implementation of the theorem.
The simultaneous-snapshot comparator is deliberately outside serial assumptions.
"""
from __future__ import annotations

import argparse
from collections import Counter, deque
from dataclasses import asdict, dataclass
import hashlib
from itertools import permutations, product
import json
from pathlib import Path
from time import perf_counter

from py_trees.common import Status

from core.behavior_tree.base_nodes import Action as ActionNode, Condition
from core.behavior_tree.behavior_tree import BehaviorTree
from core.btp.multi_robot_basic import MABTP

from .audit import Model, oracle_winning, subsets


@dataclass(frozen=True)
class Task:
    name: str
    models: tuple[Model, ...]
    robots: tuple[int, ...]
    start: frozenset[str]
    goal: frozenset[str]

    @property
    def nrobots(self):
        return max(self.robots, default=0) + 1


def walk(root, address="0"):
    yield address, root
    subtree = getattr(root, "subtree", None)
    if subtree is not None:
        yield from walk(subtree.root, address + "/sub")
    for index, child in enumerate(getattr(root, "children", ())):
        yield from walk(child, address + f"/{index}")


def node_snapshot(trees):
    records = []
    for robot, tree in enumerate(trees):
        nodes = list(walk(tree.root))
        addresses = {id(node): address for address, node in nodes}
        for address, node in nodes:
            records.append(dict(robot=robot, address=address, name=node.name,
                kind=type(node).__name__, status=node.status.name,
                memory=getattr(node, "memory", None),
                current_child=addresses.get(id(getattr(node, "current_child", None))),
                progress=getattr(node, "progress", None)))
    return records


class ActionLeaf(ActionNode):
    progress = 0

    def initialise(self):
        self.progress = 0

    def update(self):
        if any(s["robot"] == self.agent.id for s in self.env.selected):
            return Status.RUNNING
        model = self.env.models[self.name]
        if not model.pre <= self.env.state:
            return Status.FAILURE
        self.progress += 1
        ready = self.progress >= self.env.duration
        self.env.selected.append(dict(robot=self.agent.id, action=self.name, ready=ready))
        if ready:
            self.env.pending.append(model)
            if self.env.mode == "serial":
                self.env.state = model.successor(self.env.state)
            self.progress = 0
            return Status.SUCCESS if self.env.action_terminal == "success" else Status.RUNNING
        return Status.RUNNING


class ConditionLeaf(Condition):
    def update(self):
        return Status.SUCCESS if self.name in self.env.state else Status.FAILURE


class World:
    def __init__(self, task, mode, duration):
        self.state = task.start
        self.models = {m.name: m for m in task.models}
        self.mode = mode
        self.duration = duration
        self.selected = []
        self.pending = []


class Agent:
    def __init__(self, robot, world):
        self.id = robot
        self.env = world


def build(task, pruning="subset"):
    from unittest.mock import patch
    from core.btp.base.planning_agent import PlanningAgent

    class ExactAgent(PlanningAgent):
        def has_no_subset(self, condition):
            return condition not in self.expanded_condition_dict

    if pruning not in ("subset", "exact"):
        raise ValueError("unsupported pruning")
    lists = [[] for _ in range(task.nrobots)]
    for model, robot in zip(task.models, task.robots):
        lists[robot].append(model.planning_action())
    planner = MABTP(start=task.start, env=None, structure_sharing=False,
                    queue_dedup=True, max_time_limit=30.0)
    if pruning == "exact":
        with patch("core.btp.multi_robot_basic.PlanningAgent", ExactAgent):
            planner.planning(task.goal, lists)
    else:
        planner.planning(task.goal, lists)
    if planner.termination_reason == "max_time_limit":
        raise RuntimeError("planning budget unknown")
    return planner, planner.get_btml_list()


def run(task, priority=None, *, mode="serial", duration=1, budget=128,
        keep_trace=True, action_terminal="running", pruning="subset"):
    if action_terminal not in ("running", "success"):
        raise ValueError("unsupported action terminal")
    if mode not in ("serial", "snapshot", "rank_robot") or duration not in (1, 2):
        raise ValueError("unsupported contract")
    priority = tuple(range(task.nrobots)) if priority is None else tuple(priority)
    if sorted(priority) != list(range(task.nrobots)):
        raise ValueError("priority must be a permutation")
    planner, btml = build(task, pruning)
    world = World(task, "snapshot" if mode == "snapshot" else "serial", duration)
    world.action_terminal = action_terminal
    from core.btp.scheduler import PrioritizedSwitchingScheduler
    scheduler = PrioritizedSwitchingScheduler.from_planner(planner)
    rank_mismatches = rank_non_decreases = 0
    literals = set(task.start | task.goal)
    for model in task.models:
        literals.update(model.pre | model.add | model.delete)
    library = {"Action": {name: type(name, (ActionLeaf,), {}) for name in
                {m.name.split("(", 1)[0] for m in task.models}},
               "Condition": {name: type(name, (ConditionLeaf,), {}) for name in
                {p.split("(", 1)[0] for p in literals}}}
    trees = [BehaviorTree(btml=b, behavior_lib=library) for b in btml]
    for i, tree in enumerate(trees):
        tree.bind_agent(Agent(i, world))
    active = None
    trace = []
    seen = {}
    rounds = commits = 0
    initial_nodes = node_snapshot(trees)

    def config():
        return dict(state=sorted(world.state), active=active,
                    nodes=node_snapshot(trees), mode=mode, duration=duration,
                    priority=list(priority), intentions=[], failures=[],
                    action_terminal=action_terminal, pruning=pruning)

    while True:
        if task.goal <= world.state:
            terminal, cycle = "goal", None
            break
        current = config()
        key = json.dumps(current, sort_keys=True)
        if key in seen:
            terminal = "cycle"
            cycle = dict(first=seen[key], repeat=rounds, configuration=current)
            break
        if rounds >= budget:
            terminal, cycle = "budget_unknown", None
            break
        seen[key] = rounds
        before = world.state
        world.selected, world.pending = [], []
        expected = scheduler.select(before) if mode == "rank_robot" else None
        rank_before = scheduler.min_valid_rank(before)
        if active is not None and mode != "snapshot":
            order = (active,)
        elif mode == "rank_robot":
            order = () if expected is None else (expected.agent_id,)
        else:
            order = priority
        ticked = []
        for robot in order:
            ticked.append(robot)
            trees[robot].tick(verbose=False)
            if world.selected and mode != "snapshot":
                chosen = world.selected[-1]
                active = None if chosen["ready"] else robot
                break
        if not world.selected:
            active = None
        if mode == "snapshot":
            for model in world.pending:
                if not model.pre <= before:
                    raise AssertionError("snapshot action precondition was not true")
            added = frozenset().union(*(m.add for m in world.pending))
            deleted = frozenset().union(*(m.delete for m in world.pending))
            world.state = (before | added) - deleted
        rank_after = scheduler.min_valid_rank(world.state)
        if mode == "rank_robot":
            if expected is None or not world.selected or world.selected[0]["action"] != expected.action:
                rank_mismatches += 1
            if world.pending and not task.goal <= world.state:
                if rank_before is None or rank_after is None or rank_after >= rank_before:
                    rank_non_decreases += 1
        rounds += 1
        commits += len(world.pending)
        if keep_trace:
            trace.append(dict(round=rounds, before=sorted(before),
                selected=world.selected, committed=[m.name for m in world.pending],
                after=sorted(world.state), ticked=ticked, configuration=config(),
                expected_action=None if expected is None else expected.action,
                rank_before=rank_before, rank_after=rank_after))
    terminal_probe = None
    if terminal == "goal":
        before = world.state
        world.selected, world.pending = [], []
        for tree in trees:
            tree.tick(verbose=False)
        terminal_probe = dict(root_statuses=[t.root.status.name for t in trees],
                              additional_actions=world.selected,
                              state_unchanged=world.state == before)
        if not all(t.root.status == Status.SUCCESS for t in trees) or world.selected or world.state != before:
            raise AssertionError("goal does not stabilize to BT team SUCCESS")
    return dict(task=task.name, status=terminal, rounds=rounds, commits=commits,
        final_state=sorted(world.state), priority=list(priority), mode=mode,
        duration=duration, budget=budget, cycle=cycle, trace=trace,
        action_terminal=action_terminal, pruning=pruning, terminal_probe=terminal_probe,
        rank_action_mismatches=rank_mismatches, rank_non_decreases=rank_non_decreases,
        initial_nodes=initial_nodes if keep_trace else [],
        planning_termination=planner.termination_reason,
        coverage_start=any(c <= task.start for a in planner.planned_agent_list
                           for c in a.expanded_condition_dict))


def replay(task, record):
    models = {m.name: m for m in task.models}
    state = task.start
    for event in record["trace"]:
        assert sorted(state) == event["before"]
        actions = [models[name] for name in event["committed"]]
        if record["mode"] != "snapshot":
            assert len(event["selected"]) <= 1 and len(actions) <= 1
            for action in actions:
                assert action.pre <= state
                state = (state | action.add) - action.delete
        else:
            assert all(a.pre <= state for a in actions)
            state = (state | frozenset().union(*(a.add for a in actions))) - frozenset().union(
                *(a.delete for a in actions))
        assert sorted(state) == event["after"]
    assert sorted(state) == record["final_state"]
    assert record["rounds"] == len(record["trace"])
    assert record["commits"] == sum(len(e["committed"]) for e in record["trace"])
    if record["status"] == "goal":
        assert task.goal <= state
    else:
        assert not task.goal <= state
    rebuilt = run(task, record["priority"], mode=record["mode"],
                  duration=record["duration"], budget=record["budget"],
                  action_terminal=record["action_terminal"], pruning=record["pruning"])
    assert rebuilt == record, "BT configuration/selection/termination does not reproduce"


def reachable(task, limit=4096):
    queue = deque([task.start])
    parent = {task.start: None}
    while queue:
        state = queue.popleft()
        for model in task.models:
            if model.pre <= state:
                successor = model.successor(state)
                if successor not in parent:
                    if len(parent) >= limit:
                        raise RuntimeError("state budget unknown")
                    parent[successor] = (state, model.name)
                    queue.append(successor)
    return set(parent)


def shortest_plan(task):
    queue = deque([task.start])
    parent = {task.start: None}
    while queue:
        state = queue.popleft()
        if task.goal <= state:
            path = []
            while parent[state] is not None:
                state, action = parent[state]
                path.append(action)
            return list(reversed(path))
        for model in task.models:
            if model.pre <= state:
                successor = model.successor(state)
                if successor not in parent:
                    parent[successor] = (state, model.name)
                    queue.append(successor)
    return None


def fixtures():
    def model(name, pre=(), add=(), delete=()):
        return Model(name + "(x)", frozenset(p + "(x)" for p in pre),
                     frozenset(p + "(x)" for p in add), frozenset(p + "(x)" for p in delete))
    p, g = frozenset({"P(x)"}), frozenset({"G(x)"})
    sequence = (model("Prepare", ("P",), ("Q",)), model("Finish", ("Q",), ("G",)))
    loop = (model("Refill", ("Enabled",), ("P",), ("Q",)),
            model("Convert", ("P",), ("Q",), ("P",)), model("Finish", ("Q",), ("G",)))
    return (
        Task("sequential", sequence, (0, 0), p, g),
        Task("heterogeneous_support", sequence, (0, 1), p, g),
        Task("backup_equal_guard", (model("Consume", ("P", "R"), ("G",), ("R",)),
             model("Keep", ("P", "R"), ("G",))), (0, 0), p | {"R(x)"}, g),
        Task("serial_priority_interference", loop, (0, 1, 1), p | {"Enabled(x)"}, g),
        Task("snapshot_consumption", (
            model("FinishLeft", ("Q", "L"), ("G",)),
            model("ConsumeLeft", ("P", "Q"), ("L",), ("P",)),
            model("FinishRight", ("P", "R"), ("G",)),
            model("ConsumeRight", ("P", "Q"), ("R",), ("Q",))),
            (0, 0, 1, 1), p | {"Q(x)"}, g),
    )


def focused():
    output = []
    for task in fixtures():
        paths = shortest_plan(task)
        states = reachable(task)
        winning = oracle_winning(task.models, states, task.goal)
        runs = []
        for priority in permutations(range(task.nrobots)):
            for duration in (1, 2):
                for mode in ("serial", "snapshot"):
                    record = run(task, priority, mode=mode, duration=duration)
                    replay(task, record)
                    record["posthoc_final_solvable"] = frozenset(record["final_state"]) in winning
                    runs.append(record)
        controls = []
        if task.name == "serial_priority_interference":
            for pruning in ("subset", "exact"):
                for terminal in ("running", "success"):
                    record = run(task, (0, 1), pruning=pruning, action_terminal=terminal)
                    replay(task, record)
                    assert record["status"] == "cycle" and record["coverage_start"]
                    controls.append(record)
        for duration in (1, 2):
            record = run(task, mode="rank_robot", duration=duration)
            replay(task, record)
            runs.append(record)
        output.append(dict(task=asdict(task), forward_witness=paths,
                           reachable_states=len(states), runs=runs,
                           diagnosis_controls=controls,
                           paper_action_assumptions=all(not (m.add & m.delete or m.add & m.pre)
                                                        for m in task.models)))
    from examples.ai2thor_edge_scene.model import breakfast_scene
    case = breakfast_scene()
    task = Task(case.name, tuple(Model(a.name, a.pre, a.add, a.delete) for a in case.actions),
                tuple(a.robot for a in case.actions), case.start, case.goal)
    states = reachable(task)
    winning = oracle_winning(task.models, states, task.goal)
    counts = Counter()
    rank_counts = Counter()
    rank_mismatches = rank_non_decreases = 0
    failures = []
    for state in sorted(winning, key=lambda s: (len(s), sorted(s))):
        derived = Task(task.name, task.models, task.robots, state, task.goal)
        record = run(derived, keep_trace=False)
        counts[record["status"]] += 1
        ranked = run(derived, mode="rank_robot", keep_trace=False)
        rank_counts[ranked["status"]] += 1
        rank_mismatches += ranked["rank_action_mismatches"]
        rank_non_decreases += ranked["rank_non_decreases"]
        if record["status"] != "goal" and len(failures) < 3:
            detailed = run(derived)
            replay(derived, detailed)
            failures.append(dict(start=sorted(state), run=detailed,
                                 forward_witness=shortest_plan(derived)))
    records = [run(task, duration=d, mode=m) for d in (1, 2) for m in ("serial", "rank_robot")]
    for record in records:
        replay(task, record)
    output.append(dict(task=asdict(task), reachable_states=len(states),
        winning_states=len(winning), winning_start_results=dict(counts),
        rank_start_results=dict(rank_counts), rank_action_mismatches=rank_mismatches,
        rank_non_decreases=rank_non_decreases,
        failure_examples=failures, runs=records, forward_witness=shortest_plan(task)))
    return output


def small_domain():
    states = subsets(("A(x)", "B(x)"))
    specifications = [(p, a, d) for p, a, d in product(states, repeat=3) if not a & d]
    results = Counter()
    rank_results = Counter()
    rank_mismatches = rank_non_decreases = 0
    failures = []
    started = perf_counter()
    for first, second in product(specifications, repeat=2):
        models = tuple(Model(f"Act{i}(x)", *spec) for i, spec in enumerate((first, second)))
        for goal in states[1:]:
            winning = oracle_winning(models, states, goal)
            for robots in ((0, 0), (0, 1)):
                for priority in permutations(range(max(robots) + 1)):
                    for start in sorted(winning, key=lambda s: (len(s), sorted(s))):
                        task = Task("two_atom", models, robots, start, goal)
                        record = run(task, priority, keep_trace=False)
                        results[record["status"]] += 1
                        if priority == tuple(range(max(robots) + 1)):
                            ranked = run(task, mode="rank_robot", keep_trace=False)
                            rank_results[ranked["status"]] += 1
                            rank_mismatches += ranked["rank_action_mismatches"]
                            rank_non_decreases += ranked["rank_non_decreases"]
                        if record["status"] != "goal" and len(failures) < 5:
                            detail = run(task, priority)
                            replay(task, detail)
                            failures.append(dict(task=asdict(task), run=detail,
                                                 forward_witness=shortest_plan(task)))
    return dict(states=4, specifications=len(specifications),
                action_pairs=len(specifications) ** 2, all_nonempty_goals=3,
                starts="all forward-solvable states", robot_assignments=[[0, 0], [0, 1]],
                priority_orders="all fixed robot permutations", duration=1,
                serial_results=dict(results), rank_results=dict(rank_results),
                rank_action_mismatches=rank_mismatches, rank_non_decreases=rank_non_decreases,
                failure_examples=failures,
                seconds=perf_counter() - started,
                scope="actual persistent generated BT; bounded corroboration, not universal FTS proof")


def source_fingerprints():
    root = Path(__file__).resolve().parents[2]
    paths = set((root / "core/btp").rglob("*.py"))
    paths.update((root / "core/behavior_tree").rglob("*.py"))
    paths.update((root / "core/utils").rglob("*.py"))
    paths.update((root / "examples/pruning_coverage_audit").glob("*.py"))
    paths.add(root / "examples/ai2thor_edge_scene/model.py")
    paths.add(root / "examples/edge_coverage/model.py")
    paths.add(root / "docs/cys/MRBTP.pdf")
    paths.add(root / "core/envs/gridenv/minigrid/planning_action.py")
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def encode(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(type(value))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("output exists")
    import importlib.metadata
    import os
    import platform

    seed = os.environ.get("PYTHONHASHSEED", "")
    if not seed.isdecimal():
        parser.error("set fixed integer PYTHONHASHSEED")
    fingerprints = source_fingerprints()
    records = focused()
    report = dict(contract=__doc__, focused=records, exhaustive=small_domain(),
        python=platform.python_version(), py_trees=importlib.metadata.version("py_trees"),
        pythonhashseed=seed, source_sha256=fingerprints,
        proof_bridge="Conditional lemma: k(c) is first expansion rank of target c; "
        "for each retained non-goal c there is an older generating branch whose guard is c "
        "and target rank is smaller. A valid chosen branch b establishes its target c. "
        "If k(c)=0 it establishes goal; otherwise the generating branch becomes valid "
        "and min valid rank strictly decreases. Therefore atomic serial dispatch of "
        "minimum-rank valid branches terminates within mu(s0)+1 commits. To lift this "
        "to real BT FTS, actual leaf selection must implement that branch and the action "
        "must finish in bounded time without interfering events; goal must stabilize to "
        "team SUCCESS. This audit verifies matching/decline on its finite fixtures, "
        "not a general BT compilation/scheduling refinement proof.",
        paper_already_contains={"p4": "Proposition 3 appropriate serial order assumption; "
            "otherwise deadlocks or departures from ROA", "p14": "Limitations and Future Work "
            "Assumption: cyclic interference and simultaneous deletion example; intention sharing "
            "and deadlock detection; Parallelization: future subtree/runtime scheduling"},
        decision="Retain serial reachability completeness under prior coverage assumptions. "
            "Do not promise arbitrary fixed robot order real-BT FTS. Existing rank scheduling "
            "resolves the localized counterexample; no subset core change is justified. "
            "Concurrent completion and scheduling were already identified in original paper; "
            "this audit and rank clarification are not new T-RO method contributions.")
    if fingerprints != source_fingerprints():
        raise RuntimeError("source changed during audit")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=encode)
        handle.write("\n")
    print(json.dumps(dict(output=str(args.out), exhaustive=report["exhaustive"]["serial_results"],
        focused=[dict(name=r["task"]["name"], statuses=[x["status"] for x in r["runs"]])
                 for r in records]), ensure_ascii=False))


if __name__ == "__main__":
    main()
