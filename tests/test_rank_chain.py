"""Tests for the rank-chain invariant checked on every planned branch set."""

import unittest

from core.btp.rank_chain import (
    RankChainViolation, check_planner, rank_chain_stats, reset_rank_chain_stats,
    verify_rank_chain,
)
from tests.strips_helpers import GOAL, act, plan


class RankChainTest(unittest.TestCase):
    def test_valid_planners_pass_and_stats_grow(self):
        reset_rank_chain_stats()
        for kind in ("fifo", "optimal"):
            planner, sched = plan([[act("a", "p", "q"), act("b", "q", "h")]],
                                  {"p"}, GOAL, planner=kind)
            self.assertTrue(sched.in_region_of_attraction({"p"}))
            report = check_planner(planner, start={"p"}, solved=True)
            self.assertEqual(report.planner, type(planner).__name__)
            self.assertGreater(report.branches, 0)
            self.assertEqual(report.start_in_roa, True)
        stats = rank_chain_stats()
        self.assertEqual(stats["plans"], 4)  # 2 automatic + 2 explicit checks
        self.assertEqual(stats["solved_plans"], 4)

    def test_tampered_rank_is_rejected(self):
        planner, _ = plan([[act("a", "p", "q"), act("b", "q", "h")]], {"p"}, GOAL)
        ranks = dict(planner.expansion_order)
        ranks[GOAL] = 99
        with self.assertRaises(RankChainViolation):
            verify_rank_chain(planner, start={"p"}, solved=True, ranks=ranks)

    def test_tampered_regression_is_rejected(self):
        planner, _ = plan([[act("a", "p", "q"), act("b", "q", "h")]], {"p"}, GOAL)
        planner.planned_agent_list[0].branches = [
            (frozenset({"nonsense"}), "a", GOAL)
        ]
        with self.assertRaises(RankChainViolation):
            verify_rank_chain(planner, start={"p"}, solved=True)

    def test_missing_parent_is_rejected(self):
        planner, _ = plan([[act("a", "p", "q"), act("b", "q", "h")]], {"p"}, GOAL)
        ranks = dict(planner.expansion_order)
        target = frozenset({"q"})
        if target in ranks:
            ranks[target] = -1
            with self.assertRaises(RankChainViolation):
                verify_rank_chain(planner, start={"p"}, solved=True, ranks=ranks)

    def test_tampered_start_is_rejected(self):
        planner, _ = plan([[act("a", "p", "q"), act("b", "q", "h")]], {"p"}, GOAL)
        with self.assertRaises(RankChainViolation):
            verify_rank_chain(planner, start=set(), solved=True)


if __name__ == "__main__":
    unittest.main()
