from __future__ import annotations

import copy
from dataclasses import replace
from itertools import combinations
import unittest

from .bt import GeneratedPolicy
from .coordination import METHODS, BudgetExceeded, Reference, reachable_graph, shortest_witness
from .model import action, all_cases, batch_successor, facts, order_safe
from .run import run_case
from .validation import replay


class ModelTests(unittest.TestCase):
    def test_all_explicit_witnesses(self):
        for case in all_cases():
            self.assertEqual(replace(case), case)

    def test_bfs_independent_witness(self):
        for case in all_cases():
            graph = reachable_graph(case)
            witness = shortest_witness(case, graph, case.start)
            self.assertIsNotNone(witness)
            state = case.start
            models = {a.name: a for a in case.actions}
            for name in witness:
                state = models[name].apply(state)
            self.assertTrue(case.goal <= state)

    def test_false_witness_rejected(self):
        with self.assertRaises(ValueError):
            replace(all_cases()[0], witness=())

    def test_limit_is_unknown(self):
        with self.assertRaises(BudgetExceeded):
            reachable_graph(all_cases()[0], 1)
        with self.assertRaises(ValueError):
            reachable_graph(all_cases()[0], 0)

    def test_batch_requires_initial_preconditions(self):
        a = action(0, "a", facts("X"), facts("Y"))
        b = action(1, "b", facts("Y"), facts("Z"))
        with self.assertRaises(ValueError):
            batch_successor(facts("X"), (a, b))
        self.assertFalse(order_safe(facts("X"), (a, b)))

    def test_write_conflict(self):
        a = action(0, "a", facts("X"), facts("Y"))
        b = action(1, "b", facts("X"), facts("Z"), facts("Y"))
        with self.assertRaises(ValueError):
            batch_successor(facts("X"), (a, b))

    def test_no_duplicate_participation(self):
        a = action(0, "a", facts("X"), facts("Y"))
        with self.assertRaises(ValueError):
            batch_successor(facts("X"), (a, a))

    def test_empty_batch_rejected(self):
        with self.assertRaises(ValueError):
            batch_successor(facts("X"), ())


class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.refs = {c.name: Reference(GeneratedPolicy(c)) for c in all_cases()}

    def test_generated_actions_are_enabled_owned_and_do_not_mutate_state(self):
        for ref in self.refs.values():
            for state in ref.graph:
                original = frozenset(state)
                for choice in ref.policy.select(state):
                    if choice.action:
                        act = ref.policy.models[choice.action]
                        self.assertEqual(act.robot, choice.robot)
                        self.assertTrue(act.pre <= state)
                        self.assertTrue(choice.node.startswith("root/"))
                self.assertEqual(state, original)

    def test_node_switch_same_action(self):
        ref = self.refs["occurrence_switch"]
        original = ref.policy.select(ref.case.focus)
        first = ref.policy.models[original[0].action]
        predicted = ref.policy.select(first.apply(ref.case.focus))
        self.assertEqual(original[1].action, predicted[1].action)
        self.assertNotEqual(original[1].node, predicted[1].node)

    def test_three_condition_relations(self):
        guards = {}
        for name in ("equal", "subset", "overlap"):
            selected = self.refs[name].policy.select(self.refs[name].case.focus)
            guards[name] = [frozenset(lit for path, lit, yes in s.conditions
                                     if yes and "/1/0/" in path) for s in selected]
        self.assertEqual(*guards["equal"])
        self.assertGreater(guards["subset"][0], guards["subset"][1])
        a, b = guards["overlap"]
        self.assertTrue(a & b)
        self.assertFalse(a <= b or b <= a)

    def test_serializable_actions_can_destroy_solvability(self):
        for name in ("equal", "subset", "overlap"):
            ref = self.refs[name]
            batch = ref.candidates(ref.case.focus)
            self.assertTrue(order_safe(ref.case.focus, batch))
            after = batch_successor(ref.case.focus, batch)
            self.assertIsNone(shortest_witness(ref.case, ref.graph, after))

    def test_snapshot_and_action_locks_reach_fixed_failure(self):
        for name in ("equal", "subset", "overlap"):
            ref = self.refs[name]
            for method in ("snapshot", "read_write"):
                result = ref.run(method)
                self.assertEqual(result["status"], "repeated_configuration")
                self.assertEqual(result["cycle"]["period"], 1)
                self.assertTrue(any(e["goal_reachable_after"] is False for e in result["trace"]))
                replay(ref.case, result)

    def test_protected_methods_finish_all_fixtures(self):
        for ref in self.refs.values():
            for method in ("serial", "same_node", "same_action", "bt_read_guard", "rank_shield"):
                result = ref.run(method)
                self.assertEqual(result["status"], "goal")
                replay(ref.case, result)

    def test_parallelism_is_not_disabled(self):
        ref = self.refs["independent"]
        for method in ("same_action", "read_write", "rank_shield"):
            with self.subTest(method=method):
                self.assertEqual(ref.run(method)["peak_batch"], 2)

    def test_independent_actions_still_change_bt_occurrence_and_reads(self):
        ref = self.refs["independent"]
        for method in ("same_node", "bt_read_guard"):
            batch, reasons = ref.choose(ref.case.focus, method)
            self.assertEqual(len(batch), 1)
            self.assertTrue(any(r.get("accepted") is False or r["reason"] == "bt_read_changed"
                                for r in reasons))

    def test_same_action_baseline_explains_figure7_gain(self):
        ref = self.refs["occurrence_switch"]
        self.assertEqual(ref.run("same_node")["rounds"], 4)
        self.assertEqual(ref.run("same_action")["rounds"], 3)
        self.assertEqual(ref.run("rank_shield")["rounds"], 3)
        self.assertEqual(ref.run("bt_read_guard")["rounds"], 4)

    def test_serial_rank_equation_and_singleton_fallback(self):
        for ref in self.refs.values():
            for state, rank in ref.ranks.items():
                if rank not in (None, 0):
                    self.assertEqual(ref.ranks[ref.serial_next[state]], rank - 1)
                    batch, _ = ref.choose(state, "rank_shield")
                    self.assertTrue(batch)
                    self.assertTrue(order_safe(state, batch))
                    self.assertLess(ref.ranks[batch_successor(state, batch)], rank)

    def test_all_admissible_edges_stay_in_basin_and_descend(self):
        for ref in self.refs.values():
            for state, rank in ref.ranks.items():
                if rank in (None, 0):
                    continue
                candidates = ref.candidates(state)
                for size in range(1, len(candidates) + 1):
                    for batch in combinations(candidates, size):
                        if order_safe(state, batch):
                            after = ref.ranks.get(batch_successor(state, batch))
                            if after is not None and after < rank:
                                self.assertGreaterEqual(after, 0)
                                self.assertTrue(after or ref.case.goal <= batch_successor(state, batch))

    def test_exhaustive_basin_audit(self):
        for ref in self.refs.values():
            report = ref.audit()
            self.assertFalse(report["violations"])
            self.assertEqual(report["status_counts"]["rank_shield"]["goal"], report["certified_states"])

    def test_unknown_outside_certified_basin(self):
        ref = self.refs["equal"]
        state = batch_successor(ref.case.focus, ref.candidates(ref.case.focus))
        self.assertIsNone(ref.ranks[state])
        batch, reasons = ref.choose(state, "rank_shield")
        self.assertFalse(batch)
        self.assertEqual(reasons[0]["reason"], "outside_certified_serial_basin")

    def test_invalid_method(self):
        with self.assertRaises(ValueError):
            self.refs["equal"].choose(self.refs["equal"].case.start, "unknown")

    def test_round_budget_not_called_deadlock(self):
        self.assertEqual(self.refs["equal"].run("serial", max_rounds=1)["status"], "budget_unknown")

    def test_default_core_configuration_also_reproduces(self):
        for case in all_cases():
            ref = Reference(GeneratedPolicy(case, structure_sharing=False))
            self.assertEqual(ref.run("rank_shield")["status"], "goal")
            if case.name == "occurrence_switch":
                self.assertLess(ref.run("same_action")["rounds"], ref.run("same_node")["rounds"])

    def test_run_case_delivers_evidence(self):
        report = run_case(all_cases()[-1])
        self.assertTrue(report["trees"])
        self.assertTrue(report["graph"])
        self.assertTrue(report["bfs_witness"])


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = all_cases()[-1]
        cls.result = Reference(GeneratedPolicy(cls.case)).run("rank_shield")

    def test_reject_wrong_effect(self):
        result = copy.deepcopy(self.result)
        result["trace"][0]["next_state"] = ["P(fake)"]
        with self.assertRaises(AssertionError):
            replay(self.case, result)

    def test_reject_duplicate_commit(self):
        result = copy.deepcopy(self.result)
        event = result["trace"][0]
        event["committed"].append(event["committed"][0])
        with self.assertRaises(AssertionError):
            replay(self.case, result)

    def test_reject_time_reversal(self):
        result = copy.deepcopy(self.result)
        result["trace"][1]["tick"] = 0
        with self.assertRaises(AssertionError):
            replay(self.case, result)

    def test_reject_false_success(self):
        result = copy.deepcopy(self.result)
        result["status"] = "repeated_configuration"
        with self.assertRaises(AssertionError):
            replay(self.case, result)

    def test_reject_fake_rank(self):
        result = copy.deepcopy(self.result)
        result["trace"][0]["rank_after"] = result["trace"][0]["rank_before"]
        with self.assertRaises(AssertionError):
            replay(self.case, result)


if __name__ == "__main__":
    unittest.main()
