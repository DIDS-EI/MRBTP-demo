from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from examples.concurrency_discrimination.model import Case, action, facts
from .cases import build, episodes, witness_from
from .execution import METHODS, PlanController, choose_batch, run_episode
from .external import FastDownward, SearchResult, classify, export_pddl, validate_plan
from .run import observable, replay


class ModelsAndCompilation(unittest.TestCase):
    def test_all_witnesses_are_legal(self):
        for episode in episodes():
            validate_plan(episode.case, episode.case.start, episode.case.witness)
            self.assertIsNotNone(witness_from(episode.case, episode.case.start))

    def test_unknown_action_rejected(self):
        case = episodes()[0].case
        with self.assertRaises(ValueError):
            validate_plan(case, case.start, ("unknown",))

    def test_non_goal_plan_rejected(self):
        case = episodes()[0].case
        with self.assertRaises(ValueError):
            validate_plan(case, case.start, ())

    def test_pddl_mapping_is_bijective_and_keeps_all_robots(self):
        case = build("cross_support", 4).case
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "outputs") as path:
            root = Path(path)
            mapping = export_pddl(case, case.start, root)
            self.assertEqual(set(mapping.values()), {a.name for a in case.actions})
            data = json.loads((root / "mapping.json").read_text())
            self.assertEqual(len(set(data["facts"].values())), len(data["facts"]))
            self.assertIn("(:requirements :strips)", (root / "domain.pddl").read_text())
            self.assertIn("(not", (root / "domain.pddl").read_text())
            with self.assertRaises(FileExistsError):
                export_pddl(case, case.start, root)

    def test_repeated_action_occurrences_keep_identity(self):
        a = action(0, "A", facts("p"), facts("q"), facts("p"))
        b = action(0, "B", facts("q"), facts("p"), facts("q"))
        plan = (a.name, b.name, a.name)
        case = Case("repeat", (a, b), facts("p"), facts("q"), plan, facts("p"), "test")
        for use_bt in (False, True):
            controller = PlanController(case, case.start, plan, use_bt)
            state = case.start
            for index in range(3):
                proposals = controller.select(state)
                self.assertEqual(proposals[0][0], index)
                act = controller.models[proposals[0][1]]
                state = act.apply(state)
                controller.commit(proposals)
            self.assertEqual(controller.done, {0, 1, 2})
            self.assertFalse(controller.select(state))

    def test_independent_plan_keeps_parallelism(self):
        case = build("independent", 4).case
        for use_bt in (False, True):
            controller = PlanController(case, case.start, case.witness, use_bt)
            _, admitted, batch, _ = choose_batch(controller, case, case.start)
            self.assertEqual(len(batch), 1)
            controller.commit(admitted)
            state = batch[0].apply(case.start)
            _, admitted, batch, _ = choose_batch(controller, case, state)
            self.assertEqual(len(batch), 4)

    def test_resource_dependency_preserved(self):
        case = build("resource", 2).case
        controller = PlanController(case, case.start, case.witness, True)
        self.assertIn(1, controller.predecessors[3])
        self.assertIn(2, controller.predecessors[3])

    def test_returns_unknown_not_unreachable(self):
        for code in (1, 2, 3, 12, 20, 21, 22, 23, 24):
            self.assertIn("unknown", classify(code))
        self.assertEqual(classify(10), "unreachable")
        self.assertEqual(classify(11), "unreachable")
        self.assertEqual(classify(34), "error")

    def test_incorrect_timeout_rejected(self):
        with self.assertRaises(ValueError):
            FastDownward(timeout=0)


class RuntimeChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "outputs")
        self.root = Path(self.temp.name)
        self.solver = FastDownward()

    def tearDown(self):
        self.temp.cleanup()

    def test_real_external_plan_matches_bfs(self):
        for episode in episodes():
            result = self.solver.solve(episode.case, episode.case.start, self.root / episode.case.name)
            self.assertEqual(result.status, "solved")
            self.assertEqual(len(result.plan), len(witness_from(episode.case, episode.case.start)))

    def test_external_proves_unreachable(self):
        case = build("independent", 2).case
        result = self.solver.solve(case, facts("nowhere"), self.root / "no_solution")
        self.assertEqual(result.status, "unreachable")

    def test_explicit_initial_goal_check_without_external_process(self):
        case = replace(build("independent", 2).case, goal=frozenset())
        result = self.solver.solve(case, case.start, self.root / "empty")
        self.assertEqual(result.status, "solved")
        self.assertEqual(result.plan, ())
        self.assertIsNone(result.returncode)
        self.assertFalse(json.loads((self.root / "empty/command.json").read_text())["executed"])

    def test_three_groups_share_semantics(self):
        for episode in episodes():
            case = episode.case
            initial = self.solver.solve(case, case.start, self.root / case.name / "fd")
            results = {m: run_episode(episode, m, self.solver, self.root / case.name / m, initial) for m in METHODS}
            for result in results.values():
                self.assertEqual(result["status"], "goal")
                replay(episode, result)
            self.assertEqual(observable(results["fd_native_dag"]), observable(results["fd_plan_bt"]))

    def test_takeover_executes_recovery_not_only_planning(self):
        episode = build("takeover", 3)
        initial = SearchResult("solved", episode.case.witness, 0.01, 0, 0, "test")
        for method in METHODS:
            result = run_episode(episode, method, self.solver, self.root / method, initial)
            replay(episode, result)
            self.assertEqual(result["status"], "goal")
            self.assertTrue(any("Step(r2,Provide)" in e.get("committed", ()) for e in result["trace"]))
            if method != METHODS[0]:
                self.assertEqual(result["replans"], 1)
                self.assertEqual(result["successful_replans"], 1)

    def test_failed_replan_is_counted_and_charged(self):
        episode = build("takeover", 3)
        initial = SearchResult("solved", episode.case.witness, 0.1, 0, 0, "test")
        def timeout(*args):
            time.sleep(0.01)
            return SearchResult("timeout_unknown", (), 0.01, None, None, "mocked")
        with patch.object(self.solver, "solve", side_effect=timeout):
            result = run_episode(episode, "fd_plan_bt", self.solver, self.root / "failed", initial)
        self.assertEqual(result["status"], "timeout_unknown")
        self.assertEqual(result["replans"], 1)
        self.assertEqual(result["successful_replans"], 0)
        self.assertGreaterEqual(result["costs"]["recovery_including_construction_seconds"], 0.01)
        replay(episode, result)

    def test_initial_failure_keeps_per_method_record(self):
        episode = episodes()[0]
        initial = SearchResult("timeout_unknown", (), 0.5, None, None, "mocked")
        for method in METHODS[1:]:
            result = run_episode(episode, method, self.solver, self.root / method, initial)
            self.assertEqual(result["status"], "timeout_unknown")
            self.assertEqual(result["costs"]["initial_planning_seconds"], 0.5)
            replay(episode, result)

    def test_mrbtp_timeout_is_not_whole_experiment_abort(self):
        with patch("examples.tro_baseline_pilot.execution.MRBTPController",
                   side_effect=RuntimeError("MRBTP planning budget exceeded; result is unknown")):
            result = run_episode(episodes()[0], METHODS[0], self.solver, self.root / "timeout", None)
        self.assertEqual(result["status"], "timeout_unknown")
        replay(episodes()[0], result)

    def test_reject_duplicate_effect_and_false_success(self):
        episode = episodes()[0]
        initial = SearchResult("solved", episode.case.witness, 0.01, 0, 0, "test")
        result = run_episode(episode, "fd_plan_bt", self.solver, self.root / "valid", initial)
        bad = copy.deepcopy(result)
        bad["trace"][0]["committed"].append(bad["trace"][0]["committed"][0])
        with self.assertRaises(AssertionError):
            replay(episode, bad)
        bad = copy.deepcopy(result)
        bad["final_state"] = []
        with self.assertRaises(AssertionError):
            replay(episode, bad)

    def test_reject_missing_disturbance(self):
        episode = build("takeover", 3)
        initial = SearchResult("solved", episode.case.witness, 0.01, 0, 0, "test")
        result = run_episode(episode, "fd_plan_bt", self.solver, self.root / "takeover", initial)
        result["trace"][1]["external"] = None
        with self.assertRaises(AssertionError):
            replay(episode, result)


if __name__ == "__main__":
    unittest.main()
