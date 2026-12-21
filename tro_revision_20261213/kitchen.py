"""An enumerated symbolic fruit-bar domain, not timed MuJoCo manipulation."""
import itertools as it
import json
import random
from collections import Counter

from replay import OUT, run, write_csv
from dispatchers import PSI, ABL
from examples.concurrency_discrimination.model import Case, action, facts
from examples.rank_chain_concurrency.ranked import RankedPolicy

MENU = {"press": "apple lemon orange pear", "dice": "apple banana orange pear",
        "zest": "apple lemon orange"}
FRUIT = sorted(set(" ".join(MENU.values()).split()))


def instances():
    # All 2-/3-product orders, permutations of stations and subsets of five
    # indivisible fruits; solvability is decided independently by matching.
    for n in (2, 3):
        for order in it.permutations(MENU, n):
            for size in range(n, len(FRUIT)+1):
                for stock in it.combinations(FRUIT, size):
                    feasible = [assignment for assignment in it.permutations(stock, n)
                                if all(x in MENU[op].split() for op, x in zip(order, assignment))]
                    if not feasible:
                        continue
                    actions, witness = [], []
                    for r, op in enumerate(order):
                        # A finite raw portion is consumed and the station filled
                        # once. Finishing the serving does not refund the fruit.
                        for x in stock:
                            if x in MENU[op].split():
                                req = facts(x, "empty"+op)
                                a = action(r, op+x, req, facts("ready"+op), req)
                                actions.append(a)
                                if feasible[0][r] == x:
                                    witness.append(a.name)
                        a = action(r, "serve"+op, facts("ready"+op), facts("done"+op), facts("ready"+op))
                        actions.append(a)
                        witness.append(a.name)
                    case = Case("_".join((*order, *stock)), tuple(actions),
                                facts(*stock, *("empty"+op for op in order)),
                                facts(*("done"+op for op in order)), tuple(witness),
                                frozenset(), "fruit bar")
                    yield case, len(feasible), size-n


def main():
    rows, logs = [], []
    for case, alternatives, spare in instances():
        p = RankedPolicy(case, time_limit=5.)
        for seed in range(5):
            rng = random.Random(seed)
            d = {a.name: rng.randint(1, 3) for a in case.actions}
            for rule in (PSI, ABL, "bt_gate", "bt_gate_is"):
                x, events, checks = run(p, rule, d, horizon=4000)
                assert rule != PSI or x["bound_ok"]
                rows.append(dict(task=case.name, seed=seed, n=case.robots, spare=spare,
                                 assignments=alternatives, rule=rule,
                                 reason=x["reason"], checks=x["checks"], threats=x["threats"],
                                 rejects=x["rejects"], unguarded=x["unguarded"]))
                if checks or not x["success"]:
                    logs.append(dict(task=case.name, seed=seed, rule=rule, checks=checks, events=events))
    write_csv("kitchen.csv", rows)
    (OUT / "kitchen_events.json").write_text(json.dumps(logs, separators=(",", ":")))
    print(Counter((x["rule"], x["reason"]) for x in rows))
    print({k: sum(x[k] for x in rows) for k in ("checks", "threats", "rejects", "unguarded")})


if __name__ == "__main__":
    main()
