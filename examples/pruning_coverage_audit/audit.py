"""Audit goal-reachability coverage, not arbitrary BT finite-time success.

Let U be a finite atom set, states be all subsets of U, and the team library
be the union of all grounded deterministic positive-precondition STRIPS
libraries, with add(a) disjoint from delete(a). Let D be the union of retained
local dictionary keys after frontier exhaustion. Define W = {s: exists c in D,
c <= s}, and Win as states admitting a finite serial action sequence to goal.

Proof W subseteq Win: Induct on condition generation time. Goal has the empty
suffix. If c already has a valid suffix and delete(a) & c is empty, then
p = pre(a) | (c - add(a)) followed by a establishes c and its suffix reaches
goal. For any e <= p, the suffix for e works from every state satisfying p;
it need not establish p. Stored witnesses already have suffixes even before
processing. The insert-time check cannot justify a candidate by its own
not-yet-inserted entry; equality refers to an older valid witness.

Proof Win subseteq W: Every accepted condition was queued or had been queued
previously. With exact queue dedup, no pop-level pruning and frontier
exhaustion, every retained condition is scanned by every robot. For a valid
transition s --a--> t and c <= t, disjoint effects imply c & delete(a) is empty.
If c & ((pre(a) | add(a)) - delete(a)) is empty, then c & add(a) is empty and
c <= s. Otherwise a is scanned at c and p = pre(a) | (c - add(a)) <= s. Either
p is retained or an earlier retained e <= p covers s. Thus W is predecessor-
closed. Since W contains goal states, backward induction along a successful
forward sequence shows its start is in W. Hence W = Win.

For a start-specific run, reaching an accepted condition satisfied by start
certifies a serial solution. A frontier-exhausted run without such a condition
has no serial solution. A budget cutoff is unknown. All runs below verify
frontier exhaustion before interpreting the closure; the wall-time guard is
not treated as an unsolvability result.

The proof assumes structure_sharing=False and env=None (no extra conflict
pruning). It does not identify output BTs with paper BTs, prove finite-time
success under a particular switching scheduler, cover arbitrary concurrency,
faults, richer state constraints, optimality or submission-code identity.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import hashlib
from itertools import product
import json
from pathlib import Path
from time import perf_counter

from core.btp.base.planning_agent import PlanningAgent
from core.btp.multi_robot_basic import MABTP
from core.envs.gridenv.minigrid.planning_action import PlanningAction

Condition = frozenset[str]


@dataclass(frozen=True)
class Model:
    name: str
    pre: Condition
    add: Condition
    delete: Condition

    def planning_action(self):
        return PlanningAction(self.name, pre=self.pre, add=self.add,
                              del_set=self.delete, cost=1)

    def successor(self, state):
        if not self.pre <= state:
            raise ValueError("unmet precondition")
        return (state | self.add) - self.delete


def subsets(atoms):
    return [frozenset(a for i, a in enumerate(atoms) if mask & (1 << i))
            for mask in range(1 << len(atoms))]


def oracle_winning(models, states, goal):
    """Complete finite forward graph, independent of regression/pruning."""
    predecessors = {s: set() for s in states}
    for state in states:
        for model in models:
            if model.pre <= state:
                predecessors[model.successor(state)].add(state)
    winning = {s for s in states if goal <= s}
    queue = deque(winning)
    while queue:
        for state in predecessors[queue.popleft()]:
            if state not in winning:
                winning.add(state)
                queue.append(state)
    return winning


def current_closure(models, goal, robots):
    lists = [[] for _ in range(max(robots) + 1)]
    for model, robot in zip(models, robots):
        lists[robot].append(model.planning_action())
    planner = MABTP(start=None, env=None, structure_sharing=False,
                    queue_dedup=True, max_time_limit=30.0)
    planner.planning(goal, lists)
    if planner.termination_reason != "frontier_exhausted":
        raise RuntimeError("unknown: planner did not exhaust its frontier")
    retained = set().union(*(set(a.expanded_condition_dict)
                             for a in planner.planned_agent_list))
    return planner, retained


def paper_loop(models, start, goal, *, strict=False):
    """Literal Alg.2/4 set updates; Alg.1 retains ALL relevant regressions.

    Inclusive mode follows the prose's c' subseteq c, including self. Strict
    mode excludes self ONLY in the pruning test, not the start test. These are
    interpretations, not historical submission-code reconstructions. Exact
    queue dedup implements set union. A separate zero-step goal guard is
    supplied explicitly; it does not occur in the printed Alg.2/4.
    """
    if goal <= start:
        return dict(status="solved", trace=[], zero_step_guard=True)
    checker = PlanningAgent([], goal)
    ce = set()
    queued = {goal}
    queue = deque([goal])
    trace = []
    while queue:
        condition = queue.popleft()
        witnesses = sorted((e for e in ce if (e < condition if strict else e <= condition)),
                           key=lambda e: (len(e), sorted(e)))
        event = dict(condition=sorted(condition), ce=[sorted(e) for e in sorted(
            ce, key=lambda e: (len(e), sorted(e)))])
        if witnesses:
            event.update(pruned=True, witness=sorted(witnesses[0]),
                         self_witness=witnesses[0] == condition)
            trace.append(event)
            continue
        new = []
        for model in models:
            if checker.is_consequence(condition, model.planning_action()):
                new.append(model.pre | (condition - model.add))
        event.update(pruned=False, generated=[sorted(p) for p in new])
        trace.append(event)
        if any(p <= start for p in new):
            return dict(status="solved", trace=trace)
        ce.update(new)
        for premise in new:
            if premise not in queued:
                queue.append(premise)
                queued.add(premise)
    return dict(status="unsolvable", trace=trace)


def focused_cases():
    p, q, g = (frozenset({f"{a}(x)"}) for a in ("P", "Q", "G"))
    chain = (Model("Prepare(x)", p, q, frozenset()),
             Model("Finish(x)", q, g, frozenset()))
    states = subsets(("P(x)", "Q(x)", "G(x)"))
    planner, retained = current_closure(chain, g, (0, 0))
    inclusive = paper_loop(chain, p, g)
    strict = paper_loop(chain, p, g, strict=True)
    assert p in oracle_winning(chain, states, g)
    assert any(e <= p for e in retained)
    assert inclusive["status"] == "unsolvable" and strict["status"] == "solved"

    r = frozenset({"Resource(x)"})
    equal = (Model("ConsumeFinish(x)", p | r, g, r),
             Model("KeepFinish(x)", p | r, g, frozenset()))
    agent = PlanningAgent([a.planning_action() for a in equal], g)
    accepted = agent.one_step_expand(g)
    assert [n.action for n in accepted] == [equal[0].name]
    outcomes = [a.successor(p | r) for a in equal]
    assert outcomes[0] != outcomes[1]
    assert all(g <= state for state in outcomes)
    return dict(
        paper_self_pruning=dict(start=sorted(p), goal=sorted(g),
            forward_solution=[a.name for a in chain], paper_inclusive=inclusive,
            paper_strict=strict, current_retained=[sorted(e) for e in sorted(
                retained, key=lambda e: (len(e), sorted(e)))],
            current_expanded=planner.record_expanded_num),
        branch_non_equivalence=dict(
            paper_alg1_actions=[a.name for a in equal],
            current_alg1_actions=[n.action for n in accepted],
            equal_premise=sorted(p | r),
            reachable_goal_preserved=all(g <= state for state in outcomes),
            resource_outcomes=[sorted(state) for state in outcomes]),
    )


def exhaustive_two_atom():
    atoms = ("A(x)", "B(x)")
    states = subsets(atoms)
    specs = [(pre, add, delete) for pre, add, delete in product(states, repeat=3)
             if not add & delete]
    configurations = comparisons = 0
    started = perf_counter()
    for spec1, spec2 in product(specs, repeat=2):
        models = tuple(Model(f"Act{i}(x)", *spec) for i, spec in enumerate((spec1, spec2)))
        for goal in states[1:]:
            truth = oracle_winning(models, states, goal)
            for robots in ((0, 0), (0, 1)):
                _, retained = current_closure(models, goal, robots)
                covered = {s for s in states if any(e <= s for e in retained)}
                if truth != covered:
                    raise AssertionError(dict(models=repr(models), goal=sorted(goal),
                                              robots=robots, truth=repr(truth), cover=repr(covered)))
                configurations += 1
                comparisons += len(states)
    return dict(atoms=2, action_specifications=len(specs), ordered_actions=2,
                robot_assignments=[[0, 0], [0, 1]],
                goals="all 3 nonempty positive goals", starts="all 4 states",
                configurations=configurations, state_coverage_comparisons=comparisons,
                mismatches=0, seconds=perf_counter() - started,
                scope="bounded exhaustive corroboration; not a universal proof or BT FTS test")


def fingerprints():
    root = Path(__file__).resolve().parents[2]
    files = list((root / "core/btp").rglob("*.py"))
    files += list((root / "examples/pruning_coverage_audit").glob("*.py"))
    files += [root / "docs/cys/MRBTP.pdf",
              root / "core/envs/gridenv/minigrid/planning_action.py",
              root / "examples/paper_reproduction/repro/btp_adapter.py"]
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(files)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("output exists; choose a new output path")
    before = fingerprints()
    report = dict(focused=focused_cases(), exhaustive=exhaustive_two_atom(),
                  proof=__doc__, assumptions=["finite grounded positive STRIPS",
                  "deterministic fully observed actions", "add/delete disjoint",
                  "accepted conditions queued or previously queued, then processed",
                  "structure_sharing=False", "env=None", "frontier exhaustion required"],
                  equivalence=dict(
                      paper="Alg.2 p.3 / Alg.4 p.13: pop condition; global CE; CE union Cnew; inclusive subset in prose",
                      current="local insert-time filtering; live dictionary initialized with goal; inclusive subset; no global pop filtering",
                      adapter="local entry snapshot filtering plus global strict-subset pop filtering; not literal paper",
                      structural=False,
                      serial_reachability="current local pruning preserves coverage under assumptions"),
                  claim_decision=dict(
                      retract="previous assertion that has_no_subset necessarily loses solutions",
                      preserve="conditional serial goal-reachability completeness for current independent expansion",
                      clarify="paper CE generation/processing and self-witness semantics",
                      not_established="output-BT FTS equivalence, arbitrary concurrent completion, structure sharing, faults, optimality"),
                  conclusion="not structurally equivalent; current subsumption preserves serial "
                  "goal-reachability coverage under stated assumptions; literal paper inclusive "
                  "generated-CE interpretation self-prunes and needs clarification",
                  source_sha256=before)
    if fingerprints() != before:
        raise RuntimeError("source changed during audit; results not saved")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(dict(status="verified", output=str(args.out),
        focused=report["focused"], exhaustive=report["exhaustive"]), ensure_ascii=False))


if __name__ == "__main__":
    main()
