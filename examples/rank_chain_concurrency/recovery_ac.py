"""Recovery experiments under the action-candidate selector of sigma^Psi.

``perturbation``: perturbation.py with RULES extended by the action-candidate
rules (same tasks, perturbations and durations).
``midrun``: the evaluated post-states of an earlier midrun_recovery run are
executed from the unchanged branch set with every rule of MIDRUN_RULES.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.recovery_ac perturbation \
        --out outputs/rank_chain_concurrency/perturbation_ac_20261203.json
    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.recovery_ac midrun \
        --previous outputs/midrun_recovery_20261128 --out-dir outputs/midrun_recovery_ac_20261203
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

from examples.paper_reproduction.repro.exp_psi_is_efficiency import make_case
from . import perturbation
from .evidence import check_execution, provenance
from .executor import simulate
from .ranked import RankedPolicy

PERTURBATION_RULES = ("serial", "pred_progress", "pred_noprogress", "psi_action_candidates",
                      "noprogress_action_candidates")
MIDRUN_RULES = ("serial", "pred_progress", "psi_action_candidates")


def midrun(previous: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    old = [json.loads(line) for line in (previous / "trials.jsonl").open()]
    rows, policies = [], {}
    for r in old:
        if r["status"] != "evaluated":
            continue
        key = (r["domain"], r["p"], r["assignment"])
        case, durations = make_case(r["domain"], r["robots"], r["p"], r["assignment"])
        if key not in policies:
            policies[key] = RankedPolicy(case, time_limit=60.0)
        policy = policies[key]
        state = frozenset(r["post_state"])
        row = dict(domain=r["domain"], p=r["p"], assignment=r["assignment"], kind=r["kind"],
                   in_roa=policy.in_roa(state), results={})
        for rule in MIDRUN_RULES:
            res = simulate(policy, durations, rule, initial_state=state)
            try:
                check_execution(policy, durations, res, initial_state=state,
                                guaranteed=policy.in_roa(state))
                replay = "ok"
            except AssertionError as error:
                replay = str(error)
            row["results"][rule] = dict(success=res["success"], makespan=res["makespan"],
                                        replay=replay)
            if rule in r["results"] and (r["results"][rule]["success"],
                                         r["results"][rule]["makespan"]) != (
                    res["success"], res["makespan"]):
                row.setdefault("differs_from_previous", []).append(rule)
        rows.append(row)
    summary = dict(evaluated=len(rows),
                   differs_from_previous=sum(bool(r.get("differs_from_previous")) for r in rows),
                   provenance=meta, kinds={})
    for kind in ("undo", "advance"):
        group = [r for r in rows if r["kind"] == kind]
        summary["kinds"][kind] = dict(n=len(group), in_roa=sum(r["in_roa"] for r in group), rules={
            rule: dict(success=sum(r["results"][rule]["success"] for r in group),
                       replay_failures=sum(r["results"][rule]["replay"] != "ok" for r in group),
                       mean_ticks=statistics.mean(r["results"][rule]["makespan"] for r in group
                                                  if r["results"][rule]["success"]))
            for rule in MIDRUN_RULES})
    with (out_dir / "trials.jsonl").open("x") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "provenance"}, indent=1))


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("perturbation")
    p.add_argument("--out", required=True)
    p.add_argument("--count", default="300")
    m = sub.add_parser("midrun")
    m.add_argument("--previous", type=Path, required=True)
    m.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "perturbation":
        perturbation.RULES = PERTURBATION_RULES
        return perturbation.main(["--out", args.out, "--count", args.count])
    midrun(args.previous, args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
