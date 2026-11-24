"""Finite follow-up: two frozen initial inputs, 15 s then at most 30 s."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
from time import perf_counter
from typing import Any
import zipfile

from .cases import matrix
from .controllers import Artifact, Repository, generate
from .execution import run, replay
from .run import default

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "outputs/tro_unified_benchmark/matrix_seed0_v1"


def planning_key(case: Any) -> str:
    return hashlib.sha256(json.dumps(dict(actions=[dict(robot=a.robot, name=a.name,
        pre=sorted(a.pre), add=sorted(a.add), delete=sorted(a.delete)) for a in case.actions],
        start=sorted(case.start), goal=sorted(case.goal)), sort_keys=True).encode()).hexdigest()


def verify_files(hashes: dict[str, str]) -> None:
    mismatches = [p for p, digest in hashes.items()
                  if hashlib.sha256((ROOT / p).read_bytes()).hexdigest() != digest]
    if mismatches:
        raise RuntimeError(f"frozen sources changed: {mismatches}")


class InitialOnlyRepository(Repository):
    def __init__(self, case: Any, artifact: Artifact):
        self.case, self.artifact = case, artifact
        self.deferred = []

    def get(self, kind: str, case: Any, state: Any) -> Artifact:
        if kind != "mr" or planning_key(case) != planning_key(self.case):
            raise RuntimeError("this follow-up permits only the two declared MR inputs")
        if state == self.case.start:
            return self.artifact
        self.deferred.append(sorted(state))
        return Artifact("recovery_outside_followup_unknown", 0.0,
                        detail=dict(executed=False, reason="no additional planning inputs authorized"))


def bounded_attempts(case: Any, folder: Path, sources: dict[str, str]) -> tuple[list[dict[str, Any]], Artifact | None]:
    attempts = []
    accepted = None
    for limit in (15.0, 30.0):
        verify_files(sources)
        start = perf_counter()
        artifact = generate(case, case.start, limit)
        elapsed = perf_counter() - start
        if not math.isfinite(artifact.seconds) or artifact.seconds < 0:
            raise RuntimeError("invalid planning cost")
        row = dict(limit_seconds=limit, status=artifact.status,
                   artifact_seconds=artifact.seconds,
                   call_seconds_including_cleanup=elapsed,
                   post_artifact_cleanup_seconds=max(0.0, elapsed-artifact.seconds),
                   detail=artifact.detail)
        attempts.append(row)
        (folder / f"attempt_{int(limit)}s.json").write_text(json.dumps(row, indent=2))
        verify_files(sources)
        if artifact.status == "generated_not_solvability_proof":
            accepted = artifact
            break
        if artifact.status != "timeout_unknown":
            raise RuntimeError(f"unexpected attempt status: {artifact.status}")
    return attempts, accepted


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error("choose a new output directory")
    if os.environ.get("PYTHONHASHSEED") != "0":
        parser.error("this fixed follow-up uses PYTHONHASHSEED=0")
    baseline = json.loads((BASELINE / "summary.json").read_text())
    original_manifest = json.loads((BASELINE / "manifest.json").read_text())
    verify_files(baseline["sources"])
    rows = {row["name"]: row for row in baseline["cases"]}
    targets = [t for t in matrix() if rows[t.case.name]["results"]["fd_native_dag"]["success"]
               and rows[t.case.name]["results"]["mrbtp_no_is"]["terminal"] == "timeout_unknown"]
    original_trials = {t["case"]["name"]: t for t in original_manifest["trials"]}
    groups: dict[str, list[Any]] = {}
    for trial in targets:
        if json.dumps(trial.manifest(), sort_keys=True, default=default) != json.dumps(
                original_trials[trial.case.name], sort_keys=True):
            raise RuntimeError("task generator no longer matches frozen manifest")
        groups.setdefault(planning_key(trial.case), []).append(trial)
    if len(targets) != 8 or len(groups) != 2 or {t.case.robots for t in targets} != {4, 6}:
        raise RuntimeError("the two-input/eight-cell scope changed")
    sources = dict(baseline["sources"])
    for folder in ("examples/paper_reproduction/repro", "examples/tro_unified_benchmark"):
        for file in (ROOT / folder).rglob("*.py"):
            sources[str(file.relative_to(ROOT))] = hashlib.sha256(file.read_bytes()).hexdigest()
    args.out_dir.mkdir(parents=True)
    manifest = dict(schema_version=1, baseline=str(BASELINE), hashseed="0",
                    python=platform.python_version(), py_trees=importlib.metadata.version("py_trees"), sources=sources,
                    input_groups=[dict(input_sha256=key, cells=[t.case.name for t in values])
                                  for key,values in groups.items()],
                    contract=dict(limits=[15,30], stop="success or final 30 s timeout; at most four calls",
                        model_and_planner="unchanged from frozen 5-s matrix",
                        durations_and_faults="unchanged in affected cells only",
                        execution_budget=dict(horizon=120, max_replans=2, compute_soft_threshold=120),
                        execution_budget_reason="avoid the old 30-s total threshold confounding a 30-s initial call",
                        recovery_calls="not permitted beyond declared initial inputs; deferred as unknown",
                        fd="reuse original fixed-budget results as references; no new FD calls",
                        evidence="real trace replay; not new full-matrix or timing competition",
                        accounting="call elapsed includes cleanup; existing diagnostic/I/O exclusions remain; no speed ratio"))
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    with zipfile.ZipFile(args.out_dir / "sources.zip", "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative in sorted(sources):
            archive.write(ROOT / relative, relative)
    output = []
    for key, trials in groups.items():
        directory = args.out_dir / f"n{trials[0].case.robots}"
        directory.mkdir()
        attempts, artifact = bounded_attempts(trials[0].case, directory, sources)
        group = dict(input_sha256=key, robots=trials[0].case.robots,
                     cells=[t.case.name for t in trials], attempts=attempts, results=[])
        if artifact is not None:
            repository = InitialOnlyRepository(trials[0].case, artifact)
            for trial in trials:
                verify_files(sources)
                variants = {}
                for method in ("mrbtp_no_is", "mrbtp_atomic_is"):
                    start = perf_counter()
                    result = run(trial, method, repository, horizon=120, max_replans=2, compute_budget=120)
                    result["execution_followup_call_seconds"] = perf_counter()-start
                    result["replay"] = replay(trial, result)
                    variants[method] = result
                reference = {m:rows[trial.case.name]["results"][m] for m in ("fd_native_dag", "fd_plan_bt")}
                (directory / f"{trial.case.name}.json").write_text(json.dumps(
                    dict(name=trial.case.name, results=variants, original_fd_reference=reference),
                    indent=2, default=default))
                group["results"].append(dict(name=trial.case.name,
                    results={m:{k:v for k,v in r.items() if k not in ("events", "generations")}
                             for m,r in variants.items()}, original_fd_reference=reference))
            group["deferred_recovery_requests"] = repository.deferred
        output.append(group)
        (directory / "summary.json").write_text(json.dumps(group, indent=2, default=default))
        print(json.dumps(dict(robots=group["robots"], attempts=attempts,
                             execution_cells=len(group["results"])), indent=2), flush=True)
    verify_files(sources)
    (args.out_dir / "summary.json").write_text(json.dumps(dict(schema_version=1,
        evidence_checks_passed=True, scope="two-input finite follow-up, not full-matrix rerun",
        baseline_unchanged=True, groups=output), indent=2, default=default))


if __name__ == "__main__":
    main()
