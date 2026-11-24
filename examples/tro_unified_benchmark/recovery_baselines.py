"""Generic offline regression and plan-library controls; no new MRBTP algorithm."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from itertools import product
from time import perf_counter
from typing import Any

import py_trees
from py_trees.common import Status

from core.behavior_tree.behavior_tree import BehaviorTree
from .audit_original_tasks import Domain, signature
from .controllers import Agent, Context, ProposalAction, ProposalCondition


@dataclass(frozen=True)
class Rule:
    guard: frozenset[str]
    action: str
    target: frozenset[str]
    rank: int


class Guard(py_trees.behaviour.Behaviour):
    def __init__(self, owner, facts):
        super().__init__("real_guard")
        self.owner, self.facts = owner, facts

    def update(self):
        return Status.SUCCESS if self.facts <= self.owner.state else Status.FAILURE


class Dispatch(py_trees.behaviour.Behaviour):
    def __init__(self, owner, rule):
        super().__init__(rule.action)
        self.owner, self.rule = owner, rule

    def update(self):
        if self.owner.selected is not None:
            raise AssertionError("more than one serialized action")
        self.owner.selected = self.rule
        return Status.RUNNING


class GuardedBT:
    def __init__(self, domain: Domain, rules: list[Rule], failed: int):
        self.domain, self.failed = domain, failed
        self.rules = sorted(set(rules), key=lambda r: (r.rank, r.action, tuple(sorted(r.guard)), tuple(sorted(r.target))))
        self.state, self.selected = domain.start, None
        self.root = py_trees.composites.Selector("goal_or_repair", memory=False)
        self.root.add_child(Guard(self, domain.goal))
        for rule in self.rules:
            branch = py_trees.composites.Sequence("guard_then_action", memory=False)
            branch.add_children([Guard(self, rule.guard), Dispatch(self, rule)])
            self.root.add_child(branch)
        self.tree = py_trees.trees.BehaviourTree(self.root)
        self.node_count = 2 + 3 * len(self.rules)
        self.guard_literal_count = sum(len(r.guard) for r in self.rules)
        self.models = {a.name: a for a in domain.actions}
        for rule in self.rules:
            action = self.models[rule.action]
            assert action.robot != failed and action.pre <= rule.guard
            assert not action.delete & rule.target
            assert rule.target <= (rule.guard - action.delete) | action.add

    def reset(self):
        self.root.stop(Status.INVALID)

    def propose(self, state):
        self.state, self.selected = state, None
        self.tree.tick()
        return self.selected.action if self.selected is not None else None

    def evidence(self):
        return dict(nodes=self.node_count, rules=len(self.rules), guard_literals=self.guard_literal_count,
                    failed=self.failed, ordering="increasing goal-distance rank, then deterministic action/guard order")


def regression_bt(domain, failed, expansion_limit, seconds_limit=5.0):
    begin = perf_counter()
    survivors = [a for a in domain.actions if a.robot != failed]
    depths = {domain.goal: 0}
    queue = deque([domain.goal])
    rules, expanded = [], 0
    reason = "exhausted"
    while queue:
        if expanded >= expansion_limit or perf_counter()-begin >= seconds_limit:
            reason = "condition_limit" if expanded >= expansion_limit else "time_limit"
            break
        target = queue.popleft()
        expanded += 1
        for action in survivors:
            if not action.add & target or action.delete & target:
                continue
            guard = action.pre | (target - action.add)
            if guard == target:
                continue
            rules.append(Rule(guard, action.name, target, depths[target]+1))
            if guard not in depths:
                depths[guard] = depths[target]+1
                queue.append(guard)
    graph_seconds = perf_counter()-begin
    start = perf_counter()
    controller = GuardedBT(domain, rules, failed)
    construction_seconds = perf_counter()-start
    return controller, dict(kind="bounded_conjunctive_precondition_regression_BT",
                            stop_reason=reason, expanded_conditions=expanded, discovered_conditions=len(depths),
                            frontier_conditions=len(queue), expansion_limit=expansion_limit,
                            search_seconds=graph_seconds, construction_seconds=construction_seconds,
                            total_seconds=graph_seconds+construction_seconds, **controller.evidence())


def suffix_rules(domain, plan):
    models = {a.name:a for a in domain.actions}
    target = domain.goal
    rules = []
    for rank, name in enumerate(reversed(plan), 1):
        action = models[name]
        if action.delete & target:
            break
        guard = action.pre | (target - action.add)
        rules.append(Rule(guard, name, target, rank))
        target = guard
    return rules


def subsequence_rules(domain, plan):
    models = {a.name:a for a in domain.actions}
    targets = {domain.goal: 0}
    rules = []
    for name in reversed(plan):
        action = models[name]
        for target, rank in list(targets.items()):
            if action.delete & target or not action.add & target:
                continue
            guard = action.pre | (target - action.add)
            rules.append(Rule(guard, name, target, rank+1))
            targets[guard] = min(targets.get(guard, rank+1), rank+1)
    return rules


def library_bt(domain, failed, plans, allow_skips=False):
    begin = perf_counter()
    models = {a.name:a for a in domain.actions}
    by_role = {}
    for action in domain.actions:
        if action.robot != failed:
            by_role.setdefault((signature(action), action.robot), []).append(action.name)
    variants = set()
    for plan in plans:
        local_roles = {models[name].robot for name in plan
                       if any("@executor" in f for group in signature(models[name]) for f in group)}
        keys = [("role", models[name].robot) if models[name].robot in local_roles else ("occurrence", i)
                for i,name in enumerate(plan)]
        options = {}
        for key, name in zip(keys, plan):
            capable = {a.robot for a in domain.actions if a.robot != failed and signature(a) == signature(models[name])}
            options[key] = options.get(key, capable) & capable
        ordered_keys = sorted(options)
        for assignment in product(*(sorted(options[k]) for k in ordered_keys)):
            mapping = dict(zip(ordered_keys, assignment))
            choices = [by_role.get((signature(models[name]), mapping[key]), []) for key,name in zip(keys,plan)]
            if all(choices):
                variants.update(product(*choices))
    compiler = subsequence_rules if allow_skips else suffix_rules
    rules = [r for plan in sorted(variants) for r in compiler(domain, plan)]
    policy_seconds = perf_counter()-begin
    start = perf_counter()
    controller = GuardedBT(domain, rules, failed)
    return controller, dict(kind="offline_plan_library_with_executor_rebinding_and_regressed_suffix_guards",
                            input_plans=len(plans), rebound_plans=len(variants), subsequence_closure=allow_skips,
                            stored_action_occurrences=sum(map(len, variants)),
                            compile_seconds=policy_seconds+perf_counter()-start, **controller.evidence())


class OriginalTree:
    def __init__(self, domain, btml, failed):
        self.domain, self.failed = domain, failed
        literals = domain.start | domain.goal
        for action in domain.actions:
            literals |= action.pre | action.add | action.delete
        library = {
            "Action": {a.name.split("(")[0]: type(a.name.split("(")[0], (ProposalAction,), {}) for a in domain.actions},
            "Condition": {f.split("(")[0]: type(f.split("(")[0], (ProposalCondition,), {}) for f in literals},
        }
        self.trees = [BehaviorTree(btml=b, behavior_lib=library) for b in btml]
        self.node_count = sum(len(list(t.root.iterate())) for t in self.trees)

    def reset(self):
        for tree in self.trees:
            tree.root.stop(Status.INVALID)

    def propose(self, state):
        for robot, tree in enumerate(self.trees):
            if robot == self.failed:
                continue
            context = Context(state, state)
            tree.bind_agent(Agent(context))
            tree.tick(verbose=False)
            if context.selected is not None:
                return context.selected
        return None


def execute(domain, controller, state, failed, durations, max_actions=100):
    begin = perf_counter()
    controller.reset()
    original = state
    models = {a.name:a for a in domain.actions}
    events, seen, ticks = [], set(), 0
    reason = "action_budget_unknown"
    for _ in range(max_actions+1):
        if domain.goal <= state:
            reason = "goal"
            break
        if len(events) == max_actions:
            break
        if state in seen:
            reason = "cycle_in_memoryless_policy"
            break
        seen.add(state)
        name = controller.propose(state)
        if name is None:
            reason = "no_policy_entry"
            break
        action = models[name]
        if action.robot == failed or not action.pre <= state:
            raise AssertionError("illegal controller action")
        after = action.apply(state)
        events.append(dict(action=name, before=sorted(state), after=sorted(after),
                           duration=durations[name], rank=getattr(getattr(controller, "selected", None), "rank", None)))
        ticks += durations[name]
        state = after
    elapsed = perf_counter()-begin
    replayed = original
    ranks = []
    for event in events:
        action = models[event["action"]]
        assert action.robot != failed and action.pre <= replayed
        assert sorted(replayed) == event["before"]
        replayed = action.apply(replayed)
        assert sorted(replayed) == event["after"]
        if event["rank"] is not None:
            ranks.append(event["rank"])
    if ranks:
        assert all(b < a for a,b in zip(ranks, ranks[1:])), "goal-distance did not decrease"
    assert replayed == state
    return dict(success=domain.goal <= state, terminal=reason, events=events, actions=len(events),
                serial_duration=ticks, execution_seconds=elapsed, final_state=sorted(state),
                online_task_planner_calls=0, replay_verified=True)
