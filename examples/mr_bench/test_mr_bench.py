"""PYTHONHASHSEED=0 .venv/bin/python -m pytest examples/mr_bench/test_mr_bench.py -q"""
from __future__ import annotations

from examples.rank_chain_concurrency.executor import simulate
from examples.rank_chain_concurrency.ranked import PlanningTimeout, RankedPolicy
from examples.mr_bench.descriptors import critical_path, describe
from examples.mr_bench.generator import GenerationError, build, relaxed_reachable
from examples.mr_bench.robust import run_psi
from examples.mr_bench.search import Space, fd_optimal
from examples.mr_bench.space import VARIABLES, config, global_config, halton, jobs_situation


def _configs(count=150):
    return [global_config(u) for u in halton(count, len(VARIABLES), seed=3)]


def test_generated_actions_are_strips_and_witness_reaches_goal():
    built = 0
    for i, cfg in enumerate(_configs()):
        cfg = dict(cfg, W=min(cfg["W"], 4), D=min(cfg["D"], 6))
        try:
            task = build(cfg, i)
        except GenerationError:
            continue
        built += 1
        for a in task.case.actions:
            assert not a.add & a.delete and not a.add & a.pre, a
        state = task.case.start
        lookup = {a.name: a for a in task.case.actions}
        for name in task.case.witness:
            state = lookup[name].apply(state)
        assert task.case.goal <= state
    assert built >= 140


def test_unsolvable_variants_are_relaxed_unreachable():
    jobs = [j for j in jobs_situation(3) if j[1].endswith("/unsolvable")]
    checked = 0
    for _, _, cfg, seed in jobs:
        try:
            task = build(cfg, seed)
        except GenerationError:
            continue
        assert not task.meta["solvable"] and not task.case.witness
        assert not relaxed_reachable(task.case.actions, task.case.start, task.case.goal)
        checked += 1
    assert checked >= len(jobs) * 0.8


def test_psi_executor_matches_pred_progress_without_failures():
    compared = 0
    for seed in range(40):
        cfg = config(W=2, D=2 + seed % 2, K=seed % 3, delta=seed % 2)
        task = build(cfg, seed)
        try:
            policy = RankedPolicy(task.case, time_limit=5)
        except PlanningTimeout:
            continue
        if policy.termination_reason != "start_reached":
            continue
        for progress, rule in ((True, "pred_progress"), (False, "pred_noprogress")):
            mine = run_psi(policy, task.durations, progress=progress)
            ref = simulate(policy, task.durations, rule)
            assert mine["success"] == ref["success"], (seed, rule)
            assert mine["makespan"] == ref["makespan"], (seed, rule)
        compared += 1
    assert compared >= 25


def test_search_and_descriptors_are_consistent():
    for seed in range(20):
        task = build(config(W=2, D=2, eta=0, n_res=0), seed)
        desc, search = describe(task)
        if desc["h_exact"]:
            assert desc["h_star"] <= desc["witness_len"]
            state = task.case.start
            for a in search["plan"]:
                state = a.apply(state)
            assert task.case.goal <= state
        lookup = {a.name: a for a in task.case.actions}
        assert critical_path([lookup[n] for n in task.case.witness]) <= desc["witness_len"]


def test_alternatives_do_not_shortcut_depth():
    """With traps, resources and locations off, a chain of depth D needs >= D steps."""
    for seed in range(30):
        D = 2 + seed % 4
        cfg = config(shape="chain", W=1 + seed % 2, D=D, K=0, n_res=0, lam=0, r=4, phi=1)
        task = build(cfg, seed)
        desc, _ = describe(task, fd_timeout=20)
        assert desc["h_exact"], seed
        assert desc["h_star"] >= D, (seed, desc["h_star"], D)


def test_fast_downward_matches_bfs():
    compared = 0
    for seed in range(15):
        task = build(config(W=2, D=2, eta=0, n_res=0), seed)
        space = Space(task.case.actions, task.case.start, task.case.goal)
        bfs = space.bfs(cap_states=200000)
        if bfs["h"] is None:
            continue
        fd = fd_optimal(space, task.case.start, task.case.goal, timeout=20)
        if fd["status"] == "unavailable":
            return
        assert fd["status"] == "solved" and fd["h"] == bfs["h"], seed
        compared += 1
    assert compared >= 10


def test_coupled_traps_need_the_progress_test():
    """sigma^Psi never fails; the no-progress ablation fails on coupled traps."""
    noprog_fail = 0
    for seed in range(20):
        cfg = config(K=4, delta=0, trap_couple=1, W=1, D=2, k=1, p_del=0, n_res=0, lam=0,
                     p_undo=0, p_irrev=0, r=1, phi=0)
        task = build(cfg, seed)
        policy = RankedPolicy(task.case, time_limit=10)
        assert simulate(policy, task.durations, "pred_progress")["success"], seed
        noprog_fail += not simulate(policy, task.durations, "pred_noprogress")["success"]
    assert noprog_fail >= 8
