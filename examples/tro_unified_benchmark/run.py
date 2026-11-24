"""Run the preregistered four-group factorial benchmark without overwriting data."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import zipfile
from typing import Any

from examples.tro_baseline_pilot.external import FastDownward, DEFAULT_FD
from .cases import matrix
from .controllers import Repository
from .execution import METHODS, run, replay

ROOT = Path(__file__).resolve().parents[2]


def default(value: Any) -> Any:
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(type(value).__name__)


def source_hashes() -> dict[str, str]:
    files = set((ROOT / "core").rglob("*.py"))
    for folder in ("examples/tro_unified_benchmark", "examples/tro_baseline_pilot",
                   "examples/concurrency_discrimination"):
        files.update((ROOT / folder).glob("*.py"))
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--fd", type=Path, default=DEFAULT_FD)
    parser.add_argument("--planning-limit", type=float, default=5.0)
    parser.add_argument("--horizon", type=int, default=120)
    parser.add_argument("--max-replans", type=int, default=2)
    parser.add_argument("--compute-budget", type=float, default=30.0)
    parser.add_argument("--limit-cases", type=int, default=None)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error("output directory exists")
    if not os.environ.get("PYTHONHASHSEED", "").isdecimal():
        parser.error("set a fixed integer PYTHONHASHSEED")
    if min(args.planning_limit, args.horizon, args.compute_budget) <= 0 or args.max_replans < 0:
        parser.error("invalid budgets")
    trials = matrix()
    if args.limit_cases is not None:
        if args.limit_cases <= 0:
            parser.error("limit-cases must be positive")
        trials = trials[:args.limit_cases]
    solver = FastDownward(args.fd, timeout=args.planning_limit)
    args.out_dir.mkdir(parents=True)
    sources = source_hashes()
    with zipfile.ZipFile(args.out_dir / "sources.zip", "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative in sources:
            archive.write(ROOT / relative, relative)
    git = subprocess.check_output(["git", "-C", str(ROOT), "status", "--short"], text=True)
    manifest = dict(schema_version=1, trials=[t.manifest() for t in trials],
                    matrix_total=144, subset=args.limit_cases is not None,
                    methods=METHODS, budgets=dict(planning_limit=args.planning_limit,
                    horizon=args.horizon, max_replans=args.max_replans, compute_budget=args.compute_budget),
                    contract=dict(duration="start at t, finish at t+d; effects only at finish",
                                  order="fault/cancel, finishes, true goal, select/admit; replan only quiescent",
                                  safety="real pre at start/finish; same robot and negative effect/pre/add interference",
                                  fault="permanent robot disable at boundary 1; remove availability and cancel inflight",
                                  intentions="ordered effects of admitted inflight actions only; blocked proposals not published",
                                  core="MABTP queue_dedup on, structure_sharing off; proposed nodes do not commit",
                                  fairness="shared artifact per model/state, full original planning cost charged to each method",
                                  timing="logical ticks exclude planning wall time; charged compute recorded separately",
                                  optimization="FD unit-action-cost astar(lmcut), not temporal makespan optimal",
                                  guarantees="normalized benchmark adapters, not certified submission runtime or sigma_rho"),
                    head=subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
                    git_status=git, sources=sources, hashseed=os.environ["PYTHONHASHSEED"],
                    python=platform.python_version(), py_trees=importlib.metadata.version("py_trees"),
                    fast_downward=dict(commit=solver.commit, dirty=solver.dirty,
                                       binary_sha256=solver.binary_sha256, version=solver.version))
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=default))
    repository = Repository(solver, args.out_dir / "planner_calls", args.planning_limit)
    rows = []
    for index, trial in enumerate(trials):
        if source_hashes() != sources:
            raise RuntimeError("source changed after freezing; this run is not a valid comparison")
        results = {}
        for method in METHODS:
            result = run(trial, method, repository, horizon=args.horizon,
                         max_replans=args.max_replans, compute_budget=args.compute_budget)
            result["replay"] = replay(trial, result)
            results[method] = result
        left, right = results["fd_native_dag"], results["fd_plan_bt"]
        paired = left["events"] == right["events"] and left["terminal"] == right["terminal"]
        if not paired:
            if any(r["terminal"] in ("compute_budget_unknown", "timeout_unknown", "resource_or_incomplete_unknown")
                   for r in (left, right)):
                paired = None
            else:
                raise AssertionError("FD native/BT trajectories differ under the common contract")
        row = dict(name=trial.case.name, factors=trial.factors, results=results, fd_pair_equal=paired)
        (args.out_dir / f"trial_{index:03d}.json").write_text(json.dumps(row, indent=2, default=default))
        rows.append(dict(name=trial.case.name, factors=trial.factors, fd_pair_equal=paired,
                         results={m:{k:v for k,v in r.items() if k not in ("events", "generations")}
                                  for m,r in results.items()}))
        print(f"{index+1}/{len(trials)} {trial.case.name}: " + " ".join(
            f"{m}={r['terminal']}:{r['metrics']['logical_makespan']}" for m,r in results.items()), flush=True)
    if source_hashes() != sources:
        raise RuntimeError("source changed during the run")
    summary = dict(schema_version=1, evidence_checks_passed=True, cases=rows,
                   unique_planning_calls=len(repository.cache), sources=sources)
    (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=default))


if __name__ == "__main__":
    main()
