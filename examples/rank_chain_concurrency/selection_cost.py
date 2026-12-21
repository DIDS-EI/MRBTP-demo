"""Paired selection ablation: retain all admission tests, relax nonleader guards."""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from examples.paper_reproduction.repro.exp_psi_is_efficiency import make_case
from .evidence import check_execution, paired, provenance
from .executor import simulate
from .ranked import PlanningTimeout, RankedPolicy

RULES = ("serial", "pred_progress", "psi_action_candidates", "bt_gate_is")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--count", type=int, default=20)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    rows = []
    with (args.out_dir / "trials.jsonl").open("x") as handle:
        for domain in ("flat", "room_package", "pipeline"):
            for n in (4, 8, 12):
                for p in (.5, 1.0):
                    for seed in range(args.count):
                        case, durations = make_case(domain, n, p, seed)
                        row = dict(domain=domain, robots=n, p=p, assignment=seed, results={})
                        try:
                            policy = RankedPolicy(case, time_limit=3.0)
                        except PlanningTimeout:
                            row["status"] = "planning_timeout"
                        else:
                            row.update(status="planned", rank_certificate=policy.rank_certificate)
                            for rule in RULES:
                                result = simulate(policy, durations, rule)
                                result["replay"] = check_execution(policy, durations, result,
                                                                   guaranteed=rule != "bt_gate_is")
                                row["results"][rule] = result
                        rows.append(row)
                        handle.write(json.dumps(row) + "\n")
                        handle.flush()
                    print(f"{domain},n={n},p={p}: {len(rows)} attempts", flush=True)
    groups = {}
    for row in rows:
        groups.setdefault((row["domain"], row["robots"], row["p"]), []).append(row)
    cells = []
    for (domain, n, p), group in groups.items():
        planned = [r for r in group if r["status"] == "planned"]
        block = dict(domain=domain, robots=n, p=p, attempts=len(group), planned=len(planned), rules={})
        for rule in RULES:
            vals = [r["results"][rule] for r in planned]
            ok = [r for r in vals if r["success"]]
            block["rules"][rule] = dict(success=len(ok),
                mean_ticks=statistics.mean(r["makespan"] for r in ok) if ok else None,
                paired_vs_original=paired([r["makespan"] for r in vals],
                                          [r["results"]["pred_progress"]["makespan"] for r in planned]))
        cells.append(block)
    (args.out_dir / "summary.json").write_text(json.dumps(dict(
        attempts=len(rows), cells=cells, provenance=meta,
        note="p=1 produces the same fully homogeneous allocation each time; these repeats are not independent tasks."), indent=2))
    print(f"saved {len(rows)} attempted allocations")


if __name__ == "__main__":
    main()
