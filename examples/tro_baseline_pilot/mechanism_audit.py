"""Passive profiling and independent replay of the existing atomic runtime."""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import random
import sys
from types import FrameType
from typing import Any, Iterator

from examples.paper_reproduction.repro.legacy_runtime import build_runtime
from examples.paper_reproduction.repro.legacy_runtime.agent import CompAgent
from examples.paper_reproduction.repro.legacy_runtime.env import SymbolicEnv
from examples.paper_reproduction.repro.legacy_runtime.nodes import SymbolicAction, SymbolicCondition

def snapshot(env: Any) -> dict[str, Any]:
    return dict(
        state=sorted(env.state), tick=env.step_count, comm=env.communication_times,
        queue=[dict(robot=a.id, task=(a.last_accept_task or a.current_task or {}).get("task_id"))
               for a in env.blackboard["task_agents_queue"]],
        belief={"success": sorted(env.blackboard["predict_condition"]["success"]),
                "fail": sorted(env.blackboard["predict_condition"]["fail"])},
        agents=[dict(robot=a.id, failed=a.is_fail, counter=a.act_cur_step,
                     last=a.last_action.name if a.last_action else None,
                     action=a.action.name if a.action else None,
                     task=a.current_task["task_id"] if a.current_task else None,
                     success=sorted(a.predict_condition["success"]),
                     fail=sorted(a.predict_condition["fail"])) for a in env.agents],
    )


class Observer:
    def __init__(self, env: Any):
        self.env = env
        self.events: list[dict[str, Any]] = []
        self.pending: dict[int, dict[str, Any]] = {}
        self.targets = {
            SymbolicAction.update.__code__: "action",
            SymbolicCondition.update.__code__: "condition",
            CompAgent.update_current_task.__code__: "publish",
            CompAgent.finish_current_task.__code__: "withdraw",
            CompAgent.step.__code__: "agent",
            SymbolicEnv.step.__code__: "round",
        }

    def profile(self, frame: FrameType, event: str, result: Any) -> None:
        kind = self.targets.get(frame.f_code)
        obj = frame.f_locals.get("self")
        if kind is None or event not in ("call", "return"):
            return
        env = obj if kind == "round" else getattr(obj, "env", None)
        if env is not self.env:
            return
        key = id(frame)
        if event == "call":
            self.pending[key] = dict(kind=kind, before=snapshot(env))
            return
        row = self.pending.pop(key)
        row["after"] = snapshot(env)
        if kind in ("action", "condition"):
            row.update(robot=obj.agent.id, name=obj.name, status=result.name)
        elif kind in ("agent", "publish", "withdraw"):
            row["robot"] = obj.id
        if kind == "round":
            row.update(agents_step=result[4], root_done=result[1])
        row["event"] = len(self.events)
        self.events.append(row)

    @contextmanager
    def observe(self) -> Iterator[None]:
        previous = sys.getprofile()
        if previous is not None:
            raise RuntimeError("an existing profiler is active")
        sys.setprofile(self.profile)
        try:
            yield
        finally:
            sys.setprofile(previous)


def remaining_plan(models: dict[str, Any], state: set[str], goal: set[str],
                   failed: set[int]) -> list[str] | None:
    frontier = deque([(frozenset(state), [])])
    seen = {frozenset(state)}
    while frontier:
        current, path = frontier.popleft()
        if goal <= current:
            return path
        if len(seen) > 10000:
            raise RuntimeError("solvability oracle budget exhausted")
        for name, action in models.items():
            if action["robot"] in failed or not set(action["pre"]) <= current:
                continue
            nxt = frozenset((current | set(action["add"])) - set(action["delete"]))
            if nxt not in seen:
                seen.add(nxt)
                frontier.append((nxt, path + [name]))
    return None


def verify_belief(snap: dict[str, Any], models: dict[str, Any]) -> None:
    success: set[str] = set()
    fail: set[str] = set()
    queued = set()
    for entry in snap["queue"]:
        robot, task = entry["robot"], entry["task"]
        assert robot not in queued, "duplicate queue owner"
        queued.add(robot)
        agent = snap["agents"][robot]
        assert set(agent["success"]) == success and set(agent["fail"]) == fail
        assert models[task]["robot"] == robot
        add, delete = set(models[task]["add"]), set(models[task]["delete"])
        success, fail = (success | add) - delete, (fail | delete) - add
    assert set(snap["belief"]["success"]) == success
    assert set(snap["belief"]["fail"]) == fail
    for agent in snap["agents"]:
        if agent["robot"] not in queued:
            assert set(agent["success"]) == success and set(agent["fail"]) == fail


def replay(report: dict[str, Any]) -> dict[str, Any]:
    if not __debug__:
        raise RuntimeError("replay validation requires Python without -O")
    models = report["models"]
    state = set(report["start"])
    goal = set(report["goal"])
    commits, starts, blocked, failures, rounds = [], [], [], [], []
    rs = comm = 0
    for index, event in enumerate(report["events"]):
        assert event["event"] == index
        kind, before, after = event["kind"], event["before"], event["after"]
        if kind in ("action", "condition", "publish", "withdraw"):
            assert set(before["state"]) == state, "discontinuous event state"
        if kind == "condition":
            agent = before["agents"][event["robot"]]
            expected = "SUCCESS" if event["name"] in (state | set(agent["success"])) else "FAILURE"
            assert event["status"] == expected, "condition result mismatch"
            assert before == after, "condition mutated runtime"
        elif kind == "action":
            name, robot = event["name"], event["robot"]
            model = models[name]
            assert model["robot"] == robot
            agent, new = before["agents"][robot], after["agents"][robot]
            assert not agent["failed"], "failed robot executed"
            wait = (set(model["pre"]) & set(agent["success"])) - state
            detail = dict(event=index, tick=after["tick"], robot=robot, name=name)
            if wait:
                assert event["status"] == "RUNNING" and before == after
                detail["wait"] = sorted(wait)
                blocked.append(detail)
            else:
                assert set(model["pre"]) <= state, "illegal real-state action start/progress"
                continuing = agent["last"] == name
                expected_counter = agent["counter"] + 1 if continuing else 0
                assert new["counter"] == expected_counter
                complete = continuing and expected_counter >= max(1, model["duration"]) - 1
                if not continuing:
                    starts.append(detail)
                if complete and new["failed"]:
                    assert event["status"] == "FAILURE"
                    assert report["fp"] > 0
                    witness = remaining_plan(models, state, goal,
                                             {a["robot"] for a in after["agents"] if a["failed"]})
                    detail["remaining_witness"] = witness
                    failures.append(detail)
                elif complete:
                    assert event["status"] == "RUNNING"
                    state = (state | set(model["add"])) - set(model["delete"])
                    commits.append(detail)
                else:
                    assert event["status"] == "RUNNING"
            assert set(after["state"]) == state, "action effect mismatch"
        elif kind in ("publish", "withdraw"):
            assert before["state"] == after["state"]
            verify_belief(after, models)
            before_queue, after_queue = before["queue"], after["queue"]
            robot = event["robot"]
            if kind == "withdraw":
                expected_queue = [q for q in before_queue if q["robot"] != robot]
                increment = int(expected_queue != before_queue)
            else:
                task = after["agents"][robot]["task"]
                expected_queue = before_queue + ([dict(robot=robot, task=task)] if task else [])
                increment = int(task is not None)
            assert after_queue == expected_queue
            assert after["comm"] - before["comm"] == increment
            comm += increment
        elif kind == "round":
            assert after["tick"] == len(rounds) + 1
            assert set(after["state"]) == state, "unexplained round state change"
            expected_rs = sum(a["action"] is not None for a in after["agents"] if not before["agents"][a["robot"]]["failed"])
            assert event["agents_step"] == expected_rs
            rs += expected_rs
            rounds.append(event)
            verify_belief(after, models)
    assert len(rounds) <= report["budget"]
    assert set(report["final"]["state"]) == state
    assert report["metrics"] == dict(ts=len(rounds), rs=rs, comm=comm)
    assert report["success"] == (goal <= state)
    assert not report["success"] or report["terminal"] == "goal"
    if report["terminal"] == "step_budget":
        assert len(rounds) == report["budget"] and not report["success"]
    return dict(verified=True, starts=starts, commits=commits, blocked=blocked,
                failures=failures, metrics=report["metrics"])


def audit(action_lists: Any, start: Any, goal: Any, *, share: bool,
          fp: float = 0.0, seed: int = 0, max_steps: int = 30,
          max_time: float = 60.0) -> dict[str, Any]:
    if max_steps <= 0 or max_time <= 0 or not 0 <= fp <= 1:
        raise ValueError("positive budgets and fp in [0,1] required")
    runtime = build_runtime(action_lists, start, goal, cost_aware=False, atom_is=share, max_time=max_time)
    assert runtime.plan_result is not None and runtime.plan_result.solved
    env = runtime.env
    env.reset()
    env.use_atom_subtask_chain = share
    env.action_fail_p = fp
    env.rng = random.Random(seed)
    observer = Observer(env)
    terminal = "goal" if set(goal) <= env.state else "step_budget"
    rs = 0
    with observer.observe():
        for _ in range(0 if terminal == "goal" else max_steps):
            obs, done, _, _, steps, _ = env.step()
            rs += steps
            if set(goal) <= obs:
                terminal = "goal"
                break
            if done:
                terminal = "runtime_done_without_goal"
                break
    report = dict(models={a.name: dict(robot=r, pre=sorted(a.pre), add=sorted(a.add),
                                      delete=sorted(a.del_set), duration=a.duration)
                          for r, actions in enumerate(action_lists) for a in actions},
                  start=sorted(start), goal=sorted(goal), share=share, fp=fp, seed=seed,
                  budget=max_steps, terminal=terminal, success=set(goal) <= env.state,
                  metrics=dict(ts=env.step_count, rs=rs, comm=env.communication_times),
                  final=snapshot(env), events=observer.events)
    report["replay"] = replay(report)
    return report

