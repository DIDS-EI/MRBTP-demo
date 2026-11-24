"""Rebinding regressions under the unchanged common execution contract."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from examples.concurrency_discrimination.model import Case, action, facts, minimal_domain_cases
from examples.tro_baseline_pilot.external import FastDownward
from .cases import Trial, build
from .controllers import Artifact, Repository
from .execution import replay, run
from .rebinding import METHOD, RebindingController, normalized

ROOT = Path(__file__).resolve().parents[2]


class RebindingContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(dir=ROOT / "outputs")
        cls.repository = Repository(FastDownward(timeout=5), Path(cls.tmp.name), 5)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def execute(self, trial):
        report = run(trial, METHOD, self.repository)
        self.assertEqual(report["replans"], 0)
        self.assertTrue(replay(trial, report)["verified"])
        return report

    def test_early_failure_rebinds_without_task_planning(self):
        trial = build(2, 2, 2, "free", 3, "single")
        with patch.object(self.repository, "get", wraps=self.repository.get) as get:
            report = self.execute(trial)
        self.assertTrue(report["success"])
        self.assertEqual(get.call_count, 1)
        cancelled = next(e for e in report["events"] if e["kind"] == "fault")["cancelled"]
        self.assertTrue(cancelled)
        self.assertFalse(any(e["kind"] == "finish" and e["flight"] in cancelled for e in report["events"]))

    def test_occurrences_reserved_once_during_flight(self):
        report = self.execute(build(2, 2, 2, "free", 3, "none"))
        self.assertTrue(report["success"])
        self.assertEqual(report["metrics"]["completed"], 4)
        self.assertEqual(report["metrics"]["started"], 4)

    def test_token_releases_concrete_owner_after_rebinding(self):
        report = self.execute(build(2, 2, 2, "token", 1, "single"))
        self.assertTrue(report["success"])
        for event in report["events"]:
            if event["kind"] == "start" and event["tick"] >= 1:
                self.assertEqual(event["flight"]["robot"], 1)
        self.assertIn("P(free)", report["final_state"])

    def test_committed_token_is_not_freed_by_owner_failure(self):
        trial = replace(build(2, 2, 2, "token", 1, "none"), disabled=(0,), fault_tick=2)
        report = self.execute(trial)
        self.assertFalse(report["success"])
        self.assertNotIn("P(free)", report["final_state"])
        self.assertEqual(replay(trial, report)["fault_oracle"]["status"], "unreachable")

    def test_missing_all_stage_holders_stalls_not_false_success(self):
        report = self.execute(build(2, 2, 2, "free", 1, "critical"))
        self.assertFalse(report["success"])
        self.assertEqual(report["terminal"], "stalled_unknown")
        self.assertEqual(replay(build(2, 2, 2, "free", 1, "critical"), report)["fault_oracle"]["status"], "unreachable")

    def test_different_preconditions_or_effects_are_not_same_executor_task(self):
        case = minimal_domain_cases()[0]
        controller = RebindingController(case, case.start, case.witness)
        serve = case.witness[-1]
        names = controller.candidates[-1]
        self.assertIn(serve, names)
        self.assertEqual(len(names), 2)
        self.assertFalse(any("Toast" in name for name in names))
        self.assertNotEqual(normalized(case.actions[1]), normalized(case.actions[5]))

    def test_candidate_and_dependency_tampering_rejected(self):
        trial = build(2, 2, 2, "token", 1, "single")
        original = self.execute(trial)
        for field in ("candidates", "predecessors", "token", "negative_token", "generation"):
            report = deepcopy(original)
            evidence = report["generations"][0]["evidence"]
            if field == "candidates":
                evidence[field] = [list(names) for names in evidence[field]]
                evidence[field][0] = ["missing_action"]
            elif field == "predecessors":
                evidence[field][0] = [999]
            elif field == "generation":
                extra = deepcopy(report["generations"][0])
                extra["generation"] = 1
                report["generations"].append(extra)
            else:
                event = next(e for e in report["events"] if e["kind"] == "start")
                index = -len(evidence["plan"]) if field == "negative_token" else 999
                event["flight"]["token"] = (index, event["flight"]["name"])
            with self.assertRaises((AssertionError, IndexError)):
                replay(trial, report)

    def test_repeated_occurrences_remain_distinct(self):
        pulse = action(0, "Pulse", facts("ready"), facts("a"))
        reset = action(0, "Reset", facts("a"), facts("b"), facts("a"))
        finish = action(0, "Finish", facts("a", "b"), facts("goal"))
        plan = (pulse.name, reset.name, pulse.name, finish.name)
        case = Case("repeated_rebinding_test", (pulse, reset, finish), facts("ready"), facts("goal"), plan,
                    facts("ready"), "controller regression only")
        controller = RebindingController(case, case.start, plan)
        state = case.start
        for index, name in enumerate(plan):
            token = controller.propose(0, state, state)
            self.assertEqual(token, (index, name))
            controller.admit(token)
            state = controller.models[name].apply(state)
            controller.commit(token)
        self.assertEqual(controller.done, {0, 1, 2, 3})

    def test_shared_artifact_still_charged_at_full_cost(self):
        trial = build(2, 2, 2, "free", 1, "none")
        artifact = self.repository.get("fd", trial.case, trial.case.start)
        report = self.execute(trial)
        self.assertEqual(report["costs"][0]["planning_seconds"], artifact.seconds)
        self.assertGreater(report["costs"][0]["construction_seconds"], 0)

    def test_initial_timeout_remains_unknown(self):
        trial = build(2, 2, 2, "free", 1, "single")
        with patch.object(self.repository, "get", return_value=Artifact("timeout_unknown", 0.1)):
            report = self.execute(trial)
        self.assertFalse(report["fault_exposed"])
        self.assertEqual(report["terminal"], "timeout_unknown")


if __name__ == "__main__":
    unittest.main()
