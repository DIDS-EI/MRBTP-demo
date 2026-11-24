"""Seeded randomized regression tests for soundness/completeness under sigma_rho.

Each test plans thousands of small random STRIPS problems and checks the
claims of the paper appendix on the code's own trees:
  * completeness: every solvable problem is solved by the planner;
  * soundness: from every state of R_Phi, sigma_rho reaches the goal within
    mu(s) + 1 dispatches, and mu strictly decreases with every dispatch.
"""

import random
import unittest

from tests.strips_helpers import GOAL, all_states, plan, random_problem, run_free_running, solvable

N_PROBLEMS = 6000
N_FULL_ROA_PROBLEMS = 300


class RandomizedSigmaRhoTest(unittest.TestCase):
    def assert_sound_from(self, sched, start, label):
        result = sched.run_symbolic(start)
        self.assertTrue(result.success, f"{label}: {result.reason} from {sorted(start)}")
        mus = [sched.min_valid_rank(d.state_before) for d in result.dispatches]
        for before, after in zip(mus, mus[1:]):
            self.assertLess(after, before, f"{label}: rank did not decrease")
        if mus:
            self.assertLessEqual(len(mus), mus[0] + 1, label)

    def check_planner(self, planner_kind, seed, single_expand=False, check_complete=True):
        rng = random.Random(seed)
        solved = 0
        for k in range(N_PROBLEMS):
            robots, start = random_problem(rng)
            if GOAL <= start:
                continue
            _, sched = plan(robots, start, GOAL, planner=planner_kind,
                            single_expand=single_expand)
            label = f"{planner_kind} seed={seed} problem={k}"
            if check_complete and solvable(robots, start, GOAL):
                self.assertTrue(sched.in_region_of_attraction(start),
                                f"{label}: solvable but not solved")
            if sched.in_region_of_attraction(start):
                solved += 1
                self.assert_sound_from(sched, start, label)
        self.assertGreater(solved, N_PROBLEMS // 5)

    def test_fifo_planner(self):
        self.check_planner("fifo", seed=0)

    def test_optimal_planner(self):
        self.check_planner("optimal", seed=1)

    def test_optimal_planner_single_expand(self):
        # Division-of-labour expansion drops alternatives by design, so only
        # soundness is claimed for it.
        self.check_planner("optimal", seed=2, single_expand=True, check_complete=False)

    def test_whole_region_of_attraction(self):
        rng = random.Random(3)
        checked = 0
        while checked < N_FULL_ROA_PROBLEMS:
            robots, start = random_problem(rng)
            if GOAL <= start:
                continue
            _, sched = plan(robots, start, GOAL)
            if not sched.in_region_of_attraction(start):
                continue
            checked += 1
            for s in all_states():
                if sched.in_region_of_attraction(s):
                    self.assert_sound_from(sched, s, f"roa problem={checked}")

    def test_sample_still_discriminates_free_running_execution(self):
        """The seed-0 sample contains free-running failures that sigma_rho fixes."""
        rng = random.Random(0)
        failures = 0
        for _ in range(N_PROBLEMS):
            robots, start = random_problem(rng)
            if GOAL <= start:
                continue
            planner, sched = plan(robots, start, GOAL)
            if not sched.in_region_of_attraction(start):
                continue
            outcome, _ = run_free_running(planner, start)
            if outcome != "goal":
                failures += 1
                self.assertTrue(sched.run_symbolic(start).success)
        self.assertGreater(failures, 0)


if __name__ == "__main__":
    unittest.main()
