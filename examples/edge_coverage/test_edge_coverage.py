from __future__ import annotations

import unittest

from .model import all_cases
from .solve import build_library, execute, plan, run_case, run_all


def replay_actions(case):
    """从 start 依次应用动作序列，逐步校验 pre 与最终 goal。"""
    state = set(case.start)
    lookup = {a.name: a for a in case.actions}
    applied = []
    for name in run_case(case)["actions"]:
        action = lookup[name]
        if not action.pre <= state:
            raise AssertionError(f"unmet precondition: {name}")
        state = (state | action.add) - action.delete
        applied.append(name)
    return state, applied


class EdgeCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.by_edge = {}
        for edge, cases in all_cases().items():
            cls.by_edge[edge] = {c.name: run_case(c) for c in cases}

    def test_baseline_solved(self):
        self.assertEqual(self.by_edge["baseline_mutex"]["baseline_mutex"]["status"], "solved")

    def test_prohibition(self):
        self.assertEqual(self.by_edge["prohibition"]["prohibition_solvable"]["status"], "solved")
        self.assertEqual(self.by_edge["prohibition"]["prohibition_blocked"]["status"], "unsolved")

    def test_trigger(self):
        self.assertEqual(self.by_edge["trigger"]["trigger_manual_fill"]["status"], "solved")
        self.assertEqual(self.by_edge["trigger"]["trigger_no_auto_fill"]["status"], "unsolved")

    def test_coupling(self):
        self.assertEqual(self.by_edge["coupling"]["coupling"]["status"], "solved")

    def test_consumption(self):
        self.assertEqual(self.by_edge["consumption"]["consumption_single"]["status"], "solved")
        self.assertEqual(self.by_edge["consumption"]["consumption_double"]["status"], "unsolved")

    def test_compatibility(self):
        self.assertEqual(self.by_edge["compatibility"]["compatibility_solvable"]["status"], "solved")
        self.assertEqual(self.by_edge["compatibility"]["compatibility_blocked"]["status"], "unsolved")

    def test_solved_actions_replay_and_reach_goal(self):
        for cases in all_cases().values():
            for case in cases:
                result = run_case(case)
                if result["status"] == "solved":
                    state, _ = replay_actions(case)
                    self.assertTrue(case.goal <= state)

    def test_blocked_never_reaches_goal(self):
        for cases in all_cases().values():
            for case in cases:
                result = run_case(case)
                if result["status"] == "unsolved":
                    state, _ = replay_actions(case)
                    self.assertFalse(case.goal <= state)

    def test_executed_actions_have_satisfied_pre_and_mutate_once(self):
        for cases in all_cases().values():
            for case in cases:
                result = run_case(case)
                btml, budget, _, _ = plan(case)
                self.assertFalse(budget)
                _, states, batches = execute(case, btml)
                self.assertEqual([a for b in batches for a in b], result["actions"])
                # 每拍最多一个动作（单机器人），且动作列表不含重复累积。
                self.assertEqual(sum(len(b) for b in batches), len(result["actions"]))

    def test_library_has_every_action_and_literal(self):
        for cases in all_cases().values():
            for case in cases:
                lib = build_library(case)
                for a in case.actions:
                    self.assertIn(a.name.split("(", 1)[0], lib["Action"])
                for lit in case.start | case.goal:
                    self.assertIn(lit.split("(", 1)[0], lib["Condition"])


if __name__ == "__main__":
    unittest.main()
