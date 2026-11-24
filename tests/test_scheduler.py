"""Deterministic regression tests for the prioritized switching scheduler sigma_rho."""

import contextlib
import io
import unittest

from core.btp import MRBTP
from tests.strips_helpers import F, Act, act, plan, run_free_running, solvable


# Appendix counterexample: a fixed robot priority (robot 1 first) livelocks
# between a and b; sigma_rho prefers the rank-0 branch of a3 in state {p}.
APPENDIX_ROBOTS = [
    [act("a", pre="p", add="q", dl="p"), act("b", pre="q", add="p", dl="q")],
    [act("a2", pre="q", add="h")],
    [act("a3", pre="p", add="h"), act("d", pre="r", add="p", dl="r")],
]

# Found by random search: free-running per-robot ticking livelocks because
# robot 1's always-valid r0a0 deletes w before robot 3 can use it.
LIVELOCK_ROBOTS = [
    [act("r0a0", add="su", dl="w")],
    [act("r1a0", pre="q", add="p", dl="uw"),
     act("r1a1", pre="q", add="hu"),
     act("r1a2", pre="tw", add="q")],
    [act("r2a0", pre="q", add="w", dl="uv"),
     act("r2a1", pre="w", add="qr"),
     act("r2a2", pre="s", add="w", dl="s")],
]
LIVELOCK_START = F("ru")


class AppendixCounterexampleTest(unittest.TestCase):
    def setUp(self):
        self.planner, self.sched = plan(APPENDIX_ROBOTS, start="r", goal="h")

    def test_ranks_follow_expansion_order(self):
        self.assertEqual(self.planner.expansion_order[F("h")], 0)
        ranks = {(b.agent_id, b.action): b.rank for b in self.sched.branches}
        self.assertEqual(ranks[(1, "a2")], 0)
        self.assertEqual(ranks[(2, "a3")], 0)
        self.assertEqual(ranks[(0, "a")], 1)
        self.assertEqual(ranks[(2, "d")], 2)

    def test_goal_branch_preferred_over_cross_robot_loop(self):
        self.assertEqual(self.sched.select(F("p")).action, "a3")
        self.assertEqual(self.sched.select(F("q")).action, "a2")

    def test_reaches_goal(self):
        result = self.sched.run_symbolic(F("r"))
        self.assertTrue(result.success)
        self.assertEqual([d.branch.action for d in result.dispatches], ["d", "a3"])


class FreeRunningLivelockTest(unittest.TestCase):
    def setUp(self):
        self.planner, self.sched = plan(LIVELOCK_ROBOTS, start=LIVELOCK_START, goal="h")

    def test_problem_is_solved_by_planner(self):
        self.assertTrue(solvable(LIVELOCK_ROBOTS, LIVELOCK_START, "h"))
        self.assertTrue(self.sched.in_region_of_attraction(LIVELOCK_START))

    def test_free_running_execution_livelocks(self):
        outcome, trace = run_free_running(self.planner, LIVELOCK_START)
        self.assertEqual(outcome, "livelock")
        self.assertEqual(trace[:4], ["r0a0", "r2a2", "r0a0", "r2a2"])

    def test_sigma_rho_reaches_goal_with_decreasing_rank(self):
        result = self.sched.run_symbolic(LIVELOCK_START)
        self.assertTrue(result.success, result.reason)
        mus = [self.sched.min_valid_rank(d.state_before) for d in result.dispatches]
        self.assertEqual(mus, sorted(set(mus), reverse=True))
        self.assertLessEqual(len(result.dispatches), mus[0] + 1)


class SchedulerEdgeCaseTest(unittest.TestCase):
    def setUp(self):
        _, self.sched = plan(APPENDIX_ROBOTS, start="r", goal="h")

    def test_dispatches_nothing_when_goal_holds(self):
        self.assertIsNone(self.sched.select(F("hp")))
        result = self.sched.run_symbolic(F("hp"))
        self.assertTrue(result.success)
        self.assertEqual(result.dispatches, [])

    def test_dispatches_nothing_outside_region_of_attraction(self):
        self.assertFalse(self.sched.in_region_of_attraction(F("u")))
        result = self.sched.run_symbolic(F("u"))
        self.assertFalse(result.success)
        self.assertEqual(result.reason, "no_valid_branch")


class StructureSharingTest(unittest.TestCase):
    """Branches attached by template replay must be visible to sigma_rho."""

    def test_replayed_branches_are_scheduled(self):
        robots = [
            [Act(f"Prep(agent-{i})", F(), F({"Ready"}), F()),
             Act(f"Finish(agent-{i})", F({"Ready"}), F({"Done"}), F({"Ready"}))]
            for i in range(3)
        ]
        planner, sched = plan(robots, start=F(), goal=F({"Done"}), structure_sharing=True)
        self.assertGreater(planner.shared_expansion_hits, 0)
        self.assertEqual({b.agent_id for b in sched.branches}, {0, 1, 2})
        result = sched.run_symbolic(F())
        self.assertTrue(result.success)
        self.assertEqual([d.branch.action for d in result.dispatches],
                         ["Prep(agent-0)", "Finish(agent-0)"])


class FacadeTest(unittest.TestCase):
    def test_mrbtp_build_scheduler(self):
        with contextlib.redirect_stdout(io.StringIO()):
            mrbtp = MRBTP(env=None, goal=F("h"), start=LIVELOCK_START,
                          action_lists=LIVELOCK_ROBOTS, num_agent=3)
            mrbtp.planning()
        self.assertTrue(mrbtp.build_scheduler().run_symbolic(LIVELOCK_START).success)


if __name__ == "__main__":
    unittest.main()
