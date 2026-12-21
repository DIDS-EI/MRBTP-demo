"""Closed-loop CrossTree execution in the MuJoCo restaurant world.

One run = one task x one dispatch rule x one randomization seed.

Loop (20 ms decision period, 10 physics substeps of 2 ms):
  1. jobs that the world verified as finished commit: the scheduler state
     becomes s' = (s \\ del) | add, and the observed physical state is compared
     with s' on the vocabulary literals not touched by still-running actions
     (model-physics consistency at commit);
  2. a skill failure (grasp/IK/navigation timeout) quiesces the team: nothing
     new is admitted until every robot is idle, then s is re-read from
     observe() and the leader lock is cleared (quiesce-and-restart). If the
     observed state leaves R_Phi the run ends as ``outside_roa``;
  3. the dispatcher decides from (s, Run, L) which actions to start; each is
     requested from the world (no resource locks; interference is the
     scheduler's responsibility);
  4. physics advances one tick.
A run ends on the goal (stable for 1 s in physics), a stall (no running
action and nothing admissible), a fatal physical failure, or the time limit.

PYTHONHASHSEED=0 python -m crosstree.runner --task og_fetch_go2 --rule psi_action_candidates --seed 0
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
for p in (str(PROJECT), str(ROOT)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

import numpy as np  # noqa: E402

from examples.rank_chain_concurrency.ranked import RankedPolicy  # noqa: E402
from examples.concurrency_discrimination.bt import ReadCondition, SelectAction  # noqa: E402

from crosstree.dispatch import Dispatcher, LABELS, RULES, predicted  # noqa: E402
from crosstree.domains import build_case  # noqa: E402
from crosstree.world import CrossTreeWorld, nominal_or_random  # noqa: E402
from tasks.restaurant_runner import load_task  # noqa: E402

TICK = .02
GOAL_HOLD_TICKS = 50


class PhysicalPolicy(RankedPolicy):
    """RankedPolicy whose BT library knows the physical action types (for BT baselines)."""

    def bt_select(self, robot, state):
        if self._btml is None:
            self._btml = self.planner.get_btml_list()
            literals = set(self.case.start | self.case.goal)
            for a in self.case.actions:
                literals.update(a.pre | a.add | a.delete)
            kinds = sorted({a.name.split("(")[0] for a in self.case.actions})
            self._library = {
                "Action": {k: type(k, (SelectAction,), {}) for k in kinds},
                "Condition": {n.split("(")[0]: type(n.split("(")[0], (ReadCondition,), {})
                              for n in sorted(literals)},
            }
            self._bt_cache, self._trees = {}, {}
            self._models = {a.name: a for a in self.case.actions}
        return super().bt_select(robot, state)


ARM_TASKS = ("franka_protect", "franka_carried")
TASK_IDS = ("og_fetch_go2",) + ARM_TASKS


def make_scene(task_id, seed, level):
    if task_id in ARM_TASKS:
        from crosstree.protect_scene import ArmScene, task
        from crosstree.world import Randomization
        R = Randomization(seed, level) if level else None
        return task(task_id), ArmScene(task_id, R), R
    scene, R = nominal_or_random(task_id, seed, level)
    return load_task(task_id), scene, R


def run(task_id, rule, seed=0, *, level=1.0, limit=900.0, stop=None, out=None):
    if rule not in RULES:
        raise ValueError(rule)
    wall0 = time.perf_counter()
    task, scene, R = make_scene(task_id, seed, level)
    world = CrossTreeWorld(scene.build(), scene=scene, randomization=R)
    world.spec["max_sim_time"] = world.sim_time + limit + 1.0
    if world.failure_reason:
        return dict(task=task_id, rule=rule, seed=seed, success=False, reason="init_failure",
                    failure=world.failure_reason)
    observed0 = world.observe()
    case, phys, robots, vocab = build_case(task, observed0)
    t_plan = time.perf_counter()
    policy = PhysicalPolicy(case)
    planning_s = time.perf_counter() - t_plan
    if not policy.in_roa(case.start):
        return dict(task=task_id, rule=rule, seed=seed, success=False, reason="start_outside_roa")
    disp = Dispatcher(policy, rule, seed=seed)
    rid = {i: r for i, r in enumerate(robots)}

    state = case.start
    flights, flight_job = [], {}
    timeline, commits, decisions = [], [], []
    mismatch_literals, quiesce = 0, False
    roa_violations = 0
    stalled_since = None
    goal_ticks, reason = 0, "time_limit"
    stopped = set()
    sim_t0 = world.sim_time

    def observed_vocab():
        return frozenset(world.observe()) & vocab

    while world.sim_time - sim_t0 < limit:
        if world.failure_reason:
            reason = "physical_failure"
            break
        now = world.sim_time - sim_t0
        if stop and stop["robot"] not in stopped and now >= stop["time"]:
            if world.robot_settled(stop["robot"]):
                stopped.add(stop["robot"])
                timeline.append(dict(robot=stop["robot"], action="STOPPED", start=now, end=None))
        # 1. commits / failures
        for f in list(flights):
            j = world.jobs.get(f.meta["robot"])
            if j is None or j["status"] == "running":
                continue
            flights.remove(f)
            rec = flight_job.pop(f.id)
            rec["end"] = now
            if j["status"] == "success":
                before = state
                state = (state - f.action.delete) | f.action.add
                touched = set()
                for g in flights:
                    # literals a running action may change physically before it commits
                    touched |= g.action.pre | g.action.add | g.action.delete
                obs = observed_vocab()
                diff = sorted((obs ^ state) - touched)
                mismatch_literals += len(diff)
                commits.append(dict(t=now, action=f.action.name, mismatch=diff,
                                    pre_held=bool(f.action.pre <= before)))
                rec["status"] = "committed"
            else:
                rec["status"] = "skill_failure"
                rec["reason"] = j.get("failure", world.failure_reason)
                quiesce = True
        if quiesce and not flights and all(world.robot_settled(r) for r in robots):
            state = observed_vocab()
            disp.reset_lock()
            quiesce = False
            timeline.append(dict(robot="*", action="RESTART", start=now, end=now))
            if not policy.in_roa(state):
                reason = "outside_roa"
                break
        if not policy.in_roa(state) and not policy.goal <= state:
            roa_violations += 1
        # 2. goal
        if policy.goal <= state and not flights:
            physical_goal = world.success(task["goal"])
            goal_ticks = goal_ticks + 1 if physical_goal else 0
            if goal_ticks >= GOAL_HOLD_TICKS:
                reason = "goal"
                break
        # 3. dispatch
        if not quiesce and not policy.goal <= state:
            t0 = time.perf_counter()
            running = [f for f in flights]
            new = disp.decide(state, running)
            dt_decide = time.perf_counter() - t0
            decisions.append(dt_decide)
            for f in new:
                robot = rid[f.action.robot]
                if robot in stopped:
                    continue
                act = dict(phys[f.action.name])
                if not world.request(act):
                    raise RuntimeError(f"world refused admitted action {act['name']}")
                f.meta["robot"] = robot
                flights.append(f)
                rec = dict(robot=robot, action=f.action.name, start=now, end=None, leader=f.leader,
                           rank=None if f.branch is None else f.branch.rank)
                timeline.append(rec)
                flight_job[f.id] = rec
            if not flights and not new:
                stalled_since = now if stalled_since is None else stalled_since
                if now - stalled_since > 2.0:
                    reason = "stalled"
                    break
            else:
                stalled_since = None
        world.step()

    success = reason == "goal"
    makespan = None
    if success:
        makespan = max((r["end"] for r in timeline if r.get("end") is not None), default=0.0)
    result = dict(
        task=task_id, rule=rule, rule_label=LABELS[rule], seed=seed, randomization_level=level,
        success=success, reason=reason, failure=world.failure_reason, makespan_s=makespan,
        sim_time_s=world.sim_time - sim_t0, wall_s=time.perf_counter() - wall0,
        planning_s=planning_s, branches=len(policy.branches), robots=robots,
        start_state=sorted(case.start), final_state=sorted(state),
        final_observed=sorted(world.observe() & vocab),
        commits=len(commits), commit_pre_violations=sum(not c["pre_held"] for c in commits),
        mismatch_literals=mismatch_literals,
        commits_with_mismatch=sum(bool(c["mismatch"]) for c in commits),
        skill_failures=world.skill_failures, roa_violation_ticks=roa_violations,
        max_parallel=max([sum(1 for r in timeline if r.get("start", 0) <= t < (r.get("end") or 1e9)
                              and r["robot"] != "*") for t in [r["start"] for r in timeline]] or [0]),
        decision_us=dict(n=len(decisions),
                         median=float(np.median(decisions) * 1e6) if decisions else None,
                         p95=float(np.percentile(decisions, 95) * 1e6) if decisions else None,
                         max=float(np.max(decisions) * 1e6) if decisions else None),
        dispatcher=disp.summary(), stop=stop,
        randomization=R.manifest() if R else None,
        timeline=timeline, commit_log=commits,
        physics=dict(max_contact_penetration_m=world.metrics["max_contact_penetration_m"],
                     max_grasp_slip_m=world.metrics["max_grasp_slip_m"],
                     forbidden_contacts=world.metrics["forbidden_contacts"][:5]),
    )
    if out:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1, default=list))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="og_fetch_go2", choices=TASK_IDS)
    ap.add_argument("--rule", default="psi_action_candidates", choices=RULES)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--level", type=float, default=1.0)
    ap.add_argument("--limit", type=float, default=900.0)
    ap.add_argument("--out")
    a = ap.parse_args()
    r = run(a.task, a.rule, a.seed, level=a.level, limit=a.limit, out=a.out)
    print(json.dumps({k: r[k] for k in ("task", "rule", "seed", "success", "reason", "failure", "makespan_s",
                                        "sim_time_s", "wall_s", "commits", "mismatch_literals",
                                        "skill_failures", "max_parallel", "decision_us")}, indent=1))


if __name__ == "__main__":
    os.environ.setdefault("PYTHONHASHSEED", "0")
    main()
