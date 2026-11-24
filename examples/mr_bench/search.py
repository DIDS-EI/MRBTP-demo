"""Exact and greedy state-space search on grounded STRIPS (bitmask states).

Actions that are not relaxed-reachable, or whose adds are not relevant to the
goal (backward relevance closure), are removed first; with positive
preconditions and goals this preserves solvability and optimal plan length.
States are projected onto the relevant facts.
"""
from __future__ import annotations

import heapq
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterable, Optional

from examples.concurrency_discrimination.model import Action


class Space:
    def __init__(self, actions: Iterable[Action], start, goal, robots=None):
        acts = [a for a in actions if robots is None or a.robot in robots]
        reached = set(start)
        changed = True
        while changed:
            changed = False
            for a in acts:
                if a.pre <= reached and not a.add <= reached:
                    reached |= a.add
                    changed = True
        self.relaxed_solvable = set(goal) <= reached
        acts = [a for a in acts if a.pre <= reached]
        relevant = set(goal)
        changed = True
        while changed:
            changed = False
            for a in acts:
                if a.add & relevant and not a.pre <= relevant:
                    relevant |= a.pre
                    changed = True
        acts = [a for a in acts if a.add & relevant]
        self.relevant_actions = acts
        self.relevant_facts = relevant
        index = {f: i for i, f in enumerate(sorted(relevant))}
        self.index = index

        def mask(facts) -> int:
            m = 0
            for f in facts:
                i = index.get(f)
                if i is not None:
                    m |= 1 << i
            return m
        self.mask = mask
        table: dict[tuple, Action] = {}
        for a in acts:
            table.setdefault((mask(a.pre), mask(a.add), mask(a.delete)), a)
        self.A = [(p, ad, de, a) for (p, ad, de), a in table.items()]
        self.s0 = mask(start)
        self.g = mask(goal)

    # ------------------------------------------------------------------ #
    def bfs(self, cap_graph: int = 4000, cap_states: int = 40000) -> dict:
        """Optimal plan length; dead-end ratio when the space is enumerated."""
        out = dict(h=None, plan=None, states=0, exhausted=False, graph=False,
                   dead_end_ratio=None, branching=None, proven_unsolvable=False)
        if not self.relaxed_solvable:
            out.update(proven_unsolvable=True, exhausted=True)
            return out
        s0, g, A = self.s0, self.g, self.A
        dist = {s0: 0}
        parent: dict[int, tuple] = {s0: (None, None)}
        edges: Optional[dict[int, list[int]]] = {}
        goal_state = s0 if s0 & g == g else None
        frontier = [s0]
        applicable = expanded = 0
        while frontier:
            nxt = []
            for s in frontier:
                succ = []
                for p, ad, de, a in A:
                    if s & p == p:
                        t = (s & ~de) | ad
                        succ.append(t)
                        if t not in dist:
                            dist[t] = dist[s] + 1
                            parent[t] = (s, a)
                            nxt.append(t)
                            if goal_state is None and t & g == g:
                                goal_state = t
                applicable += len(succ)
                expanded += 1
                if edges is not None:
                    edges[s] = succ
            frontier = nxt
            if edges is not None and len(dist) > cap_graph:
                edges = None
            if edges is None and goal_state is not None:
                break
            if len(dist) > cap_states:
                break
        out["exhausted"] = not frontier
        out["states"] = len(dist)
        out["branching"] = applicable / expanded if expanded else 0.0
        if goal_state is not None:
            out["h"] = dist[goal_state]
            plan, cur = [], goal_state
            while parent[cur][0] is not None:
                prev, a = parent[cur]
                plan.append(a)
                cur = prev
            out["plan"] = plan[::-1]
        elif out["exhausted"]:
            out["proven_unsolvable"] = True
        if edges is not None and out["exhausted"]:
            out["graph"] = True
            back: dict[int, list[int]] = {s: [] for s in dist}
            for s, succ in edges.items():
                for t in succ:
                    back[t].append(s)
            alive = {s for s in dist if s & g == g}
            stack = list(alive)
            while stack:
                t = stack.pop()
                for s in back[t]:
                    if s not in alive:
                        alive.add(s)
                        stack.append(s)
            out["dead_end_ratio"] = 1.0 - len(alive) / len(dist)
        return out

    def gbfs(self, start=None, cap: int = 20000) -> Optional[list[Action]]:
        """Greedy best-first search on the number of unmet goal facts."""
        self.gbfs_exhausted = True
        if not self.relaxed_solvable:
            return None
        s0 = self.s0 if start is None else self.mask(start)
        g, A = self.g, self.A
        parent: dict[int, tuple] = {s0: (None, None)}
        heap = [(bin(g & ~s0).count("1"), 0, s0)]
        tick = 0
        while heap and len(parent) <= cap:
            _, _, s = heapq.heappop(heap)
            if s & g == g:
                plan, cur = [], s
                while parent[cur][0] is not None:
                    prev, a = parent[cur]
                    plan.append(a)
                    cur = prev
                return plan[::-1]
            for p, ad, de, a in A:
                if s & p == p:
                    t = (s & ~de) | ad
                    if t not in parent:
                        parent[t] = (s, a)
                        tick += 1
                        heapq.heappush(heap, (bin(g & ~t).count("1"), tick, t))
        self.gbfs_exhausted = not heap
        return None


def solvable_from(actions, state, goal, robots, cap: int = 20000) -> Optional[bool]:
    """True / False when decided, None when the greedy search hits its cap."""
    space = Space(actions, state, goal, robots)
    if not space.relaxed_solvable:
        return False
    if space.gbfs(cap=cap) is not None:
        return True
    return False if space.gbfs_exhausted else None


FD_ROOT = Path(__file__).resolve().parents[2] / "third_party/fast-downward-24.06"


def fd_optimal(space: Space, start, goal, timeout: float = 10.0) -> dict:
    """Optimal plan length with Fast Downward A*(LM-cut) on the relevant actions.

    Invariant synthesis is disabled so every fact stays a binary variable (the
    deletes of a generated action need not be in its precondition, which the
    SAS+ translation would otherwise turn into conditional effects).
    """
    out = dict(status="unavailable", h=None, plan=None, seconds=0.0)
    if not (FD_ROOT / "builds/release_no_lp/bin/downward").is_file():
        return out
    if not space.relaxed_solvable:
        return dict(out, status="unreachable")
    if set(goal) <= set(start):
        return dict(out, status="solved", h=0, plan=[])
    acts = space.relevant_actions
    facts = set(goal) | (set(start) & space.relevant_facts)
    for a in acts:
        facts |= a.pre | a.add | a.delete
    code = {f: f"p{i}" for i, f in enumerate(sorted(facts))}

    def conj(items) -> str:
        return "(and " + " ".join(f"({code[x]})" for x in sorted(items)) + ")"
    lines = ["(define (domain team) (:requirements :strips)",
             "(:predicates " + " ".join(f"({x})" for x in code.values()) + ")"]
    for i, a in enumerate(acts):
        eff = [f"({code[x]})" for x in sorted(a.add)]
        eff += [f"(not ({code[x]}))" for x in sorted(a.delete)]
        lines.append(f"(:action a{i} :parameters () :precondition {conj(a.pre)} "
                     f":effect (and {' '.join(eff)}))")
    lines.append(")")
    init = " ".join(f"({code[x]})" for x in sorted(set(start) & facts))
    problem = f"(define (problem task) (:domain team)\n(:init {init})\n(:goal {conj(goal)}))\n"
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="mrb_fd_") as tmp:
        d = Path(tmp)
        (d / "domain.pddl").write_text("\n".join(lines) + "\n")
        (d / "problem.pddl").write_text(problem)
        cmd = [sys.executable, str(FD_ROOT / "fast-downward.py"), "--build", "release_no_lp",
               "--plan-file", "plan.txt", "domain.pddl", "problem.pddl",
               "--translate-options", "--invariant-generation-max-candidates", "0",
               "--search-options", "--search", "astar(lmcut())"]
        with (d / "log.txt").open("w") as log:
            proc = subprocess.Popen(cmd, cwd=d, stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True)
            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                return dict(out, status="timeout", seconds=time.perf_counter() - started)
        seconds = time.perf_counter() - started
        if rc == 11 or "Completely explored state space" in (d / "log.txt").read_text():
            return dict(out, status="unreachable", seconds=seconds)
        if rc != 0 or not (d / "plan.txt").exists():
            return dict(out, status=f"error{rc}", seconds=seconds)
        steps = [line.strip("()\n ").split()[0] for line in (d / "plan.txt").read_text().splitlines()
                 if line.startswith("(")]
    plan = [acts[int(x[1:])] for x in steps]
    state = frozenset(start)
    for a in plan:
        if not a.pre <= state:
            return dict(out, status="invalid_plan", seconds=seconds)
        state = (state - a.delete) | a.add
    if not set(goal) <= state:
        return dict(out, status="invalid_plan", seconds=seconds)
    return dict(status="solved", h=len(plan), plan=plan, seconds=seconds)


__all__ = ["Space", "solvable_from", "fd_optimal"]
