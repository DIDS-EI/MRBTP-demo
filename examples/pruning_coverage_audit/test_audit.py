from __future__ import annotations

from itertools import product
import json
import unittest
from unittest.mock import patch

from core.btp.base.planning_agent import PlanningAgent
from core.btp.multi_robot_basic import MABTP

from .audit import (Model, current_closure, exhaustive_two_atom, focused_cases,
                    oracle_winning, paper_loop, subsets)


class CoverageTests(unittest.TestCase):
    def test_complete_two_atom_action_pairs(self):
        result = exhaustive_two_atom()
        self.assertEqual(result["configurations"], 7776)
        self.assertEqual(result["state_coverage_comparisons"], 31104)
        self.assertEqual(result["mismatches"], 0)

    def test_literal_paper_self_pruning_is_not_current_failure(self):
        result = focused_cases()["paper_self_pruning"]
        self.assertEqual(result["paper_inclusive"]["status"], "unsolvable")
        self.assertTrue(result["paper_inclusive"]["trace"][1]["self_witness"])
        self.assertEqual(result["paper_strict"]["status"], "solved")
        self.assertIn(["P(x)"], result["current_retained"])

    def test_equal_guard_prunes_branch_but_not_goal_coverage(self):
        result = focused_cases()["branch_non_equivalence"]
        self.assertEqual(len(result["paper_alg1_actions"]), 2)
        self.assertEqual(len(result["current_alg1_actions"]), 1)
        self.assertTrue(result["reachable_goal_preserved"])
        self.assertNotEqual(*result["resource_outcomes"])

    def test_insert_time_witness_is_older_or_initial(self):
        p, q, g = (frozenset({f"{name}(x)"}) for name in ("P", "Q", "G"))
        models = (Model("Finish(x)", p, g, frozenset()),
                  Model("StrongerFinish(x)", p | q, g, frozenset()))
        agent = PlanningAgent([a.planning_action() for a in models], g)
        self.assertEqual([pc.action for pc in agent.one_step_expand(g)], ["Finish(x)"])
        self.assertIn(p, agent.expanded_condition_dict)
        self.assertNotIn(p | q, agent.expanded_condition_dict)

    def test_empty_goal_and_zero_step_success(self):
        goal = frozenset()
        planner = MABTP(start=frozenset(), structure_sharing=False)
        planner.planning(goal, [[]])
        self.assertEqual(planner.termination_reason, "start_reached")
        for strict in (False, True):
            result = paper_loop((), frozenset(), goal, strict=strict)
            self.assertEqual(result["status"], "solved")
            self.assertTrue(result["zero_step_guard"])

    def test_timeout_is_not_a_passed_closure(self):
        with patch.object(MABTP, "planning", autospec=True) as planning:
            def truncated(self, goal, action_lists):
                self.termination_reason = "max_time_limit"
            planning.side_effect = truncated
            with self.assertRaisesRegex(RuntimeError, "unknown"):
                current_closure((), frozenset({"G(x)"}), (0,))

    def test_start_specific_termination_matches_forward_oracle(self):
        atoms = ("A(x)", "B(x)")
        states = subsets(atoms)
        specifications = [(p, a, d) for p, a, d in product(states, repeat=3) if not a & d]
        for first, second in product(specifications, repeat=2):
            models = tuple(Model(f"Act{i}(x)", *spec)
                           for i, spec in enumerate((first, second)))
            actions = [[a.planning_action() for a in models]]
            for goal in states[1:]:
                truth = oracle_winning(models, states, goal)
                for start in states:
                    planner = MABTP(start=start, env=None, structure_sharing=False,
                                    queue_dedup=True, max_time_limit=30.0)
                    planner.planning(goal, actions)
                    self.assertIn(planner.termination_reason,
                                  ("start_reached", "frontier_exhausted"))
                    self.assertEqual(planner.termination_reason == "start_reached", start in truth)

    def test_focused_evidence_survives_json_roundtrip(self):
        record = focused_cases()
        self.assertEqual(json.loads(json.dumps(record)), record)


if __name__ == "__main__":
    unittest.main()
