"""Exact finite checks of withdrawal constraints and their classical boundaries.

Invented mathematical instances, not measurements from MRBTP or robot physics.
"""
from __future__ import annotations

import argparse
from collections import Counter, deque
from itertools import combinations, product
from pathlib import Path
import hashlib
import json
import random


def subsets(mask):
    current = mask
    while True:
        yield current
        if current == 0:
            return
        current = (current - 1) & mask


def partitions(n):
    blocks = []

    def visit(index):
        if index == n:
            yield tuple(blocks)
            return
        bit = 1 << index
        for j in range(len(blocks)):
            blocks[j] |= bit
            yield from visit(index+1)
            blocks[j] ^= bit
        blocks.append(bit)
        yield from visit(index+1)
        blocks.pop()

    return list(visit(0))


def remaining_support_safe(n, constraints, withdrawal):
    remaining = ((1 << n)-1) ^ withdrawal
    return all((holders & remaining).bit_count() >= need for holders, need in constraints)


def monitor_admits(constraints, withdrawal):
    return all((holders & withdrawal).bit_count() <= holders.bit_count()-need
               for holders, need in constraints)


def forbidden_minima(n, legal):
    minima = []
    for candidate in range(1 << n):
        if candidate in legal:
            continue
        immediate = [candidate ^ (1 << i) for i in range(n) if candidate & (1 << i)]
        if all(smaller in legal for smaller in immediate):
            minima.append(candidate)
    return minima


def component_partition(n, edges):
    blocks = [1 << i for i in range(n)]
    for edge in edges:
        touched = [block for block in blocks if block & edge]
        blocks = [block for block in blocks if not block & edge]
        if touched:
            blocks.append(sum(touched))
    return tuple(sorted(blocks))


def check_domain(n, constraints, all_partitions):
    masks = range(1 << n)
    legal = {withdrawal for withdrawal in masks if remaining_support_safe(n, constraints, withdrawal)}
    assert 0 in legal
    minima = forbidden_minima(n, legal)
    for withdrawal in masks:
        assert monitor_admits(constraints, withdrawal) == (withdrawal in legal)
        hypergraph_admits = not any(edge & withdrawal == edge for edge in minima)
        assert hypergraph_admits == (withdrawal in legal)
        if withdrawal in legal:
            assert all(remaining_support_safe(n, constraints, prefix) for prefix in subsets(withdrawal))
    partition_checks = 0
    valid_partitions = []
    for blocks in all_partitions:
        projections = [{withdrawal & block for withdrawal in legal} for block in blocks]
        product_family = {withdrawal for withdrawal in masks
                          if all(withdrawal & block in projection for block, projection in zip(blocks, projections))}
        actual = product_family == legal
        predicted = all(any(edge & block == edge for block in blocks) for edge in minima)
        assert predicted == actual
        partition_checks += 1
        if actual:
            valid_partitions.append(blocks)
    components = component_partition(n, minima)
    assert components in [tuple(sorted(p)) for p in valid_partitions]
    assert all(all(any(component & block == component for block in blocks) for component in components)
               for blocks in valid_partitions)
    pairwise_family = {withdrawal for withdrawal in masks
                       if not any(edge & withdrawal == edge for edge in minima if edge.bit_count() <= 2)}
    assert (pairwise_family == legal) == all(edge.bit_count() <= 2 for edge in minima)
    independent_family = {withdrawal for withdrawal in masks
                          if all((1 << i) in legal for i in range(n) if withdrawal & (1 << i))}
    assert (independent_family == legal) == all(edge.bit_count() <= 1 for edge in minima)
    return dict(n=n, constraints=[dict(holders_mask=h, required_support=q) for h,q in constraints],
                decision_sets=1 << n, legal_count=len(legal), minimal_forbidden=minima,
                exact_independent_components=list(components), partition_checks=partition_checks,
                unary_only_unsafe_sets=len(independent_family - legal),
                pairwise_only_unsafe_sets=len(pairwise_family - legal))


def inventory():
    cases = set()
    for n in range(1, 7):
        cases.add((n, ()))
        rows = [(h,q) for h in range(1, 1 << n) for q in range(h.bit_count()+1)]
        for row in rows:
            cases.add((n, (row,)))
        if n <= 4:
            positive = [r for r in rows if r[1] > 0]
            for pair in combinations(positive, 2):
                cases.add((n, tuple(sorted(pair))))
    rng = random.Random(20261111)
    for n in (5,6):
        rows = [(h,q) for h in range(1, 1 << n) for q in range(1,h.bit_count()+1)]
        for _ in range(100):
            cases.add((n, tuple(sorted(rng.sample(rows, 3)))))
    return sorted(cases)


def liveness_counterexample():
    def owned(agent, stage):
        if stage == 1:
            return {agent}
        if stage == 2:
            return {0,1}
        return set()

    def legal(state):
        return not owned(0,state[0]) & owned(1,state[1])

    def successors(state):
        for agent in range(2):
            if state[agent] == 3:
                continue
            updated = list(state)
            updated[agent] += 1
            updated = tuple(updated)
            if legal(updated):
                yield updated

    queue = deque([(0,0)])
    reachable = {(0,0)}
    while queue:
        state = queue.popleft()
        for target in successors(state):
            if target not in reachable:
                reachable.add(target)
                queue.append(target)
    winning = {(3,3)}
    while True:
        expanded = winning | {state for state in reachable if any(t in winning for t in successors(state))}
        if expanded == winning:
            break
        winning = expanded
    dead = sorted(s for s in reachable if not list(successors(s)) and s != (3,3))
    assert dead == [(1,1)]
    assert all(legal(s) for s in reachable)
    assert (0,0) in winning and (1,1) not in winning
    return dict(model="two tasks acquire resources in opposite order; resources released only after both acquired",
                stages={"0":"ready", "1":"holds first resource", "2":"holds both", "3":"completed and released"},
                reachable_safe_states=len(reachable), states_with_completion_path=len(winning), deadlocks=dead,
                deadlock_trace=[[0,0],[1,0],[1,1]],
                conclusion="instantaneous resource safety and local admissibility do not imply nonblockingness")


def timing_counterexamples():
    unverified_gain = [dict(t=0, old=1, new=0), dict(t=1, old=0, new=0), dict(t=2, old=0, new=1)]
    assert unverified_gain[0]["old"]+unverified_gain[0]["new"] == 1
    assert unverified_gain[-1]["old"]+unverified_gain[-1]["new"] == 1
    assert any(e["old"]+e["new"] < 1 for e in unverified_gain)
    slip = [dict(t=0, retained_a=1, retained_b=1), dict(t=1, retained_a=0, retained_b=0),
            dict(t=2, retained_a=1, retained_b=1)]
    assert all(e["retained_a"]+e["retained_b"] >= 1 for e in (slip[0],slip[-1]))
    assert slip[1]["retained_a"]+slip[1]["retained_b"] == 0
    return dict(unverified_handoff_gain=unverified_gain,
                all_time_support_bound_missing=slip,
                conclusion="endpoint safety does not imply interval safety; no handoff gain may be spent before verified acquisition; certified support envelope needed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("refuse to overwrite previous evidence")
    if not __debug__:
        raise RuntimeError("run without -O: verification uses assertions")
    configs = inventory()
    parts = {n:partitions(n) for n in range(1,7)}
    rows = [check_domain(n, constraints, parts[n]) for n,constraints in configs]
    triple = check_domain(3, ((7,1),), parts[3])
    assert triple["minimal_forbidden"] == [7]
    assert triple["pairwise_only_unsafe_sets"] == 1
    disconnected = check_domain(4, ((3,1),(12,1)), parts[4])
    assert disconnected["exact_independent_components"] == [3,12]
    restricted = check_domain(3, ((3,2),(7,1)), parts[3])
    assert restricted["minimal_forbidden"] == [1,2]
    assert restricted["exact_independent_components"] == [1,2,4]
    report = dict(schema_version=1, date="2026-11-11", kind="mathematical_model_verification_not_robot_experiments",
                  model=dict(candidates="currently established support actions that may be withdrawn",
                             constraints="unit contributions to fixed support demands; absent demands encoded q=0",
                             interval="no new consumers or unverified support gains; withdrawals cannot decrease support more than declared loss",
                             concurrency="one jointly checked batch or serialized reservation of slack; no independent stale reads",
                             excludes=["uncontrollable support failure", "continuous force equilibrium without a sound abstraction", "global liveness", "arbitrary communication delays"]),
                  coverage=dict(configurations=len(rows), decision_sets=sum(r["decision_sets"] for r in rows),
                                partition_checks=sum(r["partition_checks"] for r in rows),
                                configurations_by_agents=dict(Counter(r["n"] for r in rows)),
                                exhaustive="all single unit-support constraints for n=1..6, all pairs of positive-demand constraints for n=1..4",
                                sampled="100 fixed-seed three-constraint draws each for n=5 and n=6, duplicates removed"),
                  claims_checked=["remaining-support oracle equals slack-monitor admission",
                                  "all intermediate withdrawal subsets of admitted batch are safe",
                                  "minimal forbidden coalitions exactly describe safe family",
                                  "partition permits independent exact decisions iff no forbidden coalition crosses blocks",
                                  "hypergraph components are finest exact Cartesian-factor partition under no interblock coordination",
                                  "combined unary-plus-pairwise constraint representation exact iff forbidden minima have size at most two",
                                  "unary-only independent admission exact iff forbidden minima have size at most one"],
                  examples=dict(triple_not_pairwise=triple, two_independent_scopes=disconnected,
                                redundant_constraint_does_not_force_global_coordination=restricted),
                  liveness=liveness_counterexample(), timing=timing_counterexamples(), rows=rows,
                  source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  theoretical_status="proofs recorded separately; finite checks not general proof; mappings to GMEC and forbidden-set hypergraphs are classical, no novelty claim",
                  robot_rollouts=0, original_project_code_modified=False)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with args.out.open("x") as handle:
        json.dump(report,handle,indent=2,ensure_ascii=False)
    print(json.dumps({"output":str(args.out),"coverage":report["coverage"],"all_checks_passed":True,
                      "deadlock":report["liveness"],"new_robot_experiments":0},ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
