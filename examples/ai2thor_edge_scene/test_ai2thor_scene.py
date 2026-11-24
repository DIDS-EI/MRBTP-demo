from __future__ import annotations

import unittest

from examples.edge_coverage.solve import run_case

from .model import all_scenes, breakfast_scene, broken_microwave_scene
from .run import tag_action


def replay(case):
    state = set(case.start)
    lookup = {a.name: a for a in case.actions}
    for name in run_case(case)["actions"]:
        action = lookup[name]
        if not action.pre <= state:
            raise AssertionError(f"unmet precondition: {name}")
        state = (state | action.add) - action.delete
    return state


class Ai2ThorSceneTests(unittest.TestCase):
    def test_breakfast_solved(self):
        self.assertEqual(run_case(breakfast_scene())["status"], "solved")

    def test_broken_microwave_correctly_rejected(self):
        self.assertEqual(run_case(broken_microwave_scene())["status"], "unsolved")

    def test_solved_actions_replay_and_reach_goal(self):
        case = breakfast_scene()
        self.assertTrue(case.goal <= replay(case))

    def test_all_four_edges_on_critical_path(self):
        case = breakfast_scene()
        tags = {}
        for action in run_case(case)["actions"]:
            tags.update(tag_action(action))
        self.assertIn("prohibition", tags)
        self.assertIn("coupling", tags)
        self.assertIn("consumption", tags)
        self.assertIn("compatibility", tags)

    def test_knob_coupling_updates_two_objects(self):
        case = breakfast_scene()
        knob = next(a for a in case.actions if "TurnKnobOn" in a.name)
        after = knob.apply(case.start)
        self.assertTrue({"IsToggled(stove_knob)", "IsToggled(stove_burner)"} <= after)

    def test_brew_consumes_beans_and_requires_mug(self):
        case = breakfast_scene()
        brew = next(a for a in case.actions if "BrewCoffee" in a.name)
        self.assertIn("Available(coffee_beans)", brew.pre)
        self.assertIn("Compatible(mug,coffee_machine)", brew.pre)
        self.assertIn("Available(coffee_beans)", brew.delete)

    def test_open_requires_power_off(self):
        case = breakfast_scene()
        opening = next(a for a in case.actions if a.name == "Open(microwave)")
        self.assertIn("IsSwitchedOff(microwave)", opening.pre)
        # 加热中（IsToggled）时不能直接打开
        state = case.start - {"IsSwitchedOff(microwave)"}
        with self.assertRaises(ValueError):
            opening.apply(state)


if __name__ == "__main__":
    unittest.main()
