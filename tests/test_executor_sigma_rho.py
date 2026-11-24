"""Executor integration tests for the sigma_rho execution mode."""

from __future__ import annotations

import contextlib
import io
import random
import unittest
from types import SimpleNamespace

from app.executor import _SigmaRhoRuntime, execute
from app.planner import plan_behavior_trees
from app.scenario import smoke_scenario
from core.behavior_tree import Status
from core.btp.scheduler import Branch, PrioritizedSwitchingScheduler


def _run_smoke_sigma(seed: int = 6, max_steps: int = 250):
    scenario = smoke_scenario(num_agent=2)
    with contextlib.redirect_stdout(io.StringIO()):
        random.seed(seed)
        env = scenario.build_env(render=False)

        # Make the test deterministic and solvable: start both robots in the
        # key's room so at least one branch is valid at t=0.
        key_room = env.get_room_index(env.id2obj["key-0"].cur_pos)
        free_cells = [c for c in env.room_cells[key_room] if env.grid.get(*c) is None]
        if len(free_cells) < len(env.agents):
            raise RuntimeError("Not enough free cells to place test agents.")
        for i, agent in enumerate(env.agents):
            agent.position = free_cells[i]
            agent.direction = 0

        plan = plan_behavior_trees(
            env,
            scenario,
            optimal=True,
            use_composite_actions=True,
            verbose=False,
        )
        random.seed(seed)
        result = execute(
            env,
            plan,
            share_belief=True,            # sigma_rho will force-disable this
            execution_mode="sigma_rho",
            max_steps=max_steps,
            print_ticks=False,
        )
    return plan, result


class SigmaRhoExecutorTest(unittest.TestCase):
    def test_sigma_rho_smoke_reaches_goal(self):
        _, result = _run_smoke_sigma()
        self.assertTrue(result.success)
        self.assertEqual(result.execution_mode, "sigma_rho")
        self.assertEqual(result.termination, "goal")

    def test_sigma_rho_serializes_agent_actions(self):
        _, result = _run_smoke_sigma()
        self.assertGreater(len(result.history), 0)

        observed_non_idle = False
        for step in result.history:
            non_idle = [
                tick for tick in step.ticks if tick.action_name not in {"done", "None"}
            ]
            if non_idle:
                observed_non_idle = True
            self.assertLessEqual(
                len(non_idle),
                1,
                f"More than one agent acted at step {step.step}: {non_idle}",
            )
        self.assertTrue(observed_non_idle, "Expected at least one non-idle action")

    def test_sigma_rho_dispatch_matches_scheduler_choice(self):
        plan, result = _run_smoke_sigma()
        self.assertGreater(len(result.dispatches), 0)

        for dispatch in result.dispatches:
            expected = plan.scheduler.select(dispatch.state_before)
            self.assertIsNotNone(expected)
            self.assertEqual(dispatch.branch.priority, expected.priority)
            self.assertEqual(dispatch.branch.action, expected.action)


class _LiteralCondition:
    def __init__(self, *args):
        self.args = args
        self.name = (
            f"{self.__class__.__name__}({','.join(self.args)})"
            if self.args
            else f"{self.__class__.__name__}()"
        )
        self.agent = None
        self.env = None

    def bind_agent(self, agent):
        self.agent = agent
        self.env = agent.env

    def update(self):
        return Status.SUCCESS if self.name in self.env.state else Status.FAILURE


class G1(_LiteralCondition):
    pass


class G2(_LiteralCondition):
    pass


class Goal(_LiteralCondition):
    pass


class Never(_LiteralCondition):
    pass


class _LiteralAction:
    def __init__(self, *args):
        self.args = args
        self.name = (
            f"{self.__class__.__name__}({','.join(self.args)})"
            if self.args
            else f"{self.__class__.__name__}()"
        )
        self.agent = None
        self.env = None

    def bind_agent(self, agent):
        self.agent = agent
        self.env = agent.env


class FailThenSwitch(_LiteralAction):
    def update(self):
        self.agent.action = "fail"
        self.env.state.discard("G1(agent-0)")
        self.env.state.add("G2(agent-0)")
        return Status.FAILURE


class DropGuard(_LiteralAction):
    def update(self):
        self.agent.action = "drop_guard"
        self.env.state.discard("G1(agent-0)")
        self.env.state.add("G2(agent-0)")
        return Status.RUNNING


class ReachGoal(_LiteralAction):
    def update(self):
        self.agent.action = "reach_goal"
        self.env.state.add("Goal(agent-0)")
        return Status.RUNNING


class _FakeAgent:
    def __init__(self, env, behavior_lib):
        self.env = env
        self.id = 0
        self.behavior_lib = behavior_lib
        self.action = None


class _FakeEnv:
    def __init__(self, state, action_lib):
        self.state = set(state)
        self.step_count = 0
        behavior_lib = {
            "Condition": {"G1": G1, "G2": G2, "Goal": Goal, "Never": Never},
            "Action": action_lib,
        }
        self.agents = [_FakeAgent(self, behavior_lib)]


class SigmaRhoRuntimeReleaseTest(unittest.TestCase):
    def _runtime(self, *, state, branches, action_lib, goal):
        env = _FakeEnv(state, action_lib)
        scheduler = PrioritizedSwitchingScheduler(goal=goal, branches=branches)
        plan = SimpleNamespace(
            start_state=frozenset(state),
            btml_list=[],
            planner_termination="start_reached",
        )
        return _SigmaRhoRuntime(env=env, plan=plan, scheduler=scheduler)

    def test_releases_failed_branch_and_reselects(self):
        runtime = self._runtime(
            state={"G1(agent-0)"},
            goal={"Goal(agent-0)"},
            action_lib={
                "FailThenSwitch": FailThenSwitch,
                "ReachGoal": ReachGoal,
            },
            branches=[
                Branch(
                    guard=frozenset({"G1(agent-0)"}),
                    action="FailThenSwitch(agent-0)",
                    target=frozenset({"Never(agent-0)"}),
                    agent_id=0,
                    rank=0,
                    position=0,
                ),
                Branch(
                    guard=frozenset({"G2(agent-0)"}),
                    action="ReachGoal(agent-0)",
                    target=frozenset({"Goal(agent-0)"}),
                    agent_id=0,
                    rank=1,
                    position=1,
                ),
            ],
        )

        done, stuck, _ = runtime.step(0)
        self.assertFalse(done)
        self.assertFalse(stuck)
        done, stuck, _ = runtime.step(1)
        self.assertTrue(done)
        self.assertFalse(stuck)
        self.assertEqual(
            [d.branch.action for d in runtime.dispatches],
            ["FailThenSwitch(agent-0)", "ReachGoal(agent-0)"],
        )

    def test_releases_running_branch_when_guard_drops(self):
        runtime = self._runtime(
            state={"G1(agent-0)"},
            goal={"Goal(agent-0)"},
            action_lib={"DropGuard": DropGuard, "ReachGoal": ReachGoal},
            branches=[
                Branch(
                    guard=frozenset({"G1(agent-0)"}),
                    action="DropGuard(agent-0)",
                    target=frozenset({"Never(agent-0)"}),
                    agent_id=0,
                    rank=0,
                    position=0,
                ),
                Branch(
                    guard=frozenset({"G2(agent-0)"}),
                    action="ReachGoal(agent-0)",
                    target=frozenset({"Goal(agent-0)"}),
                    agent_id=0,
                    rank=1,
                    position=1,
                ),
            ],
        )

        done, stuck, _ = runtime.step(0)
        self.assertFalse(done)
        self.assertFalse(stuck)
        done, stuck, _ = runtime.step(1)
        self.assertTrue(done)
        self.assertFalse(stuck)
        self.assertEqual(
            [d.branch.action for d in runtime.dispatches],
            ["DropGuard(agent-0)", "ReachGoal(agent-0)"],
        )


if __name__ == "__main__":
    unittest.main()
