"""Replay, transparency and evidence-tampering checks for mechanism traces."""
from __future__ import annotations

from copy import deepcopy
import sys
import unittest

from examples.paper_reproduction.repro.legacy_runtime import build_runtime

from .intention import fault_case, run_fault_takeover, semantic_cases
from .mechanism_audit import audit, replay


class MechanismAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = {}
        for name, actions, start, goal, _ in semantic_cases():
            if name in ("dedup_homogeneous", "parallel_unlock"):
                for share in (False, True):
                    cls.reports[name, share] = audit(actions, start, goal, share=share)

    def test_profile_does_not_change_plain_runtime_results(self):
        for name, actions, start, goal, _ in semantic_cases():
            if name not in ("dedup_homogeneous", "parallel_unlock"):
                continue
            runtime = build_runtime(actions, start, goal, atom_is=True, cost_aware=False)
            for share in (False, True):
                plain = runtime.run(atom_is=share, max_steps=30, seed=0)
                recorded = self.reports[name, share]
                self.assertEqual(recorded["metrics"], dict(ts=plain.ts, rs=plain.rs, comm=plain.comm))
                self.assertEqual(recorded["success"], plain.success)
                self.assertEqual(recorded["final"]["state"], sorted(runtime.env.state))
        self.assertIsNone(sys.getprofile())

    def test_walk_intention_advances_open_not_the_reverse(self):
        on = self.reports["parallel_unlock", True]["replay"]
        off = self.reports["parallel_unlock", False]["replay"]
        self.assertEqual([(e["tick"], e["name"]) for e in on["starts"]],
                         [(1, "Step(r1,Walk)"), (2, "Step(r0,Open)"), (3, "Step(r1,Get)")])
        self.assertIn((3, "Step(r0,Open)"), [(e["tick"], e["name"]) for e in off["starts"]])
        walk_commit = next(e for e in on["commits"] if e["name"] == "Step(r1,Walk)")
        open_start = next(e for e in on["starts"] if e["name"] == "Step(r0,Open)")
        self.assertLess(open_start["event"], walk_commit["event"])

    def test_blocked_atomic_action_publishes_no_new_task(self):
        report = self.reports["dedup_homogeneous", True]
        blocked = report["replay"]["blocked"]
        self.assertEqual(len(blocked), 1)
        event = report["events"][blocked[0]["event"]]
        self.assertIsNone(event["after"]["agents"][1]["task"])
        self.assertEqual(event["before"], event["after"])

    def test_update_thresholds_one_and_two_both_need_second_update(self):
        report = self.reports["dedup_homogeneous", True]
        for name in ("Step(r0,Open)", "Step(r1,Get)"):
            start = next(e for e in report["replay"]["starts"] if e["name"] == name)
            commit = next(e for e in report["replay"]["commits"] if e["name"] == name)
            self.assertEqual(commit["tick"] - start["tick"], 1)

    def test_fault_has_real_takeover_and_solvable_remaining_state(self):
        actions, start, goal, _ = fault_case()
        report = audit(actions, start, goal, share=True, fp=0.5, seed=1)
        self.assertTrue(report["success"])
        self.assertEqual(report["replay"]["failures"][0]["remaining_witness"],
                         ["Step(r2,Open)", "Step(r1,Get)"])
        self.assertEqual([e["name"] for e in report["replay"]["commits"]],
                         ["Step(r2,Open)", "Step(r1,Get)"])
        self.assertFalse(any(q["robot"] == 0 for q in report["final"]["queue"]))

    def test_exact_budget_and_unreachable_is_not_deadlock(self):
        report = run_fault_takeover(fp=1.0, seed=0, max_steps=4)["audit"]
        self.assertEqual(report["metrics"]["ts"], 4)
        self.assertEqual(sum(e["kind"] == "round" for e in report["events"]), 4)
        self.assertEqual(report["terminal"], "step_budget")
        self.assertIsNone(report["replay"]["failures"][-1]["remaining_witness"])
        self.assertEqual(report["final"]["queue"], [])

    def test_invalid_budget_is_rejected(self):
        for kwargs in (dict(max_steps=0), dict(fp=1.1), dict(max_time=0)):
            with self.assertRaises(ValueError):
                run_fault_takeover(**kwargs)

    def test_tampered_state_is_rejected(self):
        report = deepcopy(self.reports["parallel_unlock", True])
        index = report["replay"]["commits"][0]["event"]
        report["events"][index]["after"]["state"] = []
        with self.assertRaises(AssertionError):
            replay(report)

    def test_tampered_condition_is_rejected(self):
        report = deepcopy(self.reports["parallel_unlock", True])
        event = next(e for e in report["events"] if e["kind"] == "condition")
        event["status"] = "SUCCESS" if event["status"] != "SUCCESS" else "FAILURE"
        with self.assertRaises(AssertionError):
            replay(report)

    def test_tampered_belief_is_rejected(self):
        report = deepcopy(self.reports["parallel_unlock", True])
        event = next(e for e in report["events"] if e["kind"] == "publish")
        event["after"]["belief"]["success"] = ["P(fabricated)"]
        with self.assertRaises(AssertionError):
            replay(report)

    def test_tampered_metrics_are_rejected(self):
        report = deepcopy(self.reports["parallel_unlock", True])
        report["metrics"]["ts"] -= 1
        with self.assertRaises(AssertionError):
            replay(report)


if __name__ == "__main__":
    unittest.main()
