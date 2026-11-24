"""Unit checks for the original-task audit, using only archived task models."""
import unittest
from unittest.mock import patch

from examples.paper_reproduction.repro.legacy_runtime import build_runtime
from .audit_original_tasks import (checked_step, continue_native, convert, instances,
                                   occurrence_search, replay_checkpoint, signature, snapshot)


class OriginalTaskAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = list(instances())

    def test_original_objects_and_capabilities_retained(self):
        name, lists, start, goal, _, provenance = self.inputs[2]
        domain = convert(name, lists, start, goal)
        self.assertEqual(len(provenance["task"]["objects"]), 11)
        self.assertEqual(domain.robots, 2)
        self.assertEqual(len(domain.actions), sum(map(len, lists)))
        self.assertFalse(any("available" in f or "spent_" in f
                             for a in domain.actions for f in a.pre | a.add | a.delete))

    def test_executor_normalization_keeps_hand_side(self):
        name, lists, start, goal, _, _ = self.inputs[2]
        domain = convert(name, lists, start, goal)
        models = {a.name:a for a in domain.actions}
        self.assertEqual(signature(models["RightGrab(agent-0,wine)"]),
                         signature(models["RightGrab(agent-1,wine)"]))
        self.assertNotEqual(signature(models["RightGrab(agent-0,wine)"]),
                            signature(models["LeftGrab(agent-0,wine)"]))

    def test_remaining_occurrences_do_not_transfer_held_object(self):
        name, lists, start, goal, _, _ = self.inputs[2]
        domain = convert(name, lists, start, goal)
        plan = tuple(f"{pred}(agent-0,{args})" for pred,args in (
            ("Walk","wine"), ("RightGrab","wine"), ("Walk","kitchentable"),
            ("RightPut","wine,kitchentable"), ("Walk","cupcake"),
            ("RightGrab","cupcake"), ("Walk","kitchentable"), ("RightPut","cupcake,kitchentable")))
        models = {a.name:a for a in domain.actions}
        state = start
        for name in plan[:2]:
            state = models[name].apply(state)
        result = occurrence_search(domain, state, plan, 2, 0, ordered=False)
        self.assertEqual(result["status"], "unreachable")
        self.assertIn("IsRightHolding(agent-0,wine)", state)
        self.assertNotIn("IsRightHolding(agent-1,wine)", state)

    def test_original_warehouse_dag_rebinds_all_single_failures(self):
        name, lists, start, goal, _, _ = self.inputs[0]
        domain = convert(name, lists, start, goal)
        plan = tuple(next(a.name for a in domain.actions if a.name.startswith(f"{pred}_{i}("))
                     for pred in ("OpenRoom", "MovePackage") for i in range(4))
        for failed in range(4):
            result = occurrence_search(domain, start, plan, 0, failed, ordered=True)
            self.assertEqual(result["status"], "solved")
            self.assertFalse(any(f"(agent-{failed})" in e["action"] for e in result["trace"]))

    def test_clone_retains_progress_and_rollout_does_not_mutate_original(self):
        _, lists, start, goal, cf, _ = self.inputs[0]
        domain = convert("warehouse", lists, start, goal)
        runtime = build_runtime(lists, start, goal, conflict_fn=cf, max_time=5,
                                max_expansions=5000, atom_is=False, comp_is=False)
        self.assertTrue(runtime.plan_result.solved)
        checked_step(runtime, domain)
        before = snapshot(runtime)
        with patch("examples.paper_reproduction.repro.legacy_runtime.runtime.plan", side_effect=AssertionError("unexpected planning")):
            clone = replay_checkpoint(runtime, domain, cf, 1)
            self.assertEqual(snapshot(clone), before)
            observed = replay_checkpoint(runtime, domain, cf, 1)
            checked_step(observed, domain)
            clone.env.step()
            self.assertEqual(snapshot(clone), snapshot(observed))
            result = continue_native(clone, domain, 0, horizon=20)
        self.assertEqual(snapshot(runtime), before)
        self.assertFalse(any(e["robot"] == 0 for e in result["transitions"]))
        self.assertTrue(clone.env.agents[0].is_fail)
        self.assertEqual(result["replans"], 0)

    def test_vh_observation_and_progress_replay_match_native_steps(self):
        name, lists, start, goal, cf, _ = self.inputs[2]
        domain = convert(name, lists, start, goal)
        runtime = build_runtime(lists, start, goal, conflict_fn=cf, max_time=5,
                                max_expansions=5000, atom_is=False, comp_is=False)
        self.assertTrue(runtime.plan_result.solved)
        with patch("examples.paper_reproduction.repro.legacy_runtime.runtime.plan", side_effect=AssertionError("unexpected planning")):
            observed = replay_checkpoint(runtime, domain, cf, 0)
            for _ in range(34):
                runtime.env.step()
                checked_step(observed, domain)
                self.assertEqual(snapshot(runtime), snapshot(observed))
            restored = replay_checkpoint(runtime, domain, cf, 34)
            self.assertEqual(snapshot(runtime), snapshot(restored))
            frozen = snapshot(runtime)
            continue_native(restored, domain, 0, horizon=20)
            self.assertEqual(snapshot(runtime), frozen)

    def test_occurrence_budget_is_not_unsolvability(self):
        name, lists, start, goal, _, _ = self.inputs[0]
        domain = convert(name, lists, start, goal)
        plan = tuple(next(a.name for a in domain.actions if a.name.startswith(f"{pred}_{i}("))
                     for pred in ("OpenRoom", "MovePackage") for i in range(4))
        result = occurrence_search(domain, start, plan, 0, 0, ordered=False, max_states=1)
        self.assertEqual(result["status"], "state_budget_unknown")


if __name__ == "__main__":
    unittest.main()
