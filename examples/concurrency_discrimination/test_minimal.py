from __future__ import annotations

import copy
from dataclasses import asdict
import json
import unittest
from unittest.mock import patch

from .bt import GeneratedPolicy
from .coordination import Reference, choose_local, reachable_graph, shortest_witness
from .model import all_cases, batch_successor, minimal_domain_cases, order_safe
from .online import replay_online, run_monitor_replan
from .run_minimal import run_minimal_case
from .validation import replay


class MinimalCasesTests(unittest.TestCase):
    def test_three_cases_and_explicit_witnesses(self):
        cases = minimal_domain_cases()
        self.assertEqual(len(cases), 3)
        for case in cases:
            graph = reachable_graph(case)
            self.assertIsNotNone(shortest_witness(case, graph, case.start))
            self.assertIn(case.focus, graph)
            for action in case.actions:
                self.assertFalse(action.add & action.delete)

    def test_complement_states_never_contradict(self):
        for case in minimal_domain_cases()[:2]:
            for state in reachable_graph(case):
                pairs = (("IsOpen(cabinet)", "IsClose(cabinet)"),
                         ("KnobOn(knob)", "KnobOff(knob)"),
                         ("BurnerOn(burner)", "BurnerOff(burner)"))
                for first, second in pairs:
                    self.assertFalse(first in state and second in state)

    def test_opening_forbidden_without_explicit_off(self):
        case = minimal_domain_cases()[0]
        opening = next(a for a in case.actions if "OpenCabinet" in a.name)
        state = case.focus - {"IsSwitchedOff(microwave)"}
        with self.assertRaises(ValueError):
            opening.apply(state)

    def test_compatibility_and_dynamic_slicing_required(self):
        case = minimal_domain_cases()[0]
        toast = next(a for a in case.actions if "ToastClosed" in a.name)
        self.assertIn("Compatible(bread,toaster)", toast.pre)
        self.assertIn("IsSliced(bread)", toast.pre)
        with self.assertRaises(ValueError):
            toast.apply(case.focus)

    def test_knob_updates_two_objects(self):
        case = minimal_domain_cases()[1]
        knob = next(a for a in case.actions if "TurnKnob" in a.name)
        after = knob.apply(case.focus)
        self.assertTrue({"KnobOn(knob)", "BurnerOn(burner)"} <= after)
        self.assertFalse({"KnobOff(knob)", "BurnerOff(burner)"} & after)

    def test_consuming_both_resources_is_irrecoverable(self):
        case = minimal_domain_cases()[2]
        policy = GeneratedPolicy(case, structure_sharing=False)
        ref = Reference(policy)
        batch = ref.candidates(case.focus)
        self.assertTrue(order_safe(case.focus, batch))
        after = batch_successor(case.focus, batch)
        self.assertIsNone(shortest_witness(case, ref.graph, after))

    def test_different_action_not_only_occurrence_change(self):
        for case in minimal_domain_cases()[:2]:
            policy = GeneratedPolicy(case, structure_sharing=False)
            original = policy.select(case.focus)
            first = policy.models[original[0].action]
            predicted = policy.select(first.apply(case.focus))
            self.assertIsNotNone(predicted[1].action)
            self.assertNotEqual(original[1].action, predicted[1].action)


class PriorityTests(unittest.TestCase):
    def test_reverse_runtime_order_does_not_renumber_or_replan(self):
        case = minimal_domain_cases()[0]
        policy = GeneratedPolicy(case, structure_sharing=False)
        ref = Reference(policy, priority=(1, 0))
        self.assertEqual([a.robot for a in ref.candidates(case.focus)], [1, 0])
        self.assertEqual([s.robot for s in policy.select(case.focus)], [0, 1])
        first = ref.candidates(case.focus)[0]
        self.assertEqual(ref.serial_next[case.focus], first.apply(case.focus))
        for state, rank in ref.ranks.items():
            if rank not in (None, 0):
                self.assertEqual(ref.ranks[ref.serial_next[state]], rank - 1)
        for method in ("serial", "same_action", "rank_shield"):
            replay(case, ref.run(method))

    def test_invalid_priority_rejected(self):
        policy = GeneratedPolicy(minimal_domain_cases()[0])
        with self.assertRaises(ValueError):
            Reference(policy, priority=(0, 0))
        with self.assertRaises(ValueError):
            choose_local(policy, policy.case.focus, "same_action", (0,))

    def test_local_rule_cannot_request_rank(self):
        policy = GeneratedPolicy(minimal_domain_cases()[0])
        with self.assertRaises(ValueError):
            choose_local(policy, policy.case.start, "rank_shield", (0, 1))


class OnlineTests(unittest.TestCase):
    def test_zero_oracle_calls_and_independent_policy_cache(self):
        failure = AssertionError("online baseline queried an oracle")
        with patch("examples.concurrency_discrimination.coordination.Reference", side_effect=failure), \
             patch("examples.concurrency_discrimination.coordination.reachable_graph", side_effect=failure), \
             patch("examples.concurrency_discrimination.coordination.shortest_witness", side_effect=failure):
            for case in all_cases() + minimal_domain_cases():
                for priority in ((0, 1), (1, 0)):
                    result = run_monitor_replan(case, priority)
                    replay_online(case, result)
                    self.assertEqual(result["settings"]["oracle_queries"], 0)
                    self.assertLessEqual(result["replans"], 2)

    def test_replan_uses_actual_state_and_cannot_restore_resources(self):
        case = minimal_domain_cases()[2]
        result = run_monitor_replan(case, (0, 1))
        self.assertEqual(result["status"], "blocked_after_replan")
        self.assertEqual(result["replans"], 1)
        self.assertEqual(result["planning_events"][-1]["state"], result["final_state"])
        self.assertNotEqual(result["planning_events"][-1]["state"], result["start"])
        self.assertFalse({"Available(flour)", "Available(yeast)"} & set(result["final_state"]))
        replay_online(case, result)

    def test_fresh_planning_start_without_rewriting_case_witness(self):
        case = minimal_domain_cases()[0]
        policy = GeneratedPolicy(case, planning_start=case.focus)
        self.assertEqual(policy.planning_start, case.focus)
        self.assertNotEqual(policy.case.start, policy.planning_start)
        result = run_monitor_replan(case, (0, 1), start=case.focus)
        self.assertEqual(result["start"], sorted(case.focus))
        replay_online(case, result)

    def test_monitor_can_replan_then_recover_from_a_local_alarm(self):
        case = minimal_domain_cases()[0]
        calls = 0

        def initial_alarm(policy, state, method, priority):
            nonlocal calls
            calls += 1
            if calls == 1:
                return (), []
            return choose_local(policy, state, method, priority)

        with patch("examples.concurrency_discrimination.online.choose_local", side_effect=initial_alarm):
            result = run_monitor_replan(case, (0, 1))
        self.assertEqual(result["status"], "goal")
        self.assertEqual(result["replans"], 1)
        self.assertTrue(all(e["local_method"] == "same_action" for e in result["trace"]))

    def test_round_and_replan_limits_report_unknown(self):
        case = minimal_domain_cases()[2]
        self.assertEqual(run_monitor_replan(case, (0, 1), max_rounds=1)["status"], "budget_unknown")
        self.assertEqual(run_monitor_replan(case, (0, 1), max_replans=0)["status"], "replan_budget_unknown")
        with self.assertRaises(ValueError):
            run_monitor_replan(case, (0, 1), max_replans=-1)

    def test_json_roundtrip_replay(self):
        case = minimal_domain_cases()[0]
        result = json.loads(json.dumps(run_monitor_replan(case, (0, 1))))
        replay_online(case, result)

    def test_forged_selection_and_replan_state_rejected(self):
        case = minimal_domain_cases()[2]
        result = run_monitor_replan(case, (0, 1))
        forged = copy.deepcopy(result)
        forged["planning_events"][-1]["state"] = result["start"]
        with self.assertRaises(AssertionError):
            replay_online(case, forged)
        forged = copy.deepcopy(result)
        forged["trace"][0]["selected"][0]["node"] = "forged/path"
        with self.assertRaises(AssertionError):
            replay_online(case, forged)

    def test_minimal_report_records_switch_and_controls_without_forcing_success(self):
        case = minimal_domain_cases()[0]
        report = run_minimal_case(case)
        self.assertEqual(report["case"], asdict(case))
        self.assertTrue(report["different_action_evidence"])
        self.assertEqual(len(report["priorities"]), 2)
        for evidence in report["different_action_evidence"]:
            self.assertTrue(evidence["monitor_runs"])
            self.assertLess(evidence["rank_after"], evidence["rank_before"])


class VerificationTests(unittest.TestCase):
    def test_missing_or_fabricated_rank_rejected(self):
        from .validation import replay_reference

        case = minimal_domain_cases()[0]
        result = Reference(GeneratedPolicy(case, structure_sharing=False)).run("rank_shield")
        for before, after in ((None, 0), (100, 99)):
            forged = copy.deepcopy(result)
            forged["trace"][0]["rank_before"] = before
            forged["trace"][0]["rank_after"] = after
            with self.assertRaises(AssertionError):
                replay_reference(case, forged)

    def test_wrong_priority_cannot_reuse_original_trace(self):
        from .validation import replay_reference

        case = minimal_domain_cases()[0]
        result = Reference(GeneratedPolicy(case, structure_sharing=False)).run("rank_shield")
        forged = copy.deepcopy(result)
        forged["priority"] = (1, 0)
        with self.assertRaises(AssertionError):
            replay_reference(case, forged)
        replay_reference(case, json.loads(json.dumps(result)))

    def test_injected_alarm_not_natural_execution_evidence(self):
        case = minimal_domain_cases()[0]
        calls = 0

        def fake_alarm(policy, state, method, priority):
            nonlocal calls
            calls += 1
            return ((), []) if calls == 1 else choose_local(policy, state, method, priority)

        with patch("examples.concurrency_discrimination.online.choose_local", side_effect=fake_alarm):
            result = run_monitor_replan(case, (0, 1))
        self.assertEqual(result["status"], "goal")
        with self.assertRaises(AssertionError):
            replay_online(case, result)

    def test_fake_budget_terminal_rejected(self):
        case = minimal_domain_cases()[2]
        result = run_monitor_replan(case, (0, 1))
        result["status"] = "budget_unknown"
        with self.assertRaises(AssertionError):
            replay_online(case, result)

    def test_unknown_never_counted_as_strict_gain(self):
        from .run_minimal import strict_gain

        success = dict(status="goal", rounds=2)
        unknown = dict(status="budget_unknown", rounds=1)
        failed = dict(status="blocked_after_replan", rounds=1)
        self.assertFalse(strict_gain(unknown, [failed]))
        self.assertFalse(strict_gain(success, [unknown]))
        self.assertFalse(strict_gain(success, [dict(status="goal", rounds=2)]))
        self.assertTrue(strict_gain(success, [dict(status="goal", rounds=3)]))
        self.assertTrue(strict_gain(success, [failed]))


if __name__ == "__main__":
    unittest.main()
