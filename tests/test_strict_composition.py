"""Strict STRIPS composition of an action sequence (paper Eqs. 4-6)."""

import random
import unittest
from dataclasses import dataclass

from core.utils.composite_action_tools import strict_sequential_composition


@dataclass(frozen=True)
class A:
    pre: frozenset
    add: frozenset
    del_set: frozenset


def apply(seq, state):
    s = set(state)
    for a in seq:
        if not a.pre <= s:
            return None
        s = (s - a.del_set) | a.add
    return frozenset(s)


class StrictCompositionTest(unittest.TestCase):
    def test_add_delete_add(self):
        seq = [A(frozenset(), frozenset({"p"}), frozenset()),
               A(frozenset({"p"}), frozenset(), frozenset({"p"})),
               A(frozenset(), frozenset({"p"}), frozenset())]
        m = strict_sequential_composition(seq)
        self.assertEqual(m["add"], {"p"})
        self.assertEqual(m["del_set"], set())

    def test_delete_before_precondition_is_rejected(self):
        seq = [A(frozenset(), frozenset(), frozenset({"p"})),
               A(frozenset({"p"}), frozenset({"q"}), frozenset())]
        self.assertIsNone(strict_sequential_composition(seq))

    def test_future_add_cannot_repair_an_earlier_precondition(self):
        seq = [A(frozenset(), frozenset(), frozenset({"p"})),
               A(frozenset({"p"}), frozenset({"q"}), frozenset()),
               A(frozenset(), frozenset({"p"}), frozenset())]
        self.assertIsNone(strict_sequential_composition(seq))
        self.assertIsNone(apply(seq, frozenset({"p"})))

    def test_random_equivalence_with_sequential_execution(self):
        rng = random.Random(7)
        pool = "pqrst"
        for _ in range(500):
            seq = []
            for _ in range(rng.randint(1, 5)):
                pre = frozenset(rng.sample(pool, rng.randint(0, 2)))
                add = frozenset(rng.sample(pool, rng.randint(1, 2)))
                dele = frozenset(rng.sample([x for x in pool if x not in add],
                                            rng.randint(0, 2)))
                seq.append(A(pre, add, dele))
            model = strict_sequential_composition(seq)
            for mask in range(1 << len(pool)):
                s = frozenset(pool[i] for i in range(len(pool)) if mask >> i & 1)
                got = apply(seq, s)
                if model is None:
                    self.assertIsNone(got, (seq, s))
                    continue
                if not model["pre"] <= s:
                    self.assertIsNone(got, (seq, s, model))
                    continue
                expected = (s - model["del_set"]) | model["add"]
                self.assertEqual(got, expected, (seq, s, model, got, expected))


if __name__ == "__main__":
    unittest.main()
