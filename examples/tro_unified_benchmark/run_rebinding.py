"""Evaluate executor rebinding on the unchanged factorial tasks and frozen MR references."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import statistics
import zipfile
from typing import Any

from examples.tro_baseline_pilot.external import FastDownward, DEFAULT_FD
from .cases import matrix
from .controllers import Repository
from .execution import run, replay
from .rebinding import METHOD
from .run import ROOT, default, source_hashes


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen_sources(solver: FastDownward) -> dict[str, str]:
    result = source_hashes()
    for folder in (ROOT / "examples/paper_reproduction/repro", solver.path):
        for path in folder.rglob("*.py"):
            if "__pycache__" not in path.parts and "builds" not in path.parts:
                result[str(path.relative_to(ROOT))] = digest(path)
    return result


def statistics_of(values: list[float]) -> dict[str, Any]:
    return dict(n=len(values), minimum=min(values) if values else None,
                median=statistics.median(values) if values else None,
                maximum=max(values) if values else None)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--fd", type=Path, default=DEFAULT_FD)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error("output directory exists")
    if not os.environ.get("PYTHONHASHSEED", "").isdecimal():
        parser.error("set an integer PYTHONHASHSEED")
    reference = args.reference.resolve()
    old_manifest = json.loads((reference / "manifest.json").read_text())
    old_summary = json.loads((reference / "summary.json").read_text())
    trials = matrix()
    actual = json.loads(json.dumps([t.manifest() for t in trials], default=default))
    if actual != old_manifest["trials"]:
        raise RuntimeError("task configurations differ from the frozen reference")
    solver = FastDownward(args.fd, timeout=5)
    if solver.version != "release-24.06" or solver.dirty:
        raise RuntimeError("requires a clean release-24.06 planner")
    for key in ("commit", "binary_sha256"):
        if getattr(solver, key) != old_manifest["fast_downward"][key]:
            raise RuntimeError("FD version differs from the frozen reference")
    sources = frozen_sources(solver)
    old_files = [reference / "manifest.json", reference / "summary.json"] + sorted(reference.glob("trial_*.json"))
    old_hashes = {str(p): digest(p) for p in old_files}
    differences = [p for p, h in old_manifest["sources"].items() if sources.get(p) != h]
    reviewed_drift = {
        "core/behavior_tree/behavior_library.py": "existing sorted library discovery; fresh MR uses current version, old MR only replayed",
        "core/btp/multi_robot_basic.py": "existing termination-reason instrumentation; fresh MR uses current version",
        "core/btp/multi_robot_optimal.py": "existing termination-reason instrumentation; optimal planner not used",
        "core/envs/gridenv/minigrid/minigrid_env.py": "existing initial_seed parameter; no MiniGrid environment in symbolic replay",
        "examples/tro_unified_benchmark/execution.py": "additive rebinding branch; original contract regressions and fresh FD/reference event check",
    }
    if set(differences) != set(reviewed_drift):
        raise RuntimeError(f"unexpected source changes relative to reviewed snapshot: {differences}")
    with zipfile.ZipFile(reference / "sources.zip") as archive:
        previous_sources = {p: archive.read(p) for p in differences}
    if any(hashlib.sha256(content).hexdigest() != old_manifest["sources"][p]
           for p, content in previous_sources.items()):
        raise RuntimeError("frozen source archive does not match its manifest")
    args.out_dir.mkdir(parents=True)
    runs = ((METHOD, METHOD, 0), ("fd_plan_bt_no_replan", "fd_plan_bt", 0),
            ("fd_plan_bt", "fd_plan_bt", 2), ("mrbtp_no_is", "mrbtp_no_is", 0),
            ("mrbtp_atomic_is", "mrbtp_atomic_is", 0))
    manifest = dict(schema_version=2, trials=actual, methods=[key for key, _, _ in runs],
                    reference=str(reference), reference_hashes=old_hashes,
                    changed_original_sources=differences, reviewed_source_drift=reviewed_drift, sources=sources,
                    budgets=dict(planning_limit=5.0, horizon=120, compute_soft_threshold=30.0,
                                 rebinding_max_replans=0, fd_monitor_max_replans=2),
                    measurements="fresh FD/rebinding/MR accounted costs in one run; historical MR costs descriptive only; fixed method order and single initial artifact per input, not statistical speedups",
                    exclusions="evidence, JSON IO and process cleanup as in the original contract; not full end-to-end timing",
                    coverage="same 144 tasks; historical MR trajectories replayed under the additive contract extension",
                    hashseed=os.environ["PYTHONHASHSEED"], python=platform.python_version(),
                    py_trees=importlib.metadata.version("py_trees"),
                    fast_downward=dict(commit=solver.commit, binary_sha256=solver.binary_sha256,
                                       version=solver.version, dirty=solver.dirty))
    with zipfile.ZipFile(args.out_dir / "sources.zip", "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sources:
            archive.write(ROOT / path, path)
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=default))
    repository = Repository(solver, args.out_dir / "planner_calls", 5)
    old_rows = {c["name"]: c for c in old_summary["cases"]}
    rows = []
    for index, trial in enumerate(trials):
        if frozen_sources(solver) != sources:
            raise RuntimeError("source changed during experiment")
        original = json.loads((reference / f"trial_{index:03d}.json").read_text())
        if original["name"] != trial.case.name:
            raise RuntimeError("reference order mismatch")
        historical = {}
        for method in ("mrbtp_no_is", "mrbtp_atomic_is"):
            report = original["results"][method]
            historical[method] = dict(old_rows[trial.case.name]["results"][method])
            historical[method]["new_replay"] = replay(trial, report)
        results = {}
        for key, method, attempts in runs:
            report = run(trial, method, repository, max_replans=attempts)
            report["replay"] = replay(trial, report)
            for cost in report["costs"]:
                for field in ("planning_seconds", "construction_seconds"):
                    if not math.isfinite(cost[field]) or cost[field] < 0:
                        raise AssertionError("invalid recorded cost")
            report["initial_artifact_plus_construction_seconds"] = sum(
                c["planning_seconds"] + c["construction_seconds"] for c in report["costs"] if c["generation"] == 0)
            report["offline_total_exceeds_5_seconds"] = report["initial_artifact_plus_construction_seconds"] > 5
            results[key] = report
        oracle = results["fd_plan_bt"]["replay"]["fault_oracle"]
        cohort = "no_fault" if trial.fault_tick is None else (
            "recoverable_fault" if oracle["status"] == "solvable" else
            "unreachable_fault" if oracle["status"] == "unreachable" else "oracle_unknown")
        current_events = json.loads(json.dumps(results["fd_plan_bt"]["events"], default=default))
        matched_fd = current_events == original["results"]["fd_plan_bt"]["events"]
        if not matched_fd:
            raise RuntimeError(f"FD execution events differ from frozen reference: {trial.case.name}")
        row = dict(name=trial.case.name, factors=trial.factors, cohort=cohort, historical_mr=historical,
                   fresh_fd_trajectory_matches_reference=matched_fd, results=results)
        (args.out_dir / f"trial_{index:03d}.json").write_text(json.dumps(row, indent=2, default=default))
        rows.append(dict(name=row["name"], factors=row["factors"], cohort=cohort,
                         historical_mr=historical, fresh_fd_trajectory_matches_reference=matched_fd,
                         results={key: {k: v for k, v in report.items() if k not in ("events", "generations")}
                                  for key, report in results.items()}))
        print(f"{index+1}/144 {trial.case.name}: " + " ".join(
            f"{key}={report['terminal']}:{report['finish_tick']}" for key, report in results.items()), flush=True)
    if frozen_sources(solver) != sources or any(digest(Path(p)) != h for p, h in old_hashes.items()):
        raise RuntimeError("source or reference changed during experiment")
    aggregates = {}
    for cohort in ("no_fault", "recoverable_fault", "unreachable_fault", "oracle_unknown"):
        selected = [r for r in rows if r["cohort"] == cohort]
        methods = {}
        for method, _, _ in runs:
            reports = [r["results"][method] for r in selected]
            methods[method] = dict(goals=sum(r["success"] for r in reports),
                                   without_replanning=sum(r["success"] and r["replans"] == 0 for r in reports),
                                   replans=sum(r["replans"] for r in reports),
                                   offline_seconds=statistics_of([r["initial_artifact_plus_construction_seconds"] for r in reports]),
                                   construction_seconds=statistics_of([r["costs"][0]["construction_seconds"] for r in reports]),
                                   recovery_seconds=statistics_of([sum(c["planning_seconds"] + c["construction_seconds"]
                                                                     for c in r["costs"] if c["generation"] > 0) for r in reports]))
        aggregates[cohort] = dict(cells=len(selected), methods=methods)
    common = [r for r in rows if r["cohort"] == "recoverable_fault" and r["results"][METHOD]["success"]
              and r["historical_mr"]["mrbtp_no_is"]["success"]]
    pairs = [r["results"][METHOD]["initial_artifact_plus_construction_seconds"] - sum(
        c["planning_seconds"] + c["construction_seconds"]
        for c in r["historical_mr"]["mrbtp_no_is"]["costs"] if c["generation"] == 0) for r in common]
    fresh_common = [r for r in rows if r["cohort"] == "recoverable_fault"
                    and r["results"][METHOD]["success"] and r["results"]["mrbtp_no_is"]["success"]]
    fresh_deltas = [r["results"][METHOD]["initial_artifact_plus_construction_seconds"]
                    - r["results"]["mrbtp_no_is"]["initial_artifact_plus_construction_seconds"] for r in fresh_common]
    summary = dict(schema_version=2, evidence_checks_passed=True, cells=144, cases=rows, aggregates=aggregates,
                   paired_fresh_offline_delta_rebinding_minus_mr=statistics_of(fresh_deltas),
                   fresh_cost_less_equal_more=[sum(d < 0 for d in fresh_deltas), sum(d == 0 for d in fresh_deltas),
                                              sum(d > 0 for d in fresh_deltas)],
                   unique_planning_calls=len(repository.cache), fresh_fd_trajectory_matches=sum(
                       r["fresh_fd_trajectory_matches_reference"] for r in rows),
                   historical_paired_offline_delta_new_rebinding_minus_old_mr=statistics_of(pairs),
                   historical_timing_warning=manifest["measurements"],
                   gate=dict(recoverable_faults_not_covered_by_rebinding=[r["name"] for r in rows
                            if r["cohort"] == "recoverable_fault" and not r["results"][METHOD]["success"]],
                             selective_continuation_generation_started=False), sources_unchanged=True,
                   reference_unchanged=True)
    (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=default))
    print(json.dumps(dict(result_path=str(args.out_dir / "summary.json"), aggregates=aggregates,
                          gate=summary["gate"]), default=default), flush=True)


if __name__ == "__main__":
    main()
