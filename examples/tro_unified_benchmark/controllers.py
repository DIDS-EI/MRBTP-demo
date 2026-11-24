"""Existing MABTP and FD plans, adapted without changing their algorithms."""
from __future__ import annotations

from dataclasses import dataclass, field
import multiprocessing as mp
from pathlib import Path
from time import perf_counter
import traceback
from typing import Any, cast

import py_trees
from py_trees.common import Status

from core.behavior_tree.base_nodes import Action as ActionNode, Condition
from core.behavior_tree.behavior_tree import BehaviorTree
from examples.concurrency_discrimination.model import Case, State
from examples.tro_baseline_pilot.external import FastDownward, validate_plan, export_pddl, classify


@dataclass
class Artifact:
    status: str
    seconds: float
    payload: Any = None
    detail: dict[str, Any] = field(default_factory=dict)


def _generate(connection: Any, case: Case, state: State, limit: float) -> None:
    try:
        from core.btp.multi_robot_basic import MABTP
        from core.envs.gridenv.minigrid.planning_action import PlanningAction
        start = perf_counter()
        planner = MABTP(start=state, env=None, verbose=False, max_time_limit=limit,
                        queue_dedup=True, structure_sharing=False)
        action_lists = [[PlanningAction(a.name, pre=a.pre, add=a.add, del_set=a.delete, cost=1)
                         for a in case.actions if a.robot == r] for r in range(case.robots)]
        planner.planning(case.goal, action_lists)
        search = perf_counter() - start
        if planner.expanded_time:
            connection.send(("timeout_unknown", None, dict(search_seconds=search)))
        else:
            conversion_start = perf_counter()
            btml = planner.get_btml_list()
            connection.send(("generated_not_solvability_proof", btml,
                             dict(search_seconds=search, btml_seconds=perf_counter()-conversion_start,
                                  expanded=planner.record_expanded_num)))
    except Exception:
        connection.send(("error", None, dict(traceback=traceback.format_exc())))
    finally:
        connection.close()


def generate(case: Case, state: State, limit: float) -> Artifact:
    context = mp.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(target=_generate, args=(send, case, state, limit))
    start = perf_counter()
    process.start()
    send.close()
    import threading
    expired = threading.Event()

    def stop_at_deadline() -> None:
        expired.set()
        if process.is_alive():
            process.terminate()

    watchdog = threading.Timer(max(0.0, limit-(perf_counter()-start)), stop_at_deadline)
    watchdog.start()
    try:
        if not receive.poll(max(0.0, limit - (perf_counter()-start))):
            return Artifact("timeout_unknown", perf_counter()-start,
                            detail=dict(hard_watchdog=True))
        try:
            status, payload, detail = receive.recv()
        except (EOFError, OSError) as error:
            if expired.is_set():
                return Artifact("timeout_unknown", perf_counter()-start,
                                detail=dict(hard_watchdog=True))
            raise RuntimeError("MRBTP worker exited without an artifact") from error
        if status == "error":
            raise RuntimeError(detail["traceback"])
        elapsed = perf_counter()-start
        if elapsed > limit:
            return Artifact("timeout_unknown", elapsed, detail=dict(hard_watchdog=True))
        return Artifact(status, elapsed, payload, detail)
    finally:
        watchdog.cancel()
        watchdog.join()
        if process.is_alive():
            process.terminate()
        process.join(timeout=1)
        if process.is_alive():
            process.kill()
            process.join()
        receive.close()


def solve_fd(solver: FastDownward, case: Case, state: State, directory: Path, limit: float) -> Artifact:
    import json
    import os
    import re
    import signal
    import subprocess
    import sys

    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    names = export_pddl(case, state, directory)
    command = [sys.executable, str(solver.path / "fast-downward.py"),
               "--build", "release_no_lp", "--plan-file", "plan.txt",
               "domain.pddl", "problem.pddl", "--search", "astar(lmcut())"]
    (directory / "command.json").write_text(json.dumps(dict(command=command, executed=not case.goal <= state)))
    code, status, plan = None, "solved", ()
    with (directory / "solver.log").open("x") as log:
        if case.goal <= state:
            log.write("Exact initial-goal check; no external process invoked.\n")
        else:
            process = subprocess.Popen(command, cwd=directory, stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            try:
                code = process.wait(timeout=max(0.0, limit-(perf_counter()-start)))
                status = classify(code)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                status = "timeout_unknown"
    text = (directory / "solver.log").read_text()
    if code == 12 and "Completely explored state space -- no solution!" in text:
        status = "unreachable"
    if status == "error":
        raise RuntimeError(f"FD program error {code}; see {directory}/solver.log")
    if status == "solved" and not case.goal <= state:
        lines = (directory / "plan.txt").read_text().splitlines()
        plan = tuple(names[line.strip().removeprefix("(").removesuffix(")").strip()]
                     for line in lines if line.strip() and not line.lstrip().startswith(";"))
        validate_plan(case, state, plan)
    expanded = re.findall(r"Expanded (\d+) state", text)
    memory = re.findall(r"Peak memory: (\d+) KB", text)
    elapsed = perf_counter()-start
    if elapsed > limit:
        status, plan = "timeout_unknown", ()
    return Artifact(status, elapsed, plan,
                    dict(expanded=int(expanded[-1]) if expanded else None, returncode=code,
                         search_reported_peak_kb=int(memory[-1]) if memory else None,
                         deadline_scope="export+driver+translation+search+parse+validate"))


class Repository:
    def __init__(self, solver: FastDownward, output: Path, limit: float):
        self.solver, self.output, self.limit = solver, output, limit
        self.cache: dict[Any, Artifact] = {}

    def get(self, kind: str, case: Case, state: State) -> Artifact:
        key = (kind, case.actions, case.goal, state)
        if key not in self.cache:
            directory = self.output / f"call_{len(self.cache):04d}_{kind}"
            if kind == "mr":
                artifact = generate(case, state, self.limit)
                directory.mkdir(parents=True)
            else:
                artifact = solve_fd(self.solver, case, state, directory, self.limit)
            artifact.detail["directory"] = str(directory)
            import json
            (directory / "artifact.json").write_text(json.dumps(
                dict(kind=kind, status=artifact.status, seconds=artifact.seconds,
                     state=sorted(state), goal=sorted(case.goal), detail=artifact.detail), indent=2))
            self.cache[key] = artifact
        return self.cache[key]


@dataclass
class Context:
    real: State
    predicted: State
    selected: str | None = None
    conditions: list[tuple[str, bool]] = field(default_factory=list)


@dataclass
class Agent:
    env: Context


class ProposalAction(ActionNode):
    def update(self) -> Status:
        context = cast(Context, self.env)
        if context.selected is not None:
            raise AssertionError("BT selected multiple actions")
        context.selected = self.name
        return Status.RUNNING


class ProposalCondition(Condition):
    def update(self) -> Status:
        context = cast(Context, self.env)
        present = self.name in context.predicted
        context.conditions.append((self.name, present))
        return Status.SUCCESS if present else Status.FAILURE


class MRController:
    def __init__(self, case: Case, btml: Any):
        literals = set(case.start | case.goal)
        for action in case.actions:
            literals.update(action.pre | action.add | action.delete)
        library = {"Action": {"Step": type("Step", (ProposalAction,), {})},
                   "Condition": {s.split("(")[0]: type(s.split("(")[0], (ProposalCondition,), {})
                                 for s in sorted(literals)}}
        self.trees = [BehaviorTree(btml=btml[r], behavior_lib=library) for r in range(case.robots)]
        self.queries = 0

    def propose(self, robot: int, real: State, predicted: State) -> tuple[Any, str] | None:
        context = Context(real, predicted)
        tree = self.trees[robot]
        tree.bind_agent(Agent(context))
        tree.tick(verbose=False)
        self.queries += 1
        return (None, context.selected) if context.selected else None

    def commit(self, token: Any) -> None:
        pass

    def evidence(self) -> dict[str, Any]:
        return dict(trees=[py_trees.display.ascii_tree(t.root) for t in self.trees],
                    node_count=sum(len(list(t.root.iterate())) for t in self.trees))


class ReadyOccurrence(py_trees.behaviour.Behaviour):
    def __init__(self, controller: Any, index: int):
        super().__init__(f"occurrence{index}:{controller.plan[index]}")
        self.controller, self.index = controller, index

    def update(self) -> Status:
        c = self.controller
        if c.ready(self.index, c.state):
            c.selected = (self.index, c.plan[self.index])
            return Status.RUNNING
        return Status.FAILURE


class RobotDone(py_trees.behaviour.Behaviour):
    def __init__(self, controller: Any, robot: int):
        super().__init__(f"robot{robot}_done")
        self.controller, self.robot = controller, robot

    def update(self) -> Status:
        return Status.SUCCESS if set(self.controller.robot_steps[self.robot]) <= self.controller.done else Status.FAILURE


class FDController:
    def __init__(self, case: Case, state: State, plan: tuple[str, ...], use_bt: bool):
        validate_plan(case, state, plan)
        self.models = {a.name: a for a in case.actions}
        self.plan, self.state, self.use_bt = plan, state, use_bt
        self.done: set[int] = set()
        self.selected: tuple[int, str] | None = None
        predecessors = [set(j for j in range(i) if
                        self.models[plan[j]].delete & (self.models[name].pre | self.models[name].add) or
                        self.models[name].delete & (self.models[plan[j]].pre | self.models[plan[j]].add))
                        for i, name in enumerate(plan)]
        origins: dict[str, int | None] = {fact: None for fact in state}
        for index, name in enumerate(plan):
            action = self.models[name]
            for fact in action.pre:
                assert fact in origins
                source = origins[fact]
                if source is not None:
                    predecessors[index].add(source)
            for fact in action.delete:
                origins.pop(fact, None)
            for fact in action.add:
                origins[fact] = index
        self.predecessors = tuple(frozenset(p) for p in predecessors)
        self.robot_steps = {r: [i for i, name in enumerate(plan) if self.models[name].robot == r]
                            for r in range(case.robots)}
        self.trees = {}
        if use_bt:
            for robot, indices in self.robot_steps.items():
                root = py_trees.composites.Selector(f"robot{robot}", memory=False,
                    children=[RobotDone(self, robot)] + [ReadyOccurrence(self, i) for i in indices])
                self.trees[robot] = py_trees.trees.BehaviourTree(root)

    def ready(self, index: int, state: State) -> bool:
        return (index not in self.done and self.predecessors[index] <= self.done
                and self.models[self.plan[index]].pre <= state)

    def propose(self, robot: int, real: State, predicted: State) -> tuple[Any, str] | None:
        self.state, self.selected = real, None
        if self.use_bt:
            self.trees[robot].tick()
        else:
            index = next((i for i in self.robot_steps[robot] if self.ready(i, real)), None)
            self.selected = (index, self.plan[index]) if index is not None else None
        return self.selected

    def commit(self, token: Any) -> None:
        index, name = token
        assert self.plan[index] == name and index not in self.done
        self.done.add(index)

    def evidence(self) -> dict[str, Any]:
        return dict(plan=self.plan, predecessors=[sorted(p) for p in self.predecessors],
                    ordering="causal links and threats; earliest ready occurrence; robot exclusion only at admission",
                    trees={r: py_trees.display.ascii_tree(t.root) for r,t in self.trees.items()},
                    node_count=sum(len(list(t.root.iterate())) for t in self.trees.values()))
