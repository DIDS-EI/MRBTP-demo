"""Derived instance features used to measure coverage (instance space).

h*            optimal sequential plan length (exact when BFS finishes)
T_inf         critical path of the deordered witness (unbounded robots)
pi            h / T_inf, average available parallelism
n_cover       robots needed to hold every label of a plan (greedy set cover)
handoffs      causal links of the witness whose labels share no holder
k_min         smallest number of holders of a witness label
threats       ordered label pairs (a, b) with del(a) & pre(b) among relevant labels
omega         treewidth upper bound of the robot interaction graph (MA-STRIPS)
dead_end      share of reachable relevant states with no path to the goal
"""
from __future__ import annotations

import re
from typing import Optional

from examples.concurrency_discrimination.model import Case
from .generator import Task
from .search import Space, fd_optimal

LOCAL_KINDS = ("nav", "res")
_NAME = re.compile(r"Step\(r(\d+),(.*)\)$")


def wrap_case(case: Case, durations: Optional[dict] = None) -> Task:
    """View an existing Case (no generator metadata) as a Task."""
    labels, holders = {}, {}
    for a in case.actions:
        m = _NAME.match(a.name)
        label = m.group(2) if m else a.name
        labels[a.name] = label
        holders.setdefault(label, set()).add(a.robot)
    durations = durations or {a.name: 1 for a in case.actions}
    return Task(case, durations, {a.name: "milestone" for a in case.actions}, labels,
                {k: sorted(v) for k, v in holders.items()},
                dict(witness_len=len(case.witness), solvable=True))


def treewidth_upper(adj: dict[int, set[int]]) -> int:
    adj = {v: set(ns) for v, ns in adj.items()}
    width = 0
    while adj:
        v = min(adj, key=lambda x: len(adj[x]))
        ns = adj.pop(v)
        width = max(width, len(ns))
        for a in ns:
            adj[a].discard(v)
            adj[a] |= ns - {a}
    return width


def critical_path(steps) -> int:
    if not steps:
        return 0
    longest: list[int] = []
    producer: dict[str, int] = {}
    for j, b in enumerate(steps):
        preds = {producer[f] for f in b.pre if f in producer}
        if b.delete:
            preds |= {i for i in range(j) if b.delete & steps[i].pre}
        longest.append(1 + max((longest[i] for i in preds), default=0))
        for f in b.add:
            producer[f] = j
    return max(longest)


def describe(task: Task, *, cap_graph: int = 4000, cap_states: int = 40000,
             fd_timeout: float = 10.0) -> dict:
    case = task.case
    actions = case.actions
    lookup = {a.name: a for a in actions}
    witness = [lookup[name] for name in case.witness]
    facts = set(case.start) | set(case.goal)
    for a in actions:
        facts |= a.pre | a.add | a.delete
    space = Space(actions, case.start, case.goal)
    search = space.bfs(cap_graph=cap_graph, cap_states=cap_states)
    h_source = "bfs" if search["h"] is not None else None
    fd = None
    if search["h"] is None and not search["proven_unsolvable"] and fd_timeout > 0:
        fd = fd_optimal(space, case.start, case.goal, timeout=fd_timeout)
        if fd["status"] == "solved":
            search.update(h=fd["h"], plan=fd["plan"])
            h_source = "fd"
        elif fd["status"] == "unreachable":
            search["proven_unsolvable"] = True
            h_source = "fd"
    h_exact = search["h"] is not None
    h_ub = search["h"] if h_exact else (len(witness) if witness else None)
    t_inf = critical_path(witness) if witness else None

    def label(a):
        return task.labels[a.name]

    def shared(la: str, lb: str) -> bool:
        return bool(set(task.holders[la]) & set(task.holders[lb]))
    handoffs = 0
    for j, b in enumerate(witness):
        if task.kinds[b.name] in LOCAL_KINDS:
            continue
        for f in b.pre:
            producer = next((a for a in reversed(witness[:j]) if f in a.add), None)
            if producer is None or task.kinds[producer.name] in LOCAL_KINDS:
                continue
            if not shared(label(producer), label(b)):
                handoffs += 1
    core = {label(a) for a in witness if task.kinds[a.name] not in LOCAL_KINDS}
    k_min = min((len(task.holders[x]) for x in core), default=None)

    plan = search["plan"] or witness
    need = {label(a) for a in plan if task.kinds[a.name] not in LOCAL_KINDS}
    n_cover = 0
    while need:
        best = max(range(case.robots),
                   key=lambda r: sum(r in task.holders[x] for x in need))
        covered = {x for x in need if best in task.holders[x]}
        if not covered:
            break
        need -= covered
        n_cover += 1

    rel = [a for a in space.relevant_actions if task.kinds[a.name] not in LOCAL_KINDS]
    rep = {}
    for a in rel:
        rep.setdefault(label(a), a)
    needers: dict[str, set[str]] = {}
    for x, a in rep.items():
        for f in a.pre:
            needers.setdefault(f, set()).add(x)
    threats = sum(len(set().union(*(needers.get(f, set()) for f in a.delete)) - {x})
                  for x, a in rep.items() if a.delete)
    uses: dict[str, set[int]] = {}
    for a in space.relevant_actions:
        for f in a.pre:
            uses.setdefault(f, set()).add(a.robot)
    graph = {r: set() for r in range(case.robots)}
    for a in space.relevant_actions:
        for f in a.add | a.delete:
            for r in uses.get(f, ()):
                if r != a.robot:
                    graph[a.robot].add(r)
                    graph[r].add(a.robot)
    omega = treewidth_upper(graph)
    meta = task.meta
    return dict(
        n=case.robots, actions=len(actions), labels=len(task.holders), facts=len(facts),
        goal_size=len(case.goal), witness_len=len(witness),
        relevant_actions=len(space.relevant_actions), relevant_facts=len(space.relevant_facts),
        h_star=search["h"], h_exact=h_exact, h_ub=h_ub, t_inf=t_inf, h_source=h_source,
        fd_status=fd["status"] if fd else None, fd_seconds=fd["seconds"] if fd else None,
        pi=(h_ub / t_inf) if h_ub and t_inf else None,
        states=search["states"], state_space_exhausted=search["exhausted"],
        dead_end=search["dead_end_ratio"], branching=search["branching"],
        proven_unsolvable=search["proven_unsolvable"],
        n_cover=n_cover, handoffs=handoffs, k_min=k_min, threats=threats, omega=omega,
        traps=meta.get("traps", 0), res_labels=meta.get("res_labels", 0),
        loc_labels=meta.get("loc_labels", 0),
    ), search


__all__ = ["describe", "wrap_case", "treewidth_upper", "critical_path"]
