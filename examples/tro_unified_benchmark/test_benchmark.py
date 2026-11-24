"""Contract regressions; fixtures are selected from the fixed factorial matrix."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from examples.tro_baseline_pilot.external import FastDownward
from .cases import build, matrix
from .controllers import Artifact, Repository, generate
from .execution import METHODS, run, replay

ROOT = Path(__file__).resolve().parents[2]


class BenchmarkContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / "outputs").mkdir(exist_ok=True)
        cls.tmp = tempfile.TemporaryDirectory(dir=ROOT / "outputs")
        cls.repository = Repository(FastDownward(timeout=5), Path(cls.tmp.name), 5)
        cls.trials = {name: build(2, 2, 2, coupling, duration, fault)
                      for name, coupling, duration, fault in (
                          ("plain", "free", 1, "none"),
                          ("fault", "free", 3, "single"),
                          ("token", "token", 3, "none"),
                          ("unreachable", "free", 1, "critical"))}
        cls.results = {name:{m:run(t, m, cls.repository) for m in METHODS}
                       for name,t in cls.trials.items()}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_fixed_matrix_has_all_144_unique_cells(self):
        trials = matrix()
        self.assertEqual(len(trials), 144)
        self.assertEqual(len({t.case.name for t in trials}), 144)
        for trial in trials:
            self.assertEqual(set(trial.durations), {a.name for a in trial.case.actions})
            self.assertTrue(all(d > 0 for d in trial.durations.values()))

    def test_all_real_trajectories_pass_independent_replay(self):
        for name, variants in self.results.items():
            for report in variants.values():
                self.assertTrue(replay(self.trials[name], report)["verified"])

    def test_native_bt_equivalence_including_fault_and_unreachable(self):
        for variants in self.results.values():
            left, right = variants["fd_native_dag"], variants["fd_plan_bt"]
            self.assertEqual(left["events"], right["events"])
            self.assertEqual(left["terminal"], right["terminal"])

    def test_no_unnecessary_same_robot_plan_serialization(self):
        trial = build(2, 2, 1, "free", 1, "none")
        for method in ("fd_native_dag", "fd_plan_bt"):
            result = run(trial, method, self.repository)
            self.assertTrue(result["success"])
            self.assertEqual(result["finish_tick"], 3)

    def test_real_duration_and_no_effects_at_start(self):
        for report in self.results["fault"].values():
            for event in report["events"]:
                if event["kind"] == "finish":
                    self.assertEqual(event["tick"] - event["flight"]["start"], 3)
                if event["kind"] == "start":
                    self.assertEqual(event["flight"]["due"] - event["tick"], 3)

    def test_fault_preempts_due_finish_and_clears_intentions(self):
        trial = replace(self.trials["plain"], disabled=(0,), fault_tick=1)
        result = run(trial, "mrbtp_atomic_is", self.repository)
        fault = next(e for e in result["events"] if e["kind"] == "fault")
        cancelled = {f["id"] for f in fault["cancelled"]}
        self.assertTrue(cancelled)
        self.assertFalse(any(e["flight"]["id"] in cancelled for e in result["events"] if e["kind"] == "finish"))
        self.assertTrue(replay(trial, result)["verified"])
        for event in result["events"]:
            if event["kind"] == "start" and event["tick"] >= 1:
                self.assertNotIn("P(available0)", event["predicted"])

    def test_pending_actions_do_not_trigger_replanning(self):
        for report in self.results["token"].values():
            self.assertTrue(report["success"])
            self.assertEqual(report["replans"], 0)

    def test_fault_oracle_distinguishes_remaining_solvable_and_unreachable(self):
        for name, expected in (("fault", "solvable"), ("unreachable", "unreachable")):
            for report in self.results[name].values():
                oracle = replay(self.trials[name], report)["fault_oracle"]
                self.assertEqual(oracle["status"], expected)
                self.assertEqual(report["fault_exposed"], True)

    def test_initial_and_recovery_calls_fully_charged_to_each_method(self):
        results = self.results["fault"]
        for left, right in (("mrbtp_no_is", "mrbtp_atomic_is"), ("fd_native_dag", "fd_plan_bt")):
            self.assertEqual(results[left]["costs"][0]["planning_seconds"], results[right]["costs"][0]["planning_seconds"])
        self.assertGreater(results["fd_native_dag"]["replans"], 0)
        for report in results.values():
            self.assertEqual(report["metrics"]["planning_seconds"], sum(c["planning_seconds"] for c in report["costs"]))

    def test_replanning_resumes_dispatch_at_same_logical_boundary(self):
        report = self.results["fault"]["fd_native_dag"]
        repair = next(e for e in report["events"] if e["kind"] == "replan")
        started = next(e for e in report["events"] if e["kind"] == "start" and e["flight"]["generation"] == repair["generation"])
        self.assertEqual(repair["tick"], started["tick"])

    def test_shared_models_reuse_same_artifact_not_free_planning(self):
        a = self.repository.get("mr", self.trials["plain"].case, self.trials["plain"].case.start)
        b = self.repository.get("mr", self.trials["fault"].case, self.trials["fault"].case.start)
        self.assertIs(a, b)
        self.assertGreater(a.seconds, 0)

    def test_tiny_mr_watchdog_returns_unknown(self):
        trial = self.trials["plain"]
        artifact = generate(trial.case, trial.case.start, 0.001)
        self.assertEqual(artifact.status, "timeout_unknown")
        self.assertIsNone(artifact.payload)

    def test_initial_resource_failure_is_not_success_or_fault_recovery(self):
        with patch.object(self.repository, "get", return_value=Artifact("timeout_unknown", 0.1)):
            for method in METHODS:
                report = run(self.trials["fault"], method, self.repository)
                self.assertFalse(report["success"])
                self.assertFalse(report["fault_exposed"])
                self.assertEqual(report["metrics"]["planning_seconds"], 0.1)
                self.assertTrue(replay(self.trials["fault"], report)["verified"])

    def test_horizon_is_unknown_and_finishes_are_not_early(self):
        trial = self.trials["token"]
        report = run(trial, "fd_native_dag", self.repository, horizon=2)
        self.assertEqual(report["terminal"], "horizon_unknown")
        self.assertEqual(report["stopped_tick"], 2)
        self.assertFalse(report["success"])
        self.assertTrue(replay(trial, report)["verified"])

    def test_tampered_state_and_duration_and_metrics_are_rejected(self):
        original = self.results["plain"]["fd_native_dag"]
        for key in ("state", "duration", "metrics", "predecessor"):
            report = deepcopy(original)
            if key == "state":
                next(e for e in report["events"] if e["kind"] == "finish")["after"] = []
            elif key == "duration":
                next(e for e in report["events"] if e["kind"] == "start")["flight"]["due"] += 1
            elif key == "metrics":
                report["metrics"]["completed"] += 1
            else:
                first = next(e for e in report["events"] if e["kind"] == "start")
                report["generations"][0]["evidence"]["predecessors"][first["flight"]["token"][0]] = [999]
            with self.assertRaises(AssertionError, msg=key):
                replay(self.trials["plain"], report)

    def test_failure_cleanup_tampering_is_rejected(self):
        report = deepcopy(self.results["fault"]["mrbtp_atomic_is"])
        next(e for e in report["events"] if e["kind"] == "fault")["cancelled"] = []
        with self.assertRaises(AssertionError):
            replay(self.trials["fault"], report)

    def test_failed_replanning_is_counted_and_charged(self):
        trial = self.trials["fault"]
        initial = self.repository.get("fd", trial.case, trial.case.start)
        with patch.object(self.repository, "get", side_effect=[initial, Artifact("timeout_unknown", 0.3)]):
            report = run(trial, "fd_native_dag", self.repository)
        self.assertEqual(report["terminal"], "timeout_unknown")
        self.assertEqual(report["replans"], 1)
        self.assertEqual(len(report["costs"]), 2)
        self.assertEqual(report["costs"][-1]["planning_seconds"], 0.3)
        self.assertTrue(replay(trial, report)["verified"])

    def test_tiny_fd_deadline_returns_unknown(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "outputs") as tmp:
            repository = Repository(self.repository.solver, Path(tmp), 0.001)
            artifact = repository.get("fd", self.trials["plain"].case, self.trials["plain"].case.start)
            self.assertEqual(artifact.status, "timeout_unknown")
            self.assertEqual(artifact.payload, ())

    def test_initial_goal_needs_no_fault_exposure(self):
        trial = self.trials["fault"]
        trial = replace(trial, case=replace(trial.case, goal=frozenset()))
        for method in METHODS:
            report = run(trial, method, self.repository)
            self.assertTrue(report["success"])
            self.assertEqual(report["finish_tick"], 0)
            self.assertFalse(report["fault_exposed"])
            self.assertTrue(replay(trial, report)["verified"])

    def test_repeated_names_remain_distinct_occurrences(self):
        from examples.concurrency_discrimination.model import Case, action, facts
        from .controllers import FDController
        pulse = action(0, "Pulse", facts("ready"), facts("a"))
        reset = action(0, "Reset", facts("a"), facts("b"), facts("a"))
        finish = action(0, "Finish", facts("a", "b"), facts("goal"))
        plan = (pulse.name, reset.name, pulse.name, finish.name)
        case = Case("occurrence_unit_test", (pulse, reset, finish), facts("ready"),
                    facts("goal"), plan, facts("ready"), "controller regression only")
        for use_bt in (False, True):
            controller = FDController(case, case.start, plan, use_bt)
            state = case.start
            for index, name in enumerate(plan):
                token = controller.propose(0, state, state)
                self.assertEqual(token, (index, name))
                state = controller.models[name].apply(state)
                controller.commit(token)
            self.assertEqual(controller.done, {0, 1, 2, 3})
            self.assertIsNone(controller.propose(0, state, state))

    def test_program_error_is_not_swallowed_as_resource_unknown(self):
        with patch.object(self.repository, "get", side_effect=RuntimeError("program error")):
            with self.assertRaisesRegex(RuntimeError, "program error"):
                run(self.trials["plain"], "fd_native_dag", self.repository)


if __name__ == "__main__":
    unittest.main()
