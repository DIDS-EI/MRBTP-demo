"""Archive the (J3) measurement behind the sentence after paper line 426.

On every one of the 1440 structured instances (the grid of structured_ac.py)
this runs sigma^Psi_rho with the default selector and, at every admission,
checks whether quiesce-and-restart after the failure of any subset of at most
f running actions would resume in R_Phi.  The rule itself is unchanged: the
check is only evaluated and counted (variant "none").

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.j3_structured \
        --out outputs/j3_structured_20261207.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples" / "paper_reproduction"))

from repro.exp_robust_structures import DOMAINS, P_LIST, ROBOT_GROUPS  # noqa: E402
from repro.exp_psi_is_efficiency import make_case  # noqa: E402

from examples.rank_chain_concurrency.failure_robust import simulate_robust  # noqa: E402
from examples.rank_chain_concurrency.ranked import RankedPolicy  # noqa: E402

KEEP = ("success", "makespan", "admitted", "leaders_started", "non_leader_admissions",
        "max_parallel", "j3_checks", "j3_violations", "j3_violations_leader",
        "j3_violations_non_leader", "leader_ranks_strictly_decreasing",
        "phase_ranks_strictly_decreasing")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="outputs/j3_structured_20261207.json")
    ap.add_argument("--f", type=int, nargs="+", default=[1, 2, 3])
    args = ap.parse_args()
    jobs = [(d, n, p, a) for d, _, _ in DOMAINS for n in ROBOT_GROUPS
            for p in P_LIST[n] for a in range(20)]
    rows = []
    for i, (d, n, p, a) in enumerate(jobs, 1):
        case, durations = make_case(d, n, p, a)
        policy = RankedPolicy(case, time_limit=20.0)
        row = dict(domain=d, n_robots=n, p=round(p, 4), assignment=a, results={})
        for f in args.f:
            r = simulate_robust(policy, durations, variant="none", f=f,
                                selector="action")
            row["results"][f"f{f}"] = {k: r[k] for k in KEEP}
        rows.append(row)
        if i % 100 == 0:
            print("done", i, flush=True)
    summary = {}
    for f in args.f:
        rs = [row["results"][f"f{f}"] for row in rows]
        summary[f"f{f}"] = dict(
            instances=len(rs), success=sum(r["success"] for r in rs),
            j3_checks=sum(r["j3_checks"] for r in rs),
            j3_violations=sum(r["j3_violations"] for r in rs),
            non_leader_admissions=sum(r["non_leader_admissions"] for r in rs),
            mean_makespan=round(sum(r["makespan"] for r in rs) / len(rs), 2),
            leader_ranks_strict=sum(r["leader_ranks_strictly_decreasing"] for r in rs),
            phase_ranks_strict=sum(r["phase_ranks_strictly_decreasing"] for r in rs))
    out = dict(script="examples/rank_chain_concurrency/j3_structured.py",
               selector="psi_action_candidates", summary=summary, rows=rows)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(args.out, "w"), indent=1)
    print(json.dumps(summary, indent=1))
    print("FINISHED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
