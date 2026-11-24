"""Tests for the fourth group: paper atomic-intention-sharing mechanism check."""
from __future__ import annotations

import unittest

from .cases import build, episodes
from .intention import bridge, run_all, run_atom_is, run_fault_takeover, semantic_cases


class IntentionSemantics(unittest.TestCase):
    def test_bridge_preserves_effects_and_robot_assignment(self):
        case = build("cross_support", 4).case
        action_lists = bridge(case)
        self.assertEqual(len(action_lists), case.robots)
        by_name = {a.name: a for a in case.actions}
        for robot, papers in enumerate(action_lists):
            for paper in papers:
                src = by_name[paper.name]
                self.assertEqual(paper.pre, frozenset(src.pre))
                self.assertEqual(paper.add, frozenset(src.add))
                self.assertEqual(paper.del_set, frozenset(src.delete))
                self.assertEqual(paper.duration, 1)
                self.assertEqual(paper.kind, "atomic")
        self.assertEqual(sum(len(p) for p in action_lists), len(case.actions))

    def test_all_cases_solve_under_off_and_on(self):
        for row in run_all(max_steps=100):
            self.assertTrue(row["solved"], row["name"])
            self.assertTrue(row["off"]["success"], row["name"])
            self.assertTrue(row["on"]["success"], row["name"])

    def test_dedup_homogeneous_drops_robot_steps_not_team_steps(self):
        name, action_lists, start, goal, _ = semantic_cases()[0]
        self.assertEqual(name, "dedup_homogeneous")
        result = run_atom_is(action_lists, start, goal)
        # Two homogeneous robots each Open(dur2)+Get(dur1): without sharing both
        # perform their own Open (rs=6); with sharing one Open is skipped (rs=4).
        # No parallelizable downstream work, so team steps are unchanged.
        self.assertEqual(result["off"]["rs"], 6)
        self.assertEqual(result["on"]["rs"], 4)
        self.assertEqual(result["on"]["comm"], 4)
        self.assertEqual(result["off"]["comm"], 0)
        self.assertEqual(result["on"]["ts"], result["off"]["ts"])

    def test_blocking_wait_keeps_team_steps_but_communicates(self):
        name, action_lists, start, goal, _ = semantic_cases()[1]
        self.assertEqual(name, "blocking_wait")
        result = run_atom_is(action_lists, start, goal)
        # Heterogeneous serial dependency: no redundant action to drop, so team
        # steps are unchanged; only communication appears when sharing is on.
        self.assertEqual(result["on"]["ts"], result["off"]["ts"])
        self.assertEqual(result["on"]["rs"], result["off"]["rs"])
        self.assertEqual(result["on"]["comm"], 4)
        self.assertEqual(result["off"]["comm"], 0)

    def test_parallel_unlock_reduces_team_steps(self):
        name, action_lists, start, goal, _ = semantic_cases()[2]
        self.assertEqual(name, "parallel_unlock")
        result = run_atom_is(action_lists, start, goal)
        self.assertEqual(result["off"]["ts"], 5)
        self.assertEqual(result["on"]["ts"], 4)
        self.assertEqual(result["off"]["rs"], 7)
        self.assertEqual(result["on"]["rs"], 6)
        self.assertEqual(result["on"]["comm"], 6)
        self.assertEqual(result["off"]["comm"], 0)
        # Mechanism is stable across seeds (no action failure is injected).
        for seed in range(5):
            repeated = run_atom_is(action_lists, start, goal, seed=seed)
            self.assertEqual((repeated["off"]["ts"], repeated["off"]["rs"]), (5, 7))
            self.assertEqual((repeated["on"]["ts"], repeated["on"]["rs"]), (4, 6))

    def test_pilot_takeover_deduplicates_without_disturbance(self):
        row = next(r for r in run_all() if r["name"] == "pilot_takeover_3")
        # No disturbance is injected in this group: the two Provide actions are
        # homogeneous, so intention sharing drops the redundant one (rs 7 -> 6).
        self.assertEqual(row["off"]["rs"], 7)
        self.assertEqual(row["on"]["rs"], 6)

    def test_run_all_covers_all_fixtures_plus_semantics(self):
        rows = run_all()
        names = {r["name"] for r in rows}
        for episode in episodes():
            self.assertIn(f"pilot_{episode.case.name}", names)
        for name, *_ in semantic_cases():
            self.assertIn(f"semantic_{name}", names)
        self.assertEqual(len(rows), len(episodes()) + len(semantic_cases()))

    def test_fault_takeover_withdraws_intention_and_hands_over(self):
        result = run_fault_takeover(fp=0.5, seed=1)
        self.assertTrue(result["success"], result["terminal"])
        self.assertTrue(result["r0_failed"])
        self.assertTrue(result["r2_survived"])
        # r0's Open intention must be withdrawn before r2 takes over: the queue
        # at the tick after r0's failure should no longer contain r0 and must
        # contain r2 (takeover via the paper's own withdraw path).
        ticks = {t["tick"]: t for t in result["trace"]}
        fail_tick = next(t for t in sorted(ticks) if ticks[t]["failed"][0])
        self.assertEqual(ticks[fail_tick]["queue"], [2])
        self.assertEqual(ticks[fail_tick]["tasks"][0], None)

    def test_fault_takeover_unreachable_when_all_openers_fail(self):
        result = run_fault_takeover(fp=1.0, seed=0)
        # With fp=1.0 every completed action fails: r0 fails, r2 takes over and
        # also fails, so P(open) is never produced. r1 keeps reactively retrying
        # (its BT stays FAILURE, env.done stays False) but the goal is never
        # reached within the step budget. This is the paper's own
        # probabilistic-failure semantics, not a stale-intention bug: no agent
        # holds a stale intention, the queue is empty after both fail.
        self.assertFalse(result["success"])
        self.assertEqual(result["terminal"], "step_budget")
        self.assertTrue(result["r0_failed"])
        self.assertFalse(result["r2_survived"])
        # After both openers fail, the intention queue must be empty (both
        # intentions were withdrawn), not left holding r0's stale intention.
        self.assertEqual(result["trace"][-1]["queue"], [])


if __name__ == "__main__":
    unittest.main()
