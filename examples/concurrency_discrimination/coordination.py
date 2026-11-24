"""Bounded exact reference: audit a serial policy, then certify batch progress."""
from __future__ import annotations

from collections import deque
from dataclasses import asdict
from itertools import combinations
from time import perf_counter

from .bt import GeneratedPolicy
from .model import Action, Case, State, batch_successor, order_safe

METHODS = ("snapshot", "serial", "same_node", "same_action", "read_write", "bt_read_guard", "rank_shield")


class BudgetExceeded(RuntimeError):
    pass


def reachable_graph(case: Case, max_states: int = 4096) -> dict[State, tuple[tuple[Action, State], ...]]:
    if max_states < 1:
        raise ValueError("max_states must be positive")
    graph = {}
    frontier = deque([case.start])
    seen = {case.start}
    while frontier:
        state = frontier.popleft()
        edges = []
        for action in case.actions:
            if action.pre <= state:
                successor = action.apply(state)
                edges.append((action, successor))
                if successor not in seen:
                    if len(seen) >= max_states:
                        raise BudgetExceeded("state limit: unknown, not unreachable")
                    seen.add(successor)
                    frontier.append(successor)
        graph[state] = tuple(edges)
    return graph


def shortest_witness(case: Case, graph: dict, start: State) -> tuple[str, ...] | None:
    parents = {start: None}
    queue = deque([start])
    while queue:
        state = queue.popleft()
        if case.goal <= state:
            plan = []
            while parents[state] is not None:
                state, act = parents[state]
                plan.append(act.name)
            return tuple(reversed(plan))
        for action, nxt in graph[state]:
            if nxt not in parents:
                parents[nxt] = (state, action)
                queue.append(nxt)
    return None


def ordered_candidates(policy: GeneratedPolicy, state: State,
                       priority: tuple[int, ...]) -> tuple[Action, ...]:
    if sorted(priority) != list(range(policy.case.robots)):
        raise ValueError("priority must be a permutation of robot IDs")
    selected = policy.select(state)
    return tuple(policy.models[selected[r].action] for r in priority
                 if selected[r].action is not None)


def choose_local(policy: GeneratedPolicy, state: State, method: str,
                 priority: tuple[int, ...]) -> tuple[tuple[Action, ...], list[dict]]:
    if method not in METHODS or method == "rank_shield":
        raise ValueError("local method cannot use the exact rank oracle")
    candidates = ordered_candidates(policy, state, priority)
    reasons: list[dict] = []
    if method == "serial":
        return candidates[:1], reasons
    if method == "snapshot":
        return candidates, reasons
    selected = policy.select(state)
    accepted: tuple[Action, ...] = ()
    predicted = state
    for action in candidates:
        trial = accepted + (action,)
        if method in {"read_write", "bt_read_guard"}:
            if any(action.delete & (other.pre | other.add)
                   or other.delete & (action.pre | action.add) for other in accepted):
                reasons.append(dict(action=action.name, reason="read_write_conflict"))
                continue
        elif not order_safe(state, trial):
            reasons.append(dict(action=action.name, reason="not_order_safe"))
            continue
        if method in {"same_node", "same_action"}:
            initial = selected[action.robot]
            after = policy.select(predicted)[action.robot]
            same = after.action == initial.action
            if method == "same_node":
                same = same and after.node == initial.node
            reasons.append(dict(action=action.name, predicted_state=sorted(predicted),
                                original_node=initial.node, predicted_node=after.node,
                                predicted_action=after.action, accepted=same,
                                reason="selection_check"))
            if not same:
                continue
        elif method == "bt_read_guard":
            protected = {literal for other in trial
                         for _, literal, _ in selected[other.robot].conditions}
            changed = set().union(*(other.apply(state) ^ state for other in trial))
            if len(trial) > 1 and protected & changed:
                reasons.append(dict(action=action.name, reason="bt_read_changed",
                                    changed_reads=sorted(protected & changed)))
                continue
        accepted = trial
        predicted = action.apply(predicted)
    return accepted, reasons


class Reference:
    def __init__(self, policy: GeneratedPolicy, max_states: int = 4096,
                 priority: tuple[int, ...] | None = None):
        self.policy = policy
        self.case = policy.case
        self.priority = tuple(range(self.case.robots)) if priority is None else priority
        if sorted(self.priority) != list(range(self.case.robots)):
            raise ValueError("priority must be a permutation of robot IDs")
        if self.case.robots > 6:
            raise BudgetExceeded("exact permutation reference supports at most six robots")
        start = perf_counter()
        self.graph = reachable_graph(self.case, max_states)
        self.ranks: dict[State, int | None] = {}
        self.serial_next: dict[State, State | None] = {}
        self.decisions = 0
        self.subsets_checked = 0
        for state in self.graph:
            if self.case.goal <= state:
                self.ranks[state] = 0
                self.serial_next[state] = None
            else:
                candidates = self.candidates(state)
                self.serial_next[state] = candidates[0].apply(state) if candidates else None
        for state in self.graph:
            self._rank(state)
        self.precompute_seconds = perf_counter() - start

    def candidates(self, state: State) -> tuple[Action, ...]:
        return ordered_candidates(self.policy, state, self.priority)

    def _rank(self, state: State) -> None:
        path = []
        seen = set()
        current = state
        while current is not None and current not in self.ranks and current not in seen:
            seen.add(current)
            path.append(current)
            current = self.serial_next[current]
        rank = self.ranks.get(current)
        for item in reversed(path):
            rank = None if rank is None else rank + 1
            self.ranks[item] = rank

    def choose(self, state: State, method: str) -> tuple[tuple[Action, ...], list[dict]]:
        if method not in METHODS:
            raise ValueError(f"unknown method: {method}")
        self.decisions += 1
        candidates = self.candidates(state)
        reasons: list[dict] = []
        if method == "serial":
            return candidates[:1], reasons
        if method == "snapshot":
            return candidates, reasons
        if method == "rank_shield":
            rank = self.ranks.get(state)
            if rank is None:
                return (), [dict(reason="outside_certified_serial_basin")]
            for size in range(len(candidates), 0, -1):
                for subset in combinations(candidates, size):
                    self.subsets_checked += 1
                    if not order_safe(state, subset):
                        reasons.append(dict(batch=[a.name for a in subset], reason="not_order_safe"))
                        continue
                    successor = batch_successor(state, subset)
                    nxt_rank = self.ranks.get(successor)
                    if nxt_rank is not None and nxt_rank < rank:
                        reasons.append(dict(batch=[a.name for a in subset], reason="certified_descent",
                                            before_rank=rank, after_rank=nxt_rank))
                        return subset, reasons
                    reasons.append(dict(batch=[a.name for a in subset], reason="no_rank_descent",
                                        before_rank=rank, after_rank=nxt_rank))
            return (), reasons
        return choose_local(self.policy, state, method, self.priority)

    def run(self, method: str, start: State | None = None, max_rounds: int = 100) -> dict:
        state = self.case.start if start is None else start
        seen: dict[State, int] = {}
        trace = []
        terminal = "budget_unknown"
        cycle = None
        for tick in range(max_rounds + 1):
            if self.case.goal <= state:
                terminal = "goal"
                break
            if state in seen:
                terminal = "repeated_configuration"
                cycle = dict(first=seen[state], repeated=tick, period=tick - seen[state],
                             state=sorted(state), controller="stateless memory=False fresh tick",
                             running=[], intention_queue=[])
                break
            if tick == max_rounds:
                break
            seen[state] = tick
            batch, reasons = self.choose(state, method)
            try:
                successor = batch_successor(state, batch) if batch else state
            except ValueError:
                terminal = "invalid_batch"
                break
            if self.case.goal <= successor:
                recoverable = True
            else:
                recoverable = (shortest_witness(self.case, self.graph, successor) is not None
                               if successor in self.graph else None)
            trace.append(dict(
                tick=tick, state=sorted(state), selected=[asdict(s) for s in self.policy.select(state)],
                intention_queue=[], running_before=[], batch=[a.name for a in batch],
                started=[dict(action=a.name, robot=a.robot, progress=0) for a in batch],
                committed=[dict(action=a.name, robot=a.robot, progress=1) for a in batch],
                finish_tick=tick + 1, running_after=[], next_state=sorted(successor),
                rank_before=self.ranks.get(state), rank_after=self.ranks.get(successor),
                goal_reachable_after=recoverable, decisions=reasons,
            ))
            state = successor
        return dict(method=method, priority=self.priority, max_rounds=max_rounds,
                    start=sorted(self.case.start if start is None else start),
                    status=terminal, final_state=sorted(state), rounds=len(trace),
                    actions=sum(len(e["batch"]) for e in trace),
                    peak_batch=max((len(e["batch"]) for e in trace), default=0),
                    cycle=cycle, trace=trace)

    def audit(self) -> dict:
        counts = {m: dict(goal=0, repeated_configuration=0, invalid_batch=0, budget_unknown=0)
                  for m in METHODS}
        violations = []
        extra_node = extra_action = certified_edges = 0
        for state, rank in self.ranks.items():
            if rank is None:
                continue
            for method in METHODS:
                result = self.run(method, state, max_rounds=len(self.graph) + 1)
                counts[method][result["status"]] += 1
                if method == "rank_shield" and result["status"] != "goal":
                    violations.append(dict(state=sorted(state), status=result["status"]))
            if rank == 0:
                continue
            new, _ = self.choose(state, "rank_shield")
            node, _ = self.choose(state, "same_node")
            action, _ = self.choose(state, "same_action")
            extra_node += len(new) > len(node)
            extra_action += len(new) > len(action)
            candidates = self.candidates(state)
            for size in range(1, len(candidates) + 1):
                for subset in combinations(candidates, size):
                    if order_safe(state, subset):
                        after = self.ranks.get(batch_successor(state, subset))
                        if after is not None and after < rank:
                            certified_edges += 1
        if violations:
            raise AssertionError(violations)
        return dict(reachable_states=len(self.graph), certified_states=sum(r is not None for r in self.ranks.values()),
                    status_counts=counts, additional_batch_states_vs_node=extra_node,
                    additional_batch_states_vs_action=extra_action,
                    all_descent_edges=certified_edges, violations=violations)
