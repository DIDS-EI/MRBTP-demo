"""Evaluate one generated task: descriptors, planning, execution, robustness."""
from __future__ import annotations

import time
import traceback
from statistics import mean

from core.btp.multi_robot_basic import MABTP
from core.envs.gridenv.minigrid.planning_action import PlanningAction
from examples.rank_chain_concurrency.executor import simulate
from examples.rank_chain_concurrency.ranked import PlanningTimeout, RankedPolicy
from .descriptors import describe
from .generator import GenerationError, build
from .robust import make_replanner, run_independent, run_plan, run_psi
from .search import solvable_from

RULES = ("serial", "pred_progress", "pred_noprogress", "pred_leader", "gate_rank",
         "bt_gate", "bt_gate_is")
KEYS = ("success", "reason", "makespan", "roa_violations", "invariant_violations",
        "commit_pre_violations", "goal_lost", "bound_exceeded", "max_parallel",
        "chain_rejections")


def _planning_actions(actions):
    return [PlanningAction(a.name, pre=a.pre, add=a.add, del_set=a.delete, cost=1)
            for a in actions]


def bt_expansion(case, limit: float):
    """Every robot plans alone towards the team goal (BT-Expansion baseline)."""
    models = {a.name: a for a in case.actions}
    branches, solved, timeouts, seconds = [], [], 0, 0.0
    for r in range(case.robots):
        mine = [a for a in case.actions if a.robot == r]
        started = time.perf_counter()
        planner = MABTP(start=case.start, env=None, verbose=False,
                        max_time_limit=limit, queue_dedup=True, structure_sharing=False)
        planner.planning(case.goal, [_planning_actions(mine)])
        seconds += time.perf_counter() - started
        timeouts += planner.termination_reason == "max_time_limit"
        solved.append(planner.termination_reason == "start_reached")
        agent = planner.planned_agent_list[0]
        order = planner.expansion_order
        ranked = sorted(enumerate(agent.branches), key=lambda x: (order[x[1][2]], x[0]))
        branches.append([(guard, models[name]) for _, (guard, name, _) in ranked])
    return branches, dict(any_alone=any(solved), robots_alone=sum(solved),
                          timeouts=timeouts, seconds=seconds)


def evaluate(job, *, limit: float = 10.0, bte_limit: float = 2.0, trials: int = 10,
             cap_graph: int = 4000, cap_states: int = 40000, fd_limit: float = 10.0) -> dict:
    layer, cell, cfg, seed = job
    row = dict(layer=layer, cell=cell, cfg=cfg, seed=seed)
    started = time.perf_counter()
    try:
        task = build(cfg, seed)
    except GenerationError as error:
        row.update(status="gen_fail", error=str(error))
        return row
    except Exception as error:  # noqa: BLE001
        row.update(status="gen_error", error=f"{error!r}", tb=traceback.format_exc()[-800:])
        return row
    case = task.case
    row["meta"] = task.meta
    try:
        desc, search = describe(task, cap_graph=cap_graph, cap_states=cap_states,
                                fd_timeout=fd_limit)
    except Exception as error:  # noqa: BLE001
        row.update(status="desc_error", error=f"{error!r}", tb=traceback.format_exc()[-800:])
        return row
    row["desc"] = desc
    row["gen_seconds"] = time.perf_counter() - started

    t0 = time.perf_counter()
    policy, status = None, "ok"
    try:
        policy = RankedPolicy(case, time_limit=limit)
        termination = policy.termination_reason
    except PlanningTimeout:
        status, termination = "timeout", "max_time_limit"
    except AssertionError as error:
        status, termination = f"assertion: {error}", None
    except Exception as error:  # noqa: BLE001
        status, termination = f"error: {error!r}", None
    plan_seconds = time.perf_counter() - t0
    if policy is not None and termination != "start_reached":
        status = "exhausted" if termination == "frontier_exhausted" else termination
    if policy is not None and status == "ok" and not policy.in_roa(case.start):
        status = "start_outside_roa"
    row["crosstree"] = dict(
        status=status, termination=termination, seconds=plan_seconds,
        branches=len(policy.branches) if policy is not None else None,
        expanded=policy.expanded if policy is not None else None,
        correct=(status == "ok") if task.meta["solvable"] else (status == "exhausted"),
    )
    if not task.meta["solvable"]:
        row["status"] = "ok"
        row["seconds"] = time.perf_counter() - started
        return row

    try:
        bte_branches, bte = bt_expansion(case, bte_limit)
        bte.update({k: v for k, v in run_independent(bte_branches, case, task.durations).items()
                    if k in ("success", "reason", "makespan")})
    except Exception as error:  # noqa: BLE001
        bte_branches, bte = None, dict(error=f"{error!r}")
    row["bte"] = bte

    if policy is not None and status == "ok":
        execs = {}
        for rule in RULES:
            try:
                res = simulate(policy, task.durations, rule)
                execs[rule] = {k: res.get(k) for k in KEYS}
            except Exception as error:  # noqa: BLE001
                execs[rule] = dict(success=False, reason=f"error: {error!r}")
        row["exec"] = execs

    fp = cfg.get("FP", 0)
    if fp and policy is not None and status == "ok":
        mode = cfg.get("mode", "permanent")
        plan = search["plan"] or [next(a for a in case.actions if a.name == n)
                                  for n in case.witness]
        replanner = make_replanner(case)
        out = {m: [] for m in ("psi", "bte", "fixed", "reassign", "replan")}
        recoverable = []
        for i in range(trials):
            res = run_psi(policy, task.durations, fp=fp, mode=mode, seed=i)
            out["psi"].append(res["success"])
            if res["success"]:
                recoverable.append(True)
            else:
                recoverable.append(solvable_from(case.actions, res["state"], case.goal,
                                                 res["alive_set"]))
            if bte_branches is not None:
                out["bte"].append(run_independent(bte_branches, case, task.durations,
                                                  fp=fp, mode=mode, seed=i)["success"])
            for strategy in ("fixed", "reassign", "replan"):
                out[strategy].append(run_plan(task, plan, strategy=strategy, fp=fp, mode=mode,
                                              seed=i, replanner=replanner)["success"])
        row["robust"] = {m: mean(v) for m, v in out.items() if v}
        row["robust"]["psi_recoverable_or_success"] = mean(bool(x) for x in recoverable)
        row["robust"]["psi_unknown"] = sum(x is None for x in recoverable)
        row["robust"]["trials"] = trials
    row["status"] = "ok"
    row["seconds"] = time.perf_counter() - started
    return row


__all__ = ["evaluate", "RULES", "bt_expansion"]
