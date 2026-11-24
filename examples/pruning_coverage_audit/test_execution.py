from __future__ import annotations

import copy
import json
import unittest
from unittest.mock import patch

from .execution import fixtures, replay, run, small_domain


class ExecutionTests(unittest.TestCase):
    def task(self, name):
        return next(t for t in fixtures() if t.name == name)

    def test_all_two_atom_solvable_starts_real_bt_success(self):
        result = small_domain()
        self.assertEqual(result["serial_results"], {"goal": 25125})
        self.assertEqual(result["rank_results"], {"goal": 16750})
        self.assertEqual(result["rank_action_mismatches"], 0)
        self.assertEqual(result["rank_non_decreases"], 0)
        self.assertEqual(result["failure_examples"], [])

    def test_persistent_duration_progress_does_not_false_cycle(self):
        task = self.task("sequential")
        result = run(task, duration=2)
        self.assertEqual(result["status"], "goal")
        self.assertEqual(result["rounds"], 4)
        self.assertEqual(result["commits"], 2)
        first = result["trace"][0]
        self.assertEqual(first["before"], first["after"])
        self.assertFalse(first["selected"][0]["ready"])
        self.assertTrue(any(n["progress"] == 1 for n in first["configuration"]["nodes"]))
        replay(task, result)

    def test_fixed_robot_order_serial_cycle_is_not_subset_specific(self):
        task = self.task("serial_priority_interference")
        for pruning in ("subset", "exact"):
            for terminal in ("running", "success"):
                result = run(task, (0, 1), pruning=pruning, action_terminal=terminal)
                self.assertEqual(result["status"], "cycle")
                self.assertTrue(result["coverage_start"])
                actions = [a for event in result["trace"] for a in event["committed"]]
                self.assertEqual(actions[:2], ["Convert(x)", "Refill(x)"])
                self.assertGreater(result["cycle"]["repeat"], result["cycle"]["first"])
                replay(task, result)

    def test_reverse_order_and_existing_rank_robot_tick_resolve_cycle(self):
        task = self.task("serial_priority_interference")
        self.assertEqual(run(task, (1, 0))["status"], "goal")
        for duration in (1, 2):
            result = run(task, mode="rank_robot", duration=duration)
            self.assertEqual(result["status"], "goal")
            self.assertEqual(result["rank_action_mismatches"], 0)
            self.assertEqual(result["rank_non_decreases"], 0)
            self.assertEqual(result["commits"], 2)
            replay(task, result)

    def test_only_snapshot_consumption_loses_reachability(self):
        task = self.task("snapshot_consumption")
        for priority in ((0, 1), (1, 0)):
            self.assertEqual(run(task, priority)["status"], "goal")
            result = run(task, priority, mode="snapshot")
            self.assertEqual(result["status"], "cycle")
            self.assertEqual(result["final_state"], ["L(x)", "R(x)"])
            self.assertEqual(len(result["trace"][0]["committed"]), 2)
            replay(task, result)

    def test_goal_stabilizes_to_every_root_success(self):
        result = run(self.task("heterogeneous_support"))
        self.assertEqual(result["terminal_probe"], dict(
            root_statuses=["SUCCESS", "SUCCESS"], additional_actions=[], state_unchanged=True))

    def test_budget_is_unknown_not_deadlock_or_unsolvable(self):
        result = run(self.task("sequential"), budget=1, duration=2)
        self.assertEqual(result["status"], "budget_unknown")
        self.assertIsNone(result["cycle"])

    def test_no_reachability_oracle_during_selection(self):
        with patch("examples.pruning_coverage_audit.execution.oracle_winning",
                   side_effect=AssertionError("oracle used online")):
            for mode in ("serial", "rank_robot", "snapshot"):
                run(self.task("serial_priority_interference"), mode=mode)

    def test_forged_subtree_configuration_or_terminal_rejected(self):
        task = self.task("snapshot_consumption")
        result = run(task, mode="snapshot")
        forged = copy.deepcopy(result)
        node = next(n for n in forged["trace"][0]["configuration"]["nodes"]
                    if "/sub" in n["address"])
        node["status"] = "FORGED"
        with self.assertRaises(AssertionError):
            replay(task, forged)
        forged = copy.deepcopy(result)
        forged["status"] = "goal"
        with self.assertRaises(AssertionError):
            replay(task, forged)
        replay(task, json.loads(json.dumps(result)))

    def test_forged_rank_expectation_or_progress_rejected(self):
        task = self.task("sequential")
        result = run(task, mode="rank_robot", duration=2)
        forged = copy.deepcopy(result)
        forged["trace"][0]["expected_action"] = "FORGED"
        with self.assertRaises(AssertionError):
            replay(task, forged)
        forged = copy.deepcopy(result)
        forged["rank_non_decreases"] = 1
        with self.assertRaises(AssertionError):
            replay(task, forged)


if __name__ == "__main__":
    unittest.main()
