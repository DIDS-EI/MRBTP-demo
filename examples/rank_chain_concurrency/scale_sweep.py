"""How the cost of the guarantee grows with team size.

Sweeps the three structured families of the paper over team sizes 2..32 under
five rules and records makespan, concurrency and the planning cost per decision
point.  Nothing here changes the executor; every rule is already in it.

The families scale the number of literals with n, as the paper's cells do, so
``make_case(domain, n, p, assignment)`` is reused unchanged.  A few capability
assignments are sampled per cell rather than the fully homogeneous one only,
because the paper's Limitations note that homogeneity is underexplored.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.scale_sweep \
        --out outputs/scale_sweep.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples" / "paper_reproduction"))

from repro.exp_psi_is_efficiency import make_case  # noqa: E402

from examples.rank_chain_concurrency.executor import simulate  # noqa: E402
from examples.rank_chain_concurrency.ranked import (  # noqa: E402
    PlanningTimeout, RankedPolicy)

DOMAINS = ("flat", "room_package", "pipeline")
TEAMS = (2, 4, 8, 16, 32)
RULES = ("serial", "psi_action_candidates", "pred_progress", "rank_chain", "bt_gate")
# edge probability of the structure cell; one value for every team size, so
# that only n varies along the sweep
P_BY_TEAM = {2: 0.250, 4: 0.250, 8: 0.250, 16: 0.250, 32: 0.250}
ASSIGNMENTS = 3
PLAN_LIMIT = 60.0


def cells():
    for domain in DOMAINS:
        for n in TEAMS:
            for assignment in range(ASSIGNMENTS):
                yield domain, n, P_BY_TEAM[n], assignment


def run(domain, n, p, assignment) -> dict:
    row = dict(domain=domain, n=n, p=p, assignment=assignment)
    t0 = time.perf_counter()
    try:
        case, durations = make_case(domain, n, p, assignment)
    except Exception as error:  # noqa: BLE001 - recorded, not raised
        return dict(row, status=f"make_case:{type(error).__name__}")
    row["actions"] = len(case.actions)
    row["make_case_s"] = round(time.perf_counter() - t0, 3)

    t0 = time.perf_counter()
    try:
        policy = RankedPolicy(case, time_limit=PLAN_LIMIT)
    except PlanningTimeout:
        return dict(row, status="planning_timeout")
    except Exception as error:  # noqa: BLE001
        return dict(row, status=f"policy:{type(error).__name__}")
    row["branches"] = len(policy.branches)
    row["plan_s"] = round(time.perf_counter() - t0, 3)
    row["status"] = "ok"

    row["rules"] = {}
    for rule in RULES:
        t0 = time.perf_counter()
        try:
            r = simulate(policy, durations, rule)
        except Exception as error:  # noqa: BLE001
            row["rules"][rule] = dict(status=f"{type(error).__name__}")
            continue
        starts = [e for e in r["events"] if e[0] == "start"]
        leaders = [e for e in starts if e[3]]
        row["rules"][rule] = dict(
            status="ok",
            success=r["success"],
            makespan=r["makespan"],
            admitted=len(starts),
            leaders=len(leaders),
            non_leader_admissions=len(starts) - len(leaders),
            max_parallel=r.get("max_parallel"),
            failures=r.get("failures", 0),
            wall_s=round(time.perf_counter() - t0, 3),
        )
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="outputs/scale_sweep.json")
    args = ap.parse_args()

    rows = []
    for i, (domain, n, p, assignment) in enumerate(cells(), 1):
        row = run(domain, n, p, assignment)
        rows.append(row)
        base = row.get("rules", {}).get("serial", {}).get("makespan")
        mine = row.get("rules", {}).get("psi_action_candidates", {}).get("makespan")
        ratio = f"{mine / base:.2f}" if base and mine else "-"
        print(f"{i:3d}. {domain:13s} n={n:2d} a={assignment}  {row.get('status'):16s} "
              f"acts={row.get('actions', '-'):>4} br={row.get('branches', '-'):>5} "
              f"mk_serial={base} mk_psi={mine} ratio={ratio}", flush=True)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        json.dump(rows, open(args.out, "w"), ensure_ascii=False, indent=1)
    print(f"\nsaved {len(rows)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
