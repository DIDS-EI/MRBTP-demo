"""Summarize compare_pred.py output.

    .venv/bin/python -m examples.rank_chain_concurrency.summarize_pred \
        outputs/rank_chain_concurrency/pred_compare_20261112.json
"""
from __future__ import annotations

import json
import sys
from statistics import mean

VIOLATIONS = ("bound_exceeded", "invariant_violations", "commit_pre_violations", "goal_lost",
              "leader_target_missed", "pred_roa_violations")
CHECKED = ("rank_chain", "pred_leader", "pred_progress")


def groups(rows):
    m = [r for r in rows if r["suite"] == "matrix" and r["status"] == "ok"]
    yield "matrix-uniform", [r["uniform"] for r in m]
    yield "matrix-hetero", [r["hetero"] for r in m]
    for s in ("mild", "interfering", "dense"):
        yield s, [r["hetero"] for r in rows
                  if r["suite"] == "random" and r.get("setting") == s and r["status"] == "ok"]


def ratio(rs, rule, base):
    vals = [x[rule]["makespan"] / x[base]["makespan"] for x in rs
            if x[rule]["success"] and x[base]["success"] and x[base]["makespan"]]
    return mean(vals) if vals else float("nan")


def main(path: str) -> None:
    d = json.load(open(path))
    rows, rules = d["rows"], d["rules"]
    print("status", {s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}})
    for name, rs in groups(rows):
        print(f"== {name} n={len(rs)}")
        for rule in list(rules) + ["pred_leader_random", "pred_progress_random"]:
            runs = ([y for x in rs for y in x[rule]] if rule.endswith("_random")
                    else [x[rule] for x in rs])
            ok = sum(r["success"] for r in runs)
            viol = {k: sum(int(r[k]) for r in runs) for k in VIOLATIONS}
            viol = {k: v for k, v in viol.items() if v and not (k == "bound_exceeded"
                                                                and rule.startswith("bt"))}
            line = (f"  {rule:20s} ok {ok}/{len(runs)}"
                    f" budget {sum(r['reason'] == 'horizon' for r in runs)}"
                    f" stalled {sum(r['reason'] == 'stalled' for r in runs)}"
                    f" realROAexit {sum(r['roa_violations'] > 0 for r in runs)}")
            if rule.split("_random")[0] in CHECKED:
                tb = [r["makespan"] / r["bound"] for r in runs if r["success"] and r["bound"]]
                line += (f" dec {all(r['leader_ranks_strictly_decreasing'] for r in runs)}"
                         f" maxT/B {max(tb):.2f}")
            line += f" viol {viol}"
            if not rule.endswith("_random") and rule != "serial":
                slower = sum(1 for x in rs if x[rule]["success"] and x["serial"]["success"]
                             and x[rule]["makespan"] > x["serial"]["makespan"])
                line += (f" vsSerial {ratio(rs, rule, 'serial'):.3f} slower {slower}"
                         f" vsBT+pred {ratio(rs, rule, 'bt_gate_is'):.3f}"
                         f" vsBT {ratio(rs, rule, 'bt_gate'):.3f}")
            print(line)
    tight = [(r["name"], k, r[k]["pred_leader"]) for r in rows if r["status"] == "ok"
             for k in ("uniform", "hetero") if k in r and r[k]["pred_leader"]["success"]
             and r[k]["pred_leader"]["bound"]
             and r[k]["pred_leader"]["makespan"] >= r[k]["pred_leader"]["bound"]]
    print("pred_leader runs at the bound:", len(tight))
    for name, k, res in tight[:5]:
        print("  ", name, k, res)


if __name__ == "__main__":
    main(sys.argv[1])
