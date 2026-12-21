"""Regression tests for reviewed denominators, units and execution evidence."""
from __future__ import annotations

import copy
import random
import unittest

from core.btp.multi_robot_basic import MABTP
from core.btp.multi_robot_optimal import MAOBTP
from core.btp.rank_chain import verify_exhausted_coverage
from core.envs.domains.virtualhome.model import build_action_lists, make_conflict_fn
from core.envs.gridenv.minigrid.planning_action import PlanningAction
from examples.concurrency_discrimination.model import Case, action, facts
from examples.paper_reproduction.repro.exp_psi_is_efficiency import make_case, summarize
from examples.rank_chain_concurrency.controlled_stress import fixture
from examples.rank_chain_concurrency.cyclic_progress import evaluate, replay_cycle
from examples.real_robot_tasks.tasks import draw_durations, t2
from examples.rank_chain_concurrency.evidence import check_execution, paired
from examples.rank_chain_concurrency.executor import simulate
from examples.rank_chain_concurrency.midrun_recovery import changed_states, subsequence_library
from examples.rank_chain_concurrency.ranked import RankedPolicy
from examples.rank_chain_concurrency.scalability import pooled_summary


class ReviewEvidenceTest(unittest.TestCase):
    def test_progress_inequality_breaks_a_certified_cycle(self):
        case = t2()
        policy = RankedPolicy(case, time_limit=60)
        rng = random.Random(0)
        durations = [draw_durations(case, rng) for _ in range(39)][38]
        results = evaluate(policy, durations, 600)
        protected = results["pred_progress"]
        ablated = results["pred_noprogress"]
        self.assertTrue(protected["success"])
        self.assertIsNone(protected["repeated_configuration"])
        self.assertFalse(ablated["success"])
        self.assertTrue(ablated["repeated_configuration"]["endpoints_replayed"])
        self.assertEqual(ablated["repeated_configuration"]["period_ticks"], 46)
        unobserved = simulate(policy, durations, "pred_noprogress", horizon=600)
        self.assertEqual(ablated["events"], unobserved["events"])
        corrupt = copy.deepcopy(ablated)
        corrupt["repeated_configuration"]["state"].append("invalid")
        with self.assertRaises(AssertionError):
            replay_cycle(policy, durations, corrupt)
        with self.assertRaises(ValueError):
            simulate(policy, durations, "pred_noprogress", randomize=True, detect_cycles=True)

    def test_unfiltered_fifo_completeness_against_exhaustive_states(self):
        rng = random.Random(23)
        literals = tuple(facts("a", "b", "c"))
        states = [frozenset(literals[i] for i in range(3) if mask & (1 << i))
                  for mask in range(8)]
        for _ in range(20):
            actions = []
            for j in range(5):
                pre, add = rng.choice(states), rng.choice(states)
                dele = rng.choice(states) - add
                actions.append(PlanningAction(f"Step(a{j})", pre=pre, add=add, del_set=dele))
            goal = rng.choice(states[1:])
            for start in states:
                reachable, todo = {start}, [start]
                while todo:
                    s = todo.pop()
                    for a in actions:
                        if a.pre <= s:
                            nxt = frozenset((s - a.del_set) | a.add)
                            if nxt not in reachable:
                                reachable.add(nxt)
                                todo.append(nxt)
                expected = any(goal <= s for s in reachable)
                planner = MABTP(start=start, env=None, structure_sharing=False, queue_dedup=True)
                planner.planning(goal, [actions[:3], actions[3:]])
                self.assertEqual(planner.termination_reason == "start_reached", expected)
                if expected:
                    with self.assertRaises(ValueError):
                        verify_exhausted_coverage(planner)
                else:
                    self.assertTrue(verify_exhausted_coverage(planner)["unsolvable_certified"])

    def test_coverage_rejects_budget_cutoff(self):
        planner = MABTP(start=frozenset(), env=None, structure_sharing=False)
        planner.termination_reason = "max_time_limit"
        with self.assertRaises(ValueError):
            verify_exhausted_coverage(planner)

    def test_variants_completeness_and_necessity_counterexamples(self):
        rng = random.Random(31)
        role_lits = ["L0", "L1", "P(@SELF@)", "Q(@SELF@)"]
        for _ in range(15):
            templates = []
            for k in range(4):
                pre = frozenset(rng.sample(role_lits, rng.randint(0, 2)))
                add = frozenset(rng.sample(role_lits, rng.randint(1, 2)))
                dele = frozenset(rng.sample(role_lits, rng.randint(0, 2))) - add
                templates.append((f"Act{k}(@SELF@)", pre, add, dele, rng.choice([1, 2])))
            acts = []
            for i in range(3):
                aid = f"agent-{i}"
                sub = lambda s: frozenset(x.replace("@SELF@", aid) for x in s)
                acts.append([PlanningAction(n.replace("@SELF@", aid), pre=sub(p), add=sub(a),
                                            del_set=sub(d), cost=c) for n, p, a, d, c in templates])
            goal = frozenset({"L0"})
            all_lits = sorted({x for al in acts for a in al for x in (a.pre | a.add | a.del_set)} | {"L0", "L1"})
            start = frozenset(rng.sample(all_lits, rng.randint(0, len(all_lits))))
            base = MABTP(start=start, structure_sharing=False)
            base.planning(goal, acts)
            shared = MABTP(start=start, structure_sharing=True)
            shared.planning(goal, acts)
            opt = MAOBTP(start=start, structure_sharing=True)
            opt.bfs_planning(goal, acts, single_expand=False)
            self.assertEqual(base.termination_reason == "start_reached",
                             shared.termination_reason == "start_reached")
            self.assertEqual(base.termination_reason == "start_reached",
                             opt.termination_reason == "start_reached")
            if base.termination_reason == "frontier_exhausted":
                self.assertTrue(verify_exhausted_coverage(shared)["unsolvable_certified"])
                self.assertTrue(verify_exhausted_coverage(opt)["unsolvable_certified"])

        # Necessity 1: single_expand=True is rejected by coverage checker
        opt_single = MAOBTP(start=frozenset(), structure_sharing=False)
        opt_single.bfs_planning(frozenset({"Unreachable"}), [[], []], single_expand=True)
        with self.assertRaises(ValueError):
            verify_exhausted_coverage(opt_single)

        # Necessity 2: asymmetric goal mentioning agent-0 breaks 3-robot structure sharing
        def asym_group(i):
            aid = f"agent-{i}"
            return [
                PlanningAction(f"A0({aid})", pre=frozenset({"Q"}), add=frozenset({"G", f"Tag({aid})"}), del_set=frozenset()),
                PlanningAction(f"B0({aid})", pre=frozenset({f"U({aid})"}), add=frozenset({"G", f"Tag({aid})"}), del_set=frozenset()),
                PlanningAction(f"B2({aid})", pre=frozenset({f"U({aid})", f"V({aid})"}), add=frozenset({"Q"}), del_set=frozenset()),
            ]
        asym_acts = [asym_group(0), asym_group(1), asym_group(2)]
        asym_start = frozenset({"U(agent-1)", "V(agent-1)"})
        asym_goal = frozenset({"G", "Tag(agent-0)"})
        p_noshare = MABTP(start=asym_start, structure_sharing=False)
        p_noshare.planning(asym_goal, asym_acts)
        p_share = MABTP(start=asym_start, structure_sharing=True)
        p_share.planning(asym_goal, asym_acts)
        self.assertEqual(p_noshare.termination_reason, "start_reached")
        self.assertEqual(p_share.termination_reason, "frontier_exhausted")

        # Necessity 3: agent-agnostic IsNear filter in VirtualHome rejects valid 2-robot condition
        class DummyEnv:
            def __init__(self, fn):
                self.check_conflict = fn
        objs = ["fridge", "milk"]
        vh_acts = build_action_lists(objs, [["Open"], ["RightGrab"]])
        vh_start = frozenset({
            "IsClose(fridge)", "IsLeftHandEmpty(agent-0)", "IsRightHandEmpty(agent-0)",
            "IsLeftHandEmpty(agent-1)", "IsRightHandEmpty(agent-1)",
            "IsNear(agent-0,fridge)", "IsNear(agent-1,milk)",
        })
        vh_goal = frozenset({"IsOpen(fridge)", "IsRightHolding(agent-1,milk)"})
        p_unfiltered = MABTP(start=vh_start, env=None)
        p_unfiltered.planning(vh_goal, vh_acts)
        p_vh_bad = MABTP(start=vh_start, env=DummyEnv(make_conflict_fn(2)))
        p_vh_bad.planning(vh_goal, vh_acts)
        self.assertEqual(p_unfiltered.termination_reason, "start_reached")
        self.assertEqual(p_vh_bad.termination_reason, "frontier_exhausted")

    def test_idle_robots_have_explicit_team_size(self):
        a = action(1, "finish", facts("s"), facts("g"))
        case = Case("idle", (a,), facts("s"), facts("g"), (a.name,), facts("s"),
                    "test", team_size=3)
        self.assertEqual(case.robots, 3)
        with self.assertRaises(ValueError):
            Case("invalid", (a,), facts("s"), facts("g"), (a.name,), facts("s"),
                 "test", team_size=1)

    def test_previously_dropped_assignment_is_valid(self):
        case, durations = make_case("flat", 8, .25, 5)
        self.assertEqual(case.robots, 8)
        policy = RankedPolicy(case)
        result = simulate(policy, durations, "pred_progress")
        self.assertTrue(check_execution(policy, durations, result, guaranteed=True)["guarantee_checked"])

    def test_all_unknown_assignments_remain_in_summary(self):
        cells = summarize([dict(domain="flat", n_robots=4, p=.25, status="planning_timeout"),
                           dict(domain="flat", n_robots=4, p=.25, status="input_or_witness_error")])
        self.assertEqual(len(cells), 4)
        for row in cells:
            self.assertEqual(row["attempts"], 2)
            self.assertEqual(row["planned"], 0)
            self.assertEqual(row["planning_timeout"], 1)
            self.assertIsNone(row["mean_ticks"])

    def test_pool_before_computing_quantiles(self):
        rows = [dict(robots=2, ct_status="ok", fd_status="solved", ct_seconds=t,
                     fd_seconds=t, expanded=1, branches=1, btml_nodes=1, fd_h=1)
                for t in (1, 2, 3, 100, 200, 300)]
        result = pooled_summary(rows)["2"]
        self.assertEqual(result["ct_p50_s"], 3)
        self.assertEqual(result["ct_p90_s"], 200)
        self.assertEqual(result["attempts"], 6)

    def test_controlled_fixture_preserves_actions_and_durations(self):
        safe, ds = fixture(4, 3, 0, 0)
        risky, dr = fixture(4, 3, 3, 0)
        self.assertEqual(ds, dr)
        self.assertEqual(safe.start, risky.start)
        self.assertEqual(safe.goal, risky.goal)
        self.assertEqual(len(safe.witness), 9)
        for a, b in zip(safe.actions, risky.actions):
            self.assertEqual((a.name, a.robot, a.add, a.delete), (b.name, b.robot, b.add, b.delete))

    def test_candidate_relaxation_keeps_admission_guarantee(self):
        case, durations = make_case("flat", 8, 1.0, 0)
        policy = RankedPolicy(case)
        original = simulate(policy, durations, "pred_progress")
        relaxed = simulate(policy, durations, "psi_action_candidates")
        check_execution(policy, durations, relaxed, guaranteed=True)
        self.assertLess(relaxed["makespan"], original["makespan"])
        corrupt = copy.deepcopy(relaxed)
        corrupt["makespan"] = 1000000
        with self.assertRaises(AssertionError):
            check_execution(policy, durations, corrupt, guaranteed=True)

    def test_target_drift_is_not_a_predicted_rule_violation(self):
        case, durations = make_case("flat", 4, .25, 1)
        policy = RankedPolicy(case)
        result = simulate(policy, durations, "pred_progress")
        check_execution(policy, durations, result, guaranteed=True)

    def test_effect_consistent_undo_has_library_recovery(self):
        case, durations = fixture(2, 2, 2, 0)
        by_name = {a.name: a for a in case.actions}
        plan = tuple(by_name[name] for name in case.witness)
        state = case.start
        for a in plan[:3]:
            state = a.apply(state)
        undo, advance = changed_states(plan, 3, state, case.start)
        for _, changed, _ in (undo, advance):
            result = subsequence_library(case, changed, plan, durations)
            self.assertTrue(result["success"])
            self.assertEqual(result["planning_seconds"], 0)
            self.assertEqual(result["replan_calls"], 0)

    def test_paired_statistics_do_not_impute_failures(self):
        result = paired([2, None, 8], [4, 3, 4])
        self.assertEqual(result["n_common"], 2)
        self.assertEqual((result["faster"], result["slower"]), (1, 1))
        self.assertAlmostEqual(result["geometric_ratio"], 1)


if __name__ == "__main__":
    unittest.main()
