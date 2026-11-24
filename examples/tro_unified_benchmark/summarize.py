"""Offline cohort accounting; the solvability oracle never controls execution."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
from typing import Any

from examples.tro_baseline_pilot.mechanism_audit import remaining_plan
from .cases import matrix
from .execution import METHODS


def cohorts() -> dict[str, str]:
    result = {}
    for trial in matrix():
        if trial.fault_tick is None:
            result[trial.case.name] = "no_fault"
            continue
        if trial.fault_tick != 1 or min(trial.durations.values()) < 1:
            raise ValueError("cohort shortcut requires fault before any possible first completion")
        state = set(trial.case.start) - {f"P(available{r})" for r in trial.disabled}
        models = {a.name:dict(robot=a.robot, pre=a.pre, add=a.add, delete=a.delete) for a in trial.case.actions}
        path = remaining_plan(models, state, set(trial.case.goal), set(trial.disabled))
        result[trial.case.name] = "fault_solvable" if path is not None else "fault_unreachable"
    return result


def summarize(summary: dict[str, Any], cohort: dict[str, str]) -> dict[str, Any]:
    rows = summary["cases"]
    result = {}
    for label in ("no_fault", "fault_solvable", "fault_unreachable", "all_solvable"):
        subset = [row for row in rows if (cohort[row["name"]] in ("no_fault", "fault_solvable")
                                         if label == "all_solvable" else cohort[row["name"]] == label)]
        result[label] = dict(cells=len(subset), methods={})
        for method in METHODS:
            values = [row["results"][method] for row in subset]
            result[label]["methods"][method] = dict(
                goals=sum(v["success"] for v in values),
                statuses=dict(Counter(v["terminal"] for v in values)),
                fault_exposed=sum(v["fault_exposed"] for v in values),
                replans=sum(v["replans"] for v in values),
                median_planning_seconds=statistics.median(v["metrics"]["planning_seconds"] for v in values) if values else None,
                median_construction_seconds=statistics.median(v["metrics"]["construction_seconds"] for v in values) if values else None,
                median_execution_seconds=statistics.median(v["metrics"]["execution_seconds"] for v in values) if values else None,
                median_communication=statistics.median(v["communication"] for v in values) if values else None,
                median_recovery_ticks=statistics.median(
                    v["first_post_fault_finish"] - 1 for v in values
                    if v["first_post_fault_finish"] is not None) if label == "fault_solvable" else None)
    pairs = {}
    for left, right in (("mrbtp_atomic_is", "fd_native_dag"), ("mrbtp_atomic_is", "mrbtp_no_is")):
        for label in ("no_fault", "fault_solvable"):
            eligible = [r for r in rows if cohort[r["name"]] == label and
                        r["results"][left]["success"] and r["results"][right]["success"]]
            delta = [r["results"][left]["finish_tick"] - r["results"][right]["finish_tick"] for r in eligible]
            pairs[f"{left}_minus_{right}_{label}"] = dict(
                common_goals=len(eligible), faster=sum(d < 0 for d in delta),
                equal=sum(d == 0 for d in delta), slower=sum(d > 0 for d in delta),
                deltas=dict(Counter(delta)))
    result["makespan_pairs"] = pairs
    result["fd_pairs_equal"] = sum(r["fd_pair_equal"] is True for r in rows)
    result["unique_planning_calls"] = summary["unique_planning_calls"]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new output file")
    cohort = cohorts()
    summaries = [json.loads((p / "summary.json").read_text()) for p in args.runs]
    report = dict(schema_version=1, cohort_counts=dict(Counter(cohort.values())),
                  scope="deterministic factorial cells; hashes are not independent task samples; timings descriptive only",
                  runs={str(p):summarize(s, cohort) for p,s in zip(args.runs, summaries)})
    if len(summaries) == 2:
        a, b = summaries
        if [r["name"] for r in a["cases"]] != [r["name"] for r in b["cases"]]:
            raise ValueError("hash comparison requires the same ordered case set")
        keys = ("terminal", "success", "finish_tick", "replans", "communication", "fault_exposed")
        report["hashseed_comparison"] = dict(
            sources_equal=a["sources"] == b["sources"],
            differences=[dict(name=left["name"], method=m,
                         changes={k:[left["results"][m][k],right["results"][m][k]] for k in keys
                                  if left["results"][m][k]!=right["results"][m][k]})
                         for left,right in zip(a["cases"],b["cases"]) for m in METHODS
                         if any(left["results"][m][k]!=right["results"][m][k] for k in keys)])
    with args.out.open("x") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
