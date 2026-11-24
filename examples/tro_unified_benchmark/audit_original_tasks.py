"""Recovery-gap audit on archived paper domains, not new task fixtures."""
from __future__ import annotations

import argparse
from collections import Counter, deque
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import random
import re
from time import perf_counter
from typing import Any
import zipfile

from examples.concurrency_discrimination.model import Action, State
from examples.paper_reproduction.repro.domains import build_warehouse, build_vh_action_lists, vh_start_state, make_conflict_fn
from examples.paper_reproduction.repro.data_sources import load_tasks
from examples.paper_reproduction.repro.legacy_runtime import build_runtime
from examples.tro_baseline_pilot.external import FastDownward, validate_plan
from .run import ROOT, default


@dataclass(frozen=True)
class Domain:
    name: str
    actions: tuple[Action, ...]
    start: State
    goal: State
    robots: int


def signature(action: Action) -> tuple[State, State, State]:
    pattern = rf"(?<=[(,])agent-{action.robot}(?=[,)])"
    return tuple(frozenset(re.sub(pattern, "@executor", f) for f in facts)
                 for facts in (action.pre, action.add, action.delete))


def instances():
    acts, start, goal = build_warehouse(num_agent=4, alpha=0.5, rng=random.Random(900))
    yield "warehouse_n4_p05_seed900", acts, start, goal, None, dict(
        source="repro.exp_fig4._cell(4,0.5,0)", allocation_seed=900, num_rooms=4,
        target_rooms=[3, 2, 1, 0], capability_probability=0.5)
    for level, identifier in (("half", 1), ("homo", 2)):
        task = next(t for t in load_tasks(level) if t["id"] == identifier)
        acts = build_vh_action_lists(task["objects"], task["action_space"])
        yield f"vh_{level}_{identifier}", acts, vh_start_state(task), frozenset(task["goal"]), make_conflict_fn(len(acts)), dict(
            source=f"examples/paper_reproduction/data/tasks/vh_{level}_25.json", task=task,
            subtree_mode="atomic-only configuration; archived macros not added")


def convert(name, lists, start, goal):
    actions = tuple(Action(a.name, robot, a.pre, a.add, a.del_set)
                    for robot, group in enumerate(lists) for a in group)
    assert len({a.name for a in actions}) == len(actions)
    assert not any(a.add & a.delete for a in actions)
    return Domain(name, actions, start, goal, len(lists))


def occurrence_search(domain: Domain, state: State, plan: tuple[str, ...], prefix: int,
                      failed: int, *, ordered: bool, max_states: int = 50000):
    """Exhaustive remaining-occurrence rebinding with or without conservative DAG edges."""
    models = {a.name: a for a in domain.actions}
    sigs = [signature(models[n]) for n in plan]
    candidates = [[a for a in domain.actions if a.robot != failed and signature(a) == sig]
                  for sig in sigs]
    edges = [{j for j, (p, add, delete) in enumerate(sigs[:i])
              if add & pre or delete & (pre | effect) or removed & (p | add)}
             for i, (pre, effect, removed) in enumerate(sigs)]
    initial = state, (1 << prefix) - 1
    queue = deque([initial])
    parents = {initial: None}
    ticks = perf_counter()
    while queue:
        current, done = key = queue.popleft()
        if domain.goal <= current:
            trace = []
            while parents[key] is not None:
                key, index, name = parents[key]
                trace.append(dict(occurrence=index, action=name))
            trace.reverse()
            validate_plan(domain, state, tuple(e["action"] for e in trace))
            return dict(status="solved", trace=trace, states=len(parents), seconds=perf_counter()-ticks)
        for index in range(prefix, len(plan)):
            if done & (1 << index) or (ordered and any(not done & (1 << p) for p in edges[index])):
                continue
            for action in candidates[index]:
                if not action.pre <= current:
                    continue
                target = action.apply(current), done | (1 << index)
                if target not in parents:
                    if len(parents) >= max_states:
                        return dict(status="state_budget_unknown", states=len(parents), seconds=perf_counter()-ticks)
                    parents[target] = (key, index, action.name)
                    queue.append(target)
    return dict(status="unreachable", trace=[], states=len(parents), seconds=perf_counter()-ticks,
                proof="complete finite state/remaining-occurrence exploration")


class Oracle:
    def __init__(self, solver, folder):
        self.solver, self.folder = solver, folder
        self.cache = {}

    def query(self, domain, state, actions):
        key = (domain.name, state, tuple(a.name for a in actions))
        if key not in self.cache:
            restricted = replace(domain, actions=tuple(actions))
            result = self.solver.solve(restricted, state, self.folder / f"call_{len(self.cache):04d}")
            if result.status == "error":
                raise RuntimeError(f"oracle failed: {result.directory}")
            self.cache[key] = asdict(result)
        return deepcopy(self.cache[key])


def paths_at_state(domain, state, failed, plan, oracle):
    models = {a.name: a for a in domain.actions}
    signatures = {signature(models[name]) for name in plan}
    survivors = tuple(a for a in domain.actions if a.robot != failed)
    equivalent = tuple(a for a in survivors if signature(a) in signatures)
    closure = oracle.query(domain, state, equivalent)
    full = oracle.query(domain, state, survivors)
    if full["status"] == "solved":
        validate_plan(replace(domain, actions=survivors), state, tuple(full["plan"]))
    if closure["status"] == "solved":
        assert full["status"] != "unreachable"
    gap = closure["status"] == "unreachable" and full["status"] == "solved"
    return dict(equivalent_action_closure=closure, full_domain=full,
                closure_action_count=len(equivalent), surviving_action_count=len(survivors),
                requires_new_action_signature=gap,
                outside_initial_plan_signatures=[name for name in full["plan"] if signature(models[name]) not in signatures])


def snapshot(runtime):
    env = runtime.env
    agents = []
    for agent in env.agents:
        agents.append(dict(id=agent.id, is_fail=agent.is_fail, act_cur_step=agent.act_cur_step,
                           last_action=agent.last_action.name if agent.last_action else None,
                           action=agent.action.name if agent.action else None,
                           current_task=agent.current_task, last_accept_task=agent.last_accept_task,
                           predict_condition=agent.predict_condition, bt_success=agent.bt_success))
    nodes = []
    for robot, tree in enumerate(runtime.bt_list):
        stack = [("root", tree.root)]
        while stack:
            path, node = stack.pop()
            children = list(getattr(node, "children", ()))
            current = getattr(node, "current_child", None)
            nodes.append(dict(robot=robot, path=path, name=node.name, status=node.status.name,
                              current_child=children.index(current) if current in children else None,
                              act_cur_step=getattr(node, "act_cur_step", None),
                              is_finish=getattr(node, "is_finish", None)))
            stack.extend((f"{path}/{i}", child) for i, child in enumerate(children))
            subtree = getattr(node, "subtree", None)
            if subtree is not None and hasattr(subtree, "root"):
                stack.append((f"{path}/subtree", subtree.root))
    return deepcopy(dict(state=sorted(env.state), step_count=env.step_count, agents=agents, nodes=nodes,
                queue=[a.id for a in env.blackboard["task_agents_queue"]],
                predicted=env.blackboard["predict_condition"], rng_state=env.rng.getstate()))


def replay_checkpoint(runtime, domain, conflict_fn, ticks):
    restored = build_runtime(runtime.action_lists, runtime.start, runtime.goal, conflict_fn=conflict_fn,
                             atom_is=False, comp_is=False, cost_aware=False, action_fail_p=None, seed=0,
                             btml_list_override=deepcopy(runtime.plan_result.btml_list),
                             plan_result_override=runtime.plan_result)
    for _ in range(ticks):
        checked_step(restored, domain)
    assert snapshot(restored) == snapshot(runtime), "deterministic prefix replay did not restore BT progress"
    return restored


def checked_step(runtime, domain):
    """Observe the original per-agent tick order; do not replace action execution."""
    env = runtime.env
    state = frozenset(env.state)
    transitions = []
    originals = []
    for agent in env.agents:
        original = agent.step
        originals.append((agent, original))

        def observed(*args, _agent=agent, _original=original, **kwargs):
            before = frozenset(env.state)
            result = _original(*args, **kwargs)
            after = frozenset(env.state)
            if before != after:
                witnesses = [a for a in domain.actions if a.robot == _agent.id and a.pre <= before
                             and a.apply(before) == after]
                assert result is not None and result.name in {a.name for a in witnesses}, "actual selected action does not explain runtime transition"
                transitions.append(dict(robot=_agent.id, before=sorted(before), after=sorted(after),
                                        action=result.name,
                                        all_matching_actions=[a.name for a in witnesses]))
            return result

        agent.step = observed
    try:
        env.step()
    finally:
        for agent, _ in originals:
            del agent.step
    replayed = state
    lookup = {a.name: a for a in domain.actions}
    for event in transitions:
        assert replayed == frozenset(event["before"])
        replayed = lookup[event["action"]].apply(replayed)
        assert replayed == frozenset(event["after"])
    assert replayed == frozenset(env.state)
    return transitions


def continue_native(runtime, domain, failed, horizon=500):
    runtime.env.agents[failed].is_fail = True
    original_failed_state = dict(last_action=runtime.env.agents[failed].last_action.name
                                 if runtime.env.agents[failed].last_action else None,
                                 progress=runtime.env.agents[failed].act_cur_step)
    transitions = []
    for elapsed in range(horizon):
        if domain.goal <= runtime.env.state:
            return dict(status="goal", success=True, elapsed_ticks=elapsed, transitions=transitions,
                        final_state=sorted(runtime.env.state), failed_progress=original_failed_state,
                        replans=0)
        events = checked_step(runtime, domain)
        assert all(e["robot"] != failed for e in events)
        transitions.extend(dict(tick=elapsed, **e) for e in events)
    success = domain.goal <= runtime.env.state
    return dict(status="goal" if success else "horizon_unknown", success=success, elapsed_ticks=horizon,
                transitions=transitions, final_state=sorted(runtime.env.state),
                failed_progress=original_failed_state, replans=0)


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=default, ensure_ascii=False))


def sources():
    files = set((ROOT / "core").rglob("*.py"))
    files.update((ROOT / "examples/paper_reproduction/repro").rglob("*.py"))
    files.update((ROOT / "examples/tro_unified_benchmark").glob("*.py"))
    files.add(ROOT / "examples/tro_baseline_pilot/external.py")
    files.add(ROOT / "examples/concurrency_discrimination/model.py")
    files.update((ROOT / "examples/paper_reproduction/data/tasks").glob("vh_*_25.json"))
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error("output already exists")
    if os.environ.get("PYTHONHASHSEED") != "0":
        parser.error("this audit requires PYTHONHASHSEED=0")
    solver = FastDownward(timeout=5)
    if solver.version != "release-24.06" or solver.dirty:
        raise RuntimeError("requires clean FD release-24.06")
    frozen = sources()
    args.out_dir.mkdir(parents=True)
    write(args.out_dir / "manifest.json", dict(schema_version=1, source_hashes=frozen,
          hashseed=0, fd=dict(commit=solver.commit, binary_sha256=solver.binary_sha256),
          protocol=dict(fault="one permanent exit at observed boundary; no completed effect rollback, no fabricated drop or release",
                        fd_prefix="sequential original-action plan completion boundaries; zero in-flight actions",
                        native="original atomic MRBTP no-IS runtime step boundaries; reuse preplanned BTML and replay identical nominal prefix to restore generator-backed BT progress; verify independent complete node/task snapshots; no reset/no planning after fault",
                        oracle="shared real state; existential sequential reachability, not wall-clock or commitment latency; failed actions removed",
                        closure="all initial plan signatures with arbitrary reordering AND unlimited repetition; stronger than remaining occurrences",
                        timing="audit/search expenses only; not offline-generation budget curve or fair controller timing",
                        budgets=dict(fd_call_seconds=5, mr_search_seconds=20, mr_expansions=20000,
                                     normal_ticks=100, recovery_ticks=500, occurrence_states=50000))))
    with zipfile.ZipFile(args.out_dir / "sources.zip", "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in frozen:
            archive.write(ROOT / path, path)
    oracle = Oracle(solver, args.out_dir / "oracle")
    results = []
    for name, lists, start, goal, conflict_fn, provenance in instances():
        print(f"Preparing {name}", flush=True)
        folder = args.out_dir / name
        folder.mkdir()
        domain = convert(name, lists, start, goal)
        write(folder / "domain.json", dict(domain=asdict(domain), provenance=provenance,
              durations={a.name:a.duration for group in lists for a in group}))
        initial = oracle.query(domain, start, domain.actions)
        if initial["status"] != "solved":
            results.append(dict(task=name, status="initial_plan_unknown", initial=initial))
            continue
        plan = tuple(initial["plan"])
        models = {a.name:a for a in domain.actions}
        rows, state = [], start
        for index in range(len(plan)):
            for failed in range(domain.robots):
                outcome = paths_at_state(domain, state, failed, plan, oracle)
                ordered = occurrence_search(domain, state, plan, index, failed, ordered=True)
                reordered = occurrence_search(domain, state, plan, index, failed, ordered=False)
                row = dict(family="fd_prefix", prefix=list(plan[:index]), prefix_length=index,
                           state=sorted(state), failed=failed, dag=ordered, reorder=reordered, **outcome)
                rows.append(row)
            state = models[plan[index]].apply(state)
            print(f"{name}: FD boundary {index+1}/{len(plan)}", flush=True)
        assert goal <= state
        write(folder / "fd_prefix_audit.json", dict(initial_plan=initial, rows=rows))
        print(f"{name}: building paper MRBTP once", flush=True)
        started = perf_counter()
        runtime = build_runtime(lists, start, goal, conflict_fn=conflict_fn, atom_is=False, comp_is=False,
                                cost_aware=False, action_fail_p=None, seed=0, max_time=20, max_expansions=20000)
        planning = dict(seconds=perf_counter()-started, solved=runtime.plan_result.solved,
                        timed_out=runtime.plan_result.timed_out, expanded=runtime.plan_result.expanded_num,
                        nodes=sum(len(list(t.root.iterate())) for t in runtime.bt_list))
        native_rows, normal_events, normal_snapshots = [], [], []
        if planning["solved"] and not planning["timed_out"]:
            for tick in range(101):
                if goal <= runtime.env.state:
                    break
                if tick == 0 or (normal_events and normal_events[-1]["events"]):
                    frozen_snapshot = snapshot(runtime)
                    normal_snapshots.append(dict(tick=tick, snapshot=frozen_snapshot))
                    for failed in range(domain.robots):
                        outcome = paths_at_state(domain, frozenset(runtime.env.state), failed, plan, oracle)
                        clone = replay_checkpoint(runtime, domain, conflict_fn, tick)
                        assert snapshot(clone) == frozen_snapshot
                        assert all(a.env is clone.env for a in clone.env.agents)
                        native = continue_native(clone, domain, failed)
                        assert snapshot(runtime) == frozen_snapshot, "fault rollout mutated nominal runtime"
                        row = dict(family="native_mr_prefix", nominal_tick=tick,
                                   state=sorted(runtime.env.state), failed=failed,
                                   original_mr=native, **outcome)
                        native_rows.append(row)
                    print(f"{name}: native boundary {tick}", flush=True)
                if tick == 100:
                    break
                normal_events.append(dict(tick=tick, events=checked_step(runtime, domain)))
        write(folder / "native_audit.json", dict(planning=planning, snapshots=normal_snapshots,
              normal_events=normal_events, normal_success=goal <= runtime.env.state, rows=native_rows))
        all_rows = rows + native_rows
        result = dict(task=name, actions=len(domain.actions), initial_plan=plan, planning=planning,
                      fd_boundaries=len(rows), native_boundaries=len(native_rows),
                      fd_dag_status=dict(Counter(r["dag"]["status"] for r in rows)),
                      fd_reorder_status=dict(Counter(r["reorder"]["status"] for r in rows)),
                      closure_status=dict(Counter(r["equivalent_action_closure"]["status"] for r in all_rows)),
                      full_status=dict(Counter(r["full_domain"]["status"] for r in all_rows)),
                      native_mr_status=dict(Counter(r["original_mr"]["status"] for r in native_rows)),
                      native_normal_success=goal <= runtime.env.state,
                      different_signature_witnesses=[r for r in all_rows if r["requires_new_action_signature"]],
                      occurrence_failure_but_template_reuse_suffices=[r for r in rows
                        if r["reorder"]["status"] == "unreachable" and r["equivalent_action_closure"]["status"] == "solved"])
        results.append(result)
        print(json.dumps({k:v for k,v in result.items() if k not in ("different_signature_witnesses", "occurrence_failure_but_template_reuse_suffices")}, default=default), flush=True)
    assert sources() == frozen, "sources changed during audit"
    summary = dict(schema_version=1, tasks=results, oracle_calls=len(oracle.cache), sources_unchanged=True,
                   selective_generation_started=False,
                   strong_gap_count=sum(len(r.get("different_signature_witnesses", [])) for r in results),
                   scope="three existing paper task models and specified normal prefixes, not all tasks or all reachable states; no Unity or physical validation")
    write(args.out_dir / "summary.json", summary)
    print(json.dumps(dict(summary=str(args.out_dir / "summary.json"), strong_gap_count=summary["strong_gap_count"])), flush=True)


if __name__ == "__main__":
    main()
