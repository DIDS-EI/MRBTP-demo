"""Summaries of a run.py report.

    .venv/bin/python -m examples.rank_chain_concurrency.summarize REPORT.json
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from collections import Counter, defaultdict

CHECKS = ("roa_violations", "invariant_violations", "leader_target_missed",
          "goal_lost", "commit_pre_violations", "leader_invalidated", "bound_exceeded")


def anomalies(res: dict) -> int:
    return (sum(res[k] for k in CHECKS) + (not res["leader_ranks_strictly_decreasing"])
            + (not res["phase_ranks_strictly_decreasing"]))


def ratio_stats(pairs):
    ratios = [a / b for a, b in pairs if b]
    if not ratios:
        return "-"
    faster = sum(a < b for a, b in pairs)
    slower = sum(a > b for a, b in pairs)
    geo = math.exp(sum(math.log(r) for r in ratios) / len(ratios))
    return (f"mean {statistics.mean(ratios):.3f} median {statistics.median(ratios):.3f} "
            f"geometric mean {geo:.3f} "
            f"faster/equal/slower {faster}/{len(pairs)-faster-slower}/{slower}")


def block(title, groups, rules):
    print(f"\n== {title}")
    for key, results in groups.items():
        n = len(results)
        print(f"-- {key}: {n} planned tasks")
        for r in rules:
            ok = [x for x in results if x[r]["success"]]
            reasons = Counter(x[r]["reason"] for x in results if not x[r]["success"])
            roa = sum(1 for x in results if x[r]["roa_violations"])
            anom = sum(1 for x in results if anomalies(x[r])) if r == "rank_chain" else None
            pairs = [(x[r]["makespan"], x["serial"]["makespan"]) for x in ok
                     if x["serial"]["success"]]
            extra = f" rank_chain_checks_failed={anom}" if anom is not None else ""
            print(f"  {r:12s} success {len(ok):5d}/{n:<5d} failures {dict(reasons)} "
                  f"left_ROA {roa}{extra}")
            if r != "serial":
                print(f"  {'':12s} makespan/serial: {ratio_stats(pairs)}")
        if "rank_chain" in rules and "bt_gate_is" in rules:
            pairs = [(x["rank_chain"]["makespan"], x["bt_gate_is"]["makespan"]) for x in results
                     if x["rank_chain"]["success"] and x["bt_gate_is"]["success"]]
            print(f"  rank_chain/bt_gate_is on common successes: {ratio_stats(pairs)}")
        rej = [x["rank_chain"]["chain_rejections"] for x in results]
        print(f"  rank_chain chain_rejections: tasks with >0 {sum(1 for v in rej if v)}, "
              f"total {sum(rej)}")


def main(path: str) -> None:
    report = json.loads(open(path).read())
    rules = report["rules"]
    rows = report["rows"]
    status = Counter((r["suite"], r.get("setting", ""), r["status"])
                     for r in rows if r["suite"] != "comm")
    print("planning status:", dict(status))
    print("rank chain checks:", report.get("rank_chain_checks", {}))
    m = [r for r in rows if r["suite"] == "matrix" and r["status"] == "ok"]
    block("matrix", {"uniform durations": [r["uniform"] for r in m],
                     "random durations 1-3": [r["hetero"] for r in m]}, rules)
    groups = defaultdict(list)
    for r in rows:
        if r["suite"] == "random" and r["status"] == "ok":
            groups[r["setting"]].append(r["hetero"])
    block("random", dict(groups), rules)
    comm = defaultdict(list)
    for r in (r for r in rows if r["suite"] == "comm"):
        comm[(r["delay"], r["loss"])].append(r)
    print("\n== communication (rank_chain, matrix cells with >= 4 robots, free coupling)")
    for (delay, loss), rs in sorted(comm.items()):
        ok = [r for r in rs if r["success"]]
        ratios = [r["makespan"] / r["serial_makespan"] for r in ok]
        anom = sum(1 for r in rs if anomalies(r))
        print(f"  delay {delay} loss {loss:.1f}: success {len(ok)}/{len(rs)} "
              f"makespan/serial mean {statistics.mean(ratios):.3f} max {max(ratios):.3f} "
              f"checks_failed {anom} lost {sum(r['proposals_lost'] for r in rs)} "
              f"dropped {sum(r['proposals_dropped'] for r in rs)}")


if __name__ == "__main__":
    main(sys.argv[1])
