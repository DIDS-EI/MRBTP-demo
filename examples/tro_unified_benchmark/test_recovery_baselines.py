"""Controls are validated on original models, without changing capability sets."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from examples.paper_reproduction.repro.legacy_runtime import build_runtime
from .audit_original_tasks import convert, instances
from .recovery_baselines import OriginalTree, execute, library_bt, regression_bt


class RecoveryControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = list(instances())

    def domain(self, index):
        name, lists, start, goal, cf, _ = self.specs[index]
        return convert(name, lists, start, goal), lists, cf, {a.name:a.duration for group in lists for a in group}

    def test_regression_repairs_with_surviving_warehouse_capabilities(self):
        domain, _, _, durations = self.domain(0)
        partial, evidence = regression_bt(domain, 0, 256)
        self.assertEqual(evidence["stop_reason"], "condition_limit")
        self.assertEqual(execute(domain, partial, domain.start, 0, durations)["terminal"], "no_policy_entry")
        for failed in range(4):
            bt, evidence = regression_bt(domain, failed, 512)
            report = execute(domain, bt, domain.start, failed, durations)
            self.assertTrue(report["success"])
            self.assertEqual(report["online_task_planner_calls"], 0)
            self.assertTrue(report["replay_verified"])
            self.assertEqual(evidence["stop_reason"], "exhausted")
            self.assertLessEqual(evidence["expanded_conditions"], 512)

    def test_plan_library_restores_preparation_after_walk_failure(self):
        domain, _, _, durations = self.domain(2)
        plan = tuple(f"{p}(agent-0,{obj})" for p,obj in (
            ("Walk","wine"), ("LeftGrab","wine"), ("Walk","cupcake"), ("RightGrab","cupcake"),
            ("Walk","kitchentable"), ("LeftPut","wine,kitchentable"), ("RightPut","cupcake,kitchentable")))
        bt, evidence = library_bt(domain, 0, [plan])
        start = next(a for a in domain.actions if a.name == plan[0]).apply(domain.start)
        with patch("examples.tro_baseline_pilot.external.FastDownward.solve", side_effect=AssertionError("online planner called")):
            report = execute(domain, bt, start, 0, durations)
        self.assertTrue(report["success"])
        self.assertEqual(evidence["rebound_plans"], 1)
        self.assertEqual(report["events"][0]["action"], "Walk(agent-1,wine)")
        self.assertTrue(all("agent-1" in e["action"] for e in report["events"]))

    def test_library_guards_generalize_beyond_exact_training_state(self):
        domain, _, _, durations = self.domain(0)
        plan = tuple(next(a.name for a in domain.actions if a.name.startswith(f"{pred}_{i}("))
                     for pred in ("OpenRoom","MovePackage") for i in range(4))
        bt, _ = library_bt(domain, 0, [plan])
        state = domain.start
        lookup = {a.name:a for a in domain.actions}
        for name in plan[:3]:
            state = lookup[name].apply(state)
        report = execute(domain, bt, state, 0, durations)
        self.assertTrue(report["success"])
        self.assertLess(report["actions"], len(plan))

    def test_subsequence_library_skips_nonprefix_completed_steps(self):
        domain, _, _, durations = self.domain(0)
        plan = tuple(next(a.name for a in domain.actions if a.name.startswith(f"{pred}_{i}("))
                     for pred in ("OpenRoom","MovePackage") for i in range(4))
        state = next(a for a in domain.actions if a.name == plan[3]).apply(domain.start)
        simple, _ = library_bt(domain, 0, [plan])
        stronger, _ = library_bt(domain, 0, [plan], allow_skips=True)
        self.assertFalse(execute(domain, simple, state, 0, durations)["success"])
        self.assertTrue(execute(domain, stronger, state, 0, durations)["success"])

    def test_missing_unique_open_capability_not_fabricated(self):
        domain, _, _, durations = self.domain(1)
        bt, _ = regression_bt(domain, 0, 128)
        report = execute(domain, bt, domain.start, 0, durations)
        self.assertFalse(report["success"])
        self.assertEqual(report["terminal"], "no_policy_entry")

    def test_original_failure_is_guard_entry_not_robot_order(self):
        domain, lists, cf, durations = self.domain(2)
        runtime = build_runtime(lists, domain.start, domain.goal, conflict_fn=cf, atom_is=False,
                                comp_is=False, max_time=5, max_expansions=20000)
        original = OriginalTree(domain, deepcopy(runtime.plan_result.btml_list), 0)
        report = execute(domain, original, domain.start, 0, durations)
        self.assertFalse(report["success"])
        self.assertEqual(report["terminal"], "no_policy_entry")
        self.assertEqual(report["actions"], 0)
        self.assertTrue(any(a.robot == 1 and not a.pre for a in domain.actions))
        self.assertEqual(original.trees[1].root.status.name, "FAILURE")

    def test_small_regression_budget_is_not_unsolvability(self):
        domain, _, _, durations = self.domain(2)
        bt, evidence = regression_bt(domain, 0, 1)
        report = execute(domain, bt, domain.start, 0, durations)
        self.assertEqual(evidence["stop_reason"], "condition_limit")
        self.assertEqual(report["terminal"], "no_policy_entry")
        self.assertNotIn("unreachable", report.values())


if __name__ == "__main__":
    unittest.main()
