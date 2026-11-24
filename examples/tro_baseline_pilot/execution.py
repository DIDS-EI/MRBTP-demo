"""Common atomic batch execution and identical plan-DAG native/BT controllers."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import py_trees
from py_trees.common import Status

from examples.concurrency_discrimination.bt import GeneratedPolicy
from examples.concurrency_discrimination.model import Action, Case, State, batch_successor, order_safe
from .cases import Episode, witness_from
from .external import FastDownward, SearchResult, validate_plan

METHODS = ("mrbtp_core_real_state", "fd_native_dag", "fd_plan_bt")


def conflicts(a: Action, b: Action) -> bool:
    return bool(a.robot == b.robot or a.delete & (b.pre | b.add)
                or b.delete & (a.pre | a.add))


class Occurrence(py_trees.behaviour.Behaviour):
    def __init__(self, controller: PlanController, index: int):
        super().__init__(name=f"{index}:{controller.plan[index]}")
        self.controller, self.index = controller, index

    def update(self):
        c = self.controller
        if self.index in c.done:
            return Status.SUCCESS
        act = c.models[c.plan[self.index]]
        if c.predecessors[self.index] <= c.done and act.pre <= c.state:
            c.proposals[act.robot] = (self.index, act.name)
        return Status.RUNNING


class PlanController:
    def __init__(self, case: Case, state: State, plan: tuple[str, ...], use_bt: bool):
        validate_plan(case, state, plan)
        self.plan, self.use_bt = plan, use_bt
        self.models = {a.name: a for a in case.actions}
        self.done: set[int] = set()
        self.state = state
        self.proposals = {}
        self.predecessors = tuple(frozenset(j for j in range(i)
                                            if conflicts(self.models[plan[j]], self.models[name]))
                                  for i, name in enumerate(plan))
        self.robot_steps = {r: [i for i, name in enumerate(plan) if self.models[name].robot == r]
                            for r in range(case.robots)}
        self.trees = {}
        if use_bt:
            for robot, indices in self.robot_steps.items():
                root = py_trees.composites.Sequence(name=f"robot{robot}", memory=True,
                                                   children=[Occurrence(self, i) for i in indices])
                self.trees[robot] = py_trees.trees.BehaviourTree(root)

    def select(self, state: State) -> dict[int, tuple[int, str]]:
        self.state = state
        self.proposals = {}
        if self.use_bt:
            for tree in self.trees.values():
                tree.tick()
        else:
            for robot, indices in self.robot_steps.items():
                index = next((i for i in indices if i not in self.done), None)
                if index is not None:
                    act = self.models[self.plan[index]]
                    if self.predecessors[index] <= self.done and act.pre <= state:
                        self.proposals[robot] = (index, act.name)
        return dict(self.proposals)

    def commit(self, proposals):
        for index, _ in proposals.values():
            if index in self.done:
                raise AssertionError("duplicate occurrence commit")
            self.done.add(index)

    def signature(self):
        return (self.plan, tuple(sorted(self.done)))

    def evidence(self):
        return dict(plan=self.plan, predecessors=[sorted(s) for s in self.predecessors],
                    bt={r: py_trees.display.ascii_tree(t.root) for r, t in self.trees.items()},
                    node_count=sum(len(list(t.root.iterate())) for t in self.trees.values()))


class MRBTPController:
    def __init__(self, case: Case, state: State):
        self.policy = GeneratedPolicy(case, structure_sharing=False, planning_start=state)

    def select(self, state: State):
        return {s.robot: (s.node, s.action) for s in self.policy.select(state) if s.action is not None}

    def commit(self, proposals):
        pass

    def signature(self):
        return ()

    def evidence(self):
        return dict(settings=self.policy.settings, trees=self.policy.trees,
                    expanded=self.policy.expanded,
                    node_count=sum(len(list(self.policy._tree(i).root.iterate()))
                                   for i in range(self.policy.case.robots)),
                    note="no intention sharing; fresh memoryless queries; normalized executor, not original runtime")


def choose_batch(controller, case: Case, state: State):
    original = controller.select(state)
    models = {a.name: a for a in case.actions}
    accepted = {}
    actions = ()
    predicted = state
    reasons = []
    for robot, proposal in sorted(original.items()):
        action = models[proposal[1]]
        current = controller.select(predicted).get(robot)
        if current is None or current[1] != proposal[1]:
            reasons.append(dict(robot=robot, action=action.name, reason="predicted_selection_changed"))
            continue
        if not order_safe(state, actions + (action,)):
            reasons.append(dict(robot=robot, action=action.name, reason="action_interference"))
            continue
        accepted[robot] = proposal
        actions += (action,)
        predicted = action.apply(predicted)
    return original, accepted, actions, reasons


def run_episode(episode: Episode, method: str, solver: FastDownward,
                output: Path, initial: SearchResult | None, max_rounds=60):
    if method not in METHODS:
        raise ValueError(method)
    case, state = episode.case, episode.case.start
    output.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    is_mrbtp = method == METHODS[0]
    def initial_failure(status, seconds):
        return dict(method=method, status=status, final_state=sorted(state), trace=[], generations=[],
                    replans=0, successful_replans=0, rounds=0, actions=0, peak_batch=0,
                    recovery=dict(event_tick=None, first_completion_tick=None, goal_tick=None),
                    costs=dict(initial_planning_seconds=seconds, initial_construction_seconds=0.0,
                               recovery_including_construction_seconds=0.0))

    if is_mrbtp:
        try:
            controller = MRBTPController(case, state)
        except RuntimeError as error:
            if "MRBTP planning budget exceeded" not in str(error):
                raise
            return initial_failure("timeout_unknown", perf_counter() - started)
        planning_seconds = controller.policy.planning_seconds
    else:
        if initial is None:
            raise ValueError("external search result required")
        if initial.status != "solved":
            return initial_failure(initial.status, initial.seconds)
        controller = PlanController(case, state, initial.plan, method == "fd_plan_bt")
        planning_seconds = initial.seconds
    initial_construction = perf_counter() - started
    trace, generations = [], [controller.evidence()]
    seen = set()
    replans = 0
    replan_seconds = 0.0
    recovery_tick = None
    first_post_event_commit = None
    terminal = "round_budget_unknown"
    for tick in range(max_rounds + 1):
        event = None
        if episode.disturbance and episode.disturbance.tick == tick:
            change = episode.disturbance
            before = state
            state = (state - change.delete) | change.add
            witness = witness_from(case, state)
            if witness is None:
                raise AssertionError("recovery fixture became unsolvable")
            event = dict(tick=tick, before=sorted(before), add=sorted(change.add),
                         delete=sorted(change.delete), after=sorted(state), remaining_witness=witness)
            recovery_tick = tick
            seen.clear()
        if case.goal <= state:
            terminal = "goal"
            if event:
                trace.append(dict(tick=tick, kind="external_only", external=event))
            break
        if tick == max_rounds:
            break
        key = (state, controller.signature())
        original, accepted, batch, reasons = choose_batch(controller, case, state)
        repair = None
        if not batch or key in seen:
            if replans >= 3:
                terminal = "recovery_budget_unknown"
                break
            old_evidence = controller.evidence()
            repair_start = perf_counter()
            replans += 1
            if is_mrbtp:
                try:
                    controller = MRBTPController(case, state)
                except RuntimeError as error:
                    if "MRBTP planning budget exceeded" not in str(error):
                        raise
                    terminal = "timeout_unknown"
                    elapsed = perf_counter() - repair_start
                    replan_seconds += elapsed
                    trace.append(dict(tick=tick, kind="planner_stop", external=event,
                                      search=dict(status=terminal, seconds=elapsed), state=sorted(state)))
                    break
            else:
                result = solver.solve(case, state, output / f"replan_{replans}")
                if result.status != "solved":
                    terminal = result.status
                    replan_seconds += perf_counter() - repair_start
                    trace.append(dict(tick=tick, kind="planner_stop", external=event,
                                      search=asdict(result), state=sorted(state)))
                    break
                controller = PlanController(case, state, result.plan, method == "fd_plan_bt")
            elapsed = perf_counter() - repair_start
            replan_seconds += elapsed
            generations.append(controller.evidence())
            repair = dict(reason="no_safe_batch_or_repeated_configuration", seconds=elapsed,
                          old_generation=old_evidence, new_generation=generations[-1])
            seen.clear()
            original, accepted, batch, reasons = choose_batch(controller, case, state)
            if not batch:
                terminal = "stalled_after_replan"
                trace.append(dict(tick=tick, kind="stalled", state=sorted(state), external=event,
                                  repair=repair, proposals=original, reasons=reasons))
                break
        seen.add((state, controller.signature()))
        nxt = batch_successor(state, batch)
        controller.commit(accepted)
        if recovery_tick is not None and first_post_event_commit is None:
            first_post_event_commit = tick + 1
        trace.append(dict(kind="batch", tick=tick, finish_tick=tick + 1, external=event,
                          state=sorted(state), proposed=original, admitted=accepted, reasons=reasons,
                          started=[a.name for a in batch], committed=[a.name for a in batch],
                          next_state=sorted(nxt), repair=repair, intention_queue=[],
                          progress_before=0, progress_after=1))
        state = nxt
    return dict(
        method=method, status=terminal, final_state=sorted(state), trace=trace,
        generations=generations, replans=replans, successful_replans=len(generations) - 1,
        rounds=sum(e["kind"] == "batch" for e in trace),
        actions=sum(len(e.get("committed", ())) for e in trace),
        peak_batch=max((len(e.get("committed", ())) for e in trace), default=0),
        recovery=dict(event_tick=recovery_tick, first_completion_tick=first_post_event_commit,
                      goal_tick=tick if terminal == "goal" and recovery_tick is not None else None),
        costs=dict(initial_planning_seconds=planning_seconds, initial_construction_seconds=initial_construction,
                   recovery_including_construction_seconds=replan_seconds,
                   note="FD initial solve shared for identical-plan control, charged fully to both groups; "
                        "MRBTP construction includes planning; no timing ranking from this smoke pilot"),
    )
