"""Random grounded STRIPS tasks with a planted witness plan.

Each task contains a forward witness from the start to the goal (so it is
solvable), distractor actions that delete literals (interference), and
copies of actions on other robots (homogeneity, hence concurrency and
redundancy). add(a) & pre(a) and add(a) & del(a) are always empty.
"""
from __future__ import annotations

import random

from examples.concurrency_discrimination.model import Action, Case, action, facts


def _pick(rng: random.Random, pool: list[str], lo: int, hi: int) -> frozenset[str]:
    k = min(len(pool), rng.randint(lo, hi))
    return frozenset(rng.sample(pool, k)) if k else frozenset()


def random_case(seed: int, robots: int, *, literals: int = 8, witness: int = 4,
                distractors: int = 6, dup: float = 0.5, delete: float = 0.5) -> Case:
    rng = random.Random(seed)
    pool = sorted(facts(*(f"L{i}" for i in range(literals))))
    start = _pick(rng, pool, 2, 3)
    state = start
    specs: list[tuple[str, frozenset, frozenset, frozenset]] = []
    for k in range(witness):
        pre = _pick(rng, sorted(state), 1, 2)
        fresh = [x for x in pool if x not in state] or [x for x in pool if x not in pre]
        add = _pick(rng, fresh, 1, 2)
        deletable = [x for x in state if x not in pre and x not in add]
        dele = (frozenset({rng.choice(sorted(deletable))})
                if deletable and rng.random() < delete else frozenset())
        specs.append((f"W{k}", pre, add, dele))
        state = (state - dele) | add
    gained = sorted(state - start) or sorted(state)
    goal = _pick(rng, gained, 1, 2)
    for k in range(distractors):
        pre = _pick(rng, pool, 1, 2)
        add = _pick(rng, [x for x in pool if x not in pre], 1, 2)
        rest = [x for x in pool if x not in add]
        dele = (frozenset({rng.choice(rest)})
                if rest and rng.random() < delete + 0.2 else frozenset())
        specs.append((f"D{k}", pre, add, dele))

    acts: list[Action] = []
    witness_names: list[str] = []
    owners: dict[str, list[int]] = {}
    for label, pre, add, dele in specs:
        holders = [rng.randrange(robots)]
        for r in range(robots):
            if r not in holders and rng.random() < dup / max(1, robots - 1):
                holders.append(r)
        owners[label] = holders
    covered = {r for hs in owners.values() for r in hs}
    for r in range(robots):
        if r not in covered:
            owners[rng.choice([s[0] for s in specs])].append(r)
    for label, pre, add, dele in specs:
        for r in sorted(set(owners[label])):
            a = action(r, label, pre, add, dele)
            acts.append(a)
            if label.startswith("W") and r == owners[label][0]:
                witness_names.append(a.name)
    witness_names.sort(key=lambda n: int(n.split(",W")[1].rstrip(")")))
    return Case(f"rand_s{seed}_n{robots}", tuple(acts), start, goal,
                tuple(witness_names), start, "random grounded STRIPS with planted witness")


def density(case) -> dict[str, float]:
    """Interference density of a grounded case.

    ``pair`` uses all action instances on different robots; ``label`` collapses
    copies of the same action label first, so it measures task structure rather
    than team size. Both are in [0, 1].
    """
    def interferes(a, b) -> bool:
        return bool(a.delete & (b.pre | b.add) or b.delete & (a.pre | a.add))

    pairs = [(a, b) for i, a in enumerate(case.actions) for b in case.actions[i + 1:]
             if a.robot != b.robot]
    pair_density = (sum(interferes(a, b) for a, b in pairs) / len(pairs)
                    if pairs else 0.0)
    reps: dict[str, object] = {}
    for a in case.actions:
        label = a.name.split(",", 1)[-1].rstrip(")")
        reps.setdefault(label, a)
    reps_list = list(reps.values())
    label_pairs = [(a, b) for i, a in enumerate(reps_list) for b in reps_list[i + 1:]]
    label_density = (sum(interferes(a, b) for a, b in label_pairs) / len(label_pairs)
                     if label_pairs else 0.0)
    return dict(pair=round(pair_density, 3), label=round(label_density, 3),
                n_pairs=len(pairs), n_labels=len(reps_list))


__all__ = ["random_case", "density"]
