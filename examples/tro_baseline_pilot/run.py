"""Run three explicitly scoped methods against identical small task models."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
from typing import Any

from examples.concurrency_discrimination.model import order_safe
from .cases import Episode, episodes, witness_from
from .execution import METHODS, run_episode
from .external import DEFAULT_FD, FastDownward


def json_default(value: object) -> list[str]:
    if isinstance(value, (set, frozenset)):
        if not all(isinstance(item, str) for item in value):
            raise TypeError("only string fact sets are supported")
        return sorted(item for item in value if isinstance(item, str))
    raise TypeError(type(value))


def replay(episode: Episode, result: dict[str, Any]) -> None:
    state = episode.case.start
    models = {a.name: a for a in episode.case.actions}
    committed_count = 0
    rounds = 0
    changed = False
    for event in result["trace"]:
        if event["tick"] != rounds:
            raise AssertionError("nonmonotone execution time")
        external = event.get("external")
        if external:
            change = episode.disturbance
            if changed or change is None or event["tick"] != change.tick:
                raise AssertionError("unexpected disturbance")
            if frozenset(external["before"]) != state:
                raise AssertionError("invalid pre-disturbance state")
            if set(external["add"]) != change.add or set(external["delete"]) != change.delete:
                raise AssertionError("different disturbance model")
            state = (state - change.delete) | change.add
            if frozenset(external["after"]) != state:
                raise AssertionError("invalid disturbance effects")
            if witness_from(episode.case, state) is None:
                raise AssertionError("unrecoverable disturbance")
            changed = True
        if event["kind"] != "batch":
            continue
        if state != frozenset(event["state"]):
            raise AssertionError("state discontinuity")
        if event["started"] != event["committed"]:
            raise AssertionError("mismatched start/commit")
        acts = tuple(models[n] for n in event["committed"])
        if len(set(event["committed"])) != len(acts) or not order_safe(state, acts):
            raise AssertionError("illegal concurrent execution")
        proposed = {int(k): v for k, v in event["proposed"].items()}
        admitted = {int(k): v for k, v in event["admitted"].items()}
        if set(admitted) != {a.robot for a in acts}:
            raise AssertionError("wrong participant commitments")
        for act in acts:
            if proposed[act.robot][1] != act.name or admitted[act.robot][1] != act.name:
                raise AssertionError("action not actually selected")
        # Independent STRIPS replay in every pairwise-safe batch's recorded order.
        for act in acts:
            if not act.pre <= state:
                raise AssertionError("actual preconditions missing")
            state = frozenset((state - act.delete) | act.add)
        if state != frozenset(event["next_state"]) or event["finish_tick"] != rounds + 1:
            raise AssertionError("incorrect commit state or time")
        committed_count += len(acts)
        rounds += 1
    if state != frozenset(result["final_state"]) or committed_count != result["actions"]:
        raise AssertionError("incorrect terminal accounting")
    if (episode.case.goal <= state) != (result["status"] == "goal"):
        raise AssertionError("false success or missed real goal")
    if rounds != result["rounds"]:
        raise AssertionError("incorrect round count")
    if episode.disturbance and result["status"] == "goal" and rounds >= episode.disturbance.tick and not changed:
        raise AssertionError("disturbance was silently skipped")


def observable(result):
    return [(e["kind"], e["tick"], e.get("state"), e.get("committed"), e.get("next_state"))
            for e in result["trace"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--fd", type=Path, default=DEFAULT_FD)
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error("output directory exists; choose a new directory")
    if not os.environ.get("PYTHONHASHSEED", "").isdecimal():
        parser.error("set a fixed integer PYTHONHASHSEED")
    solver = FastDownward(args.fd, args.timeout)
    args.out_dir.mkdir(parents=True)
    records: list[dict[str, Any]] = []
    for episode in episodes():
        directory = args.out_dir / episode.case.name
        initial = solver.solve(episode.case, episode.case.start, directory / "initial_fd")
        oracle = witness_from(episode.case, episode.case.start)
        if oracle is None:
            raise AssertionError("fixture has no independent solution")
        if initial.status == "unreachable":
            raise AssertionError("external unreachability contradicts independent witness")
        if initial.status == "solved" and len(initial.plan) != len(oracle):
            raise AssertionError("unit-cost A* plan disagrees with exhaustive shortest witness")
        results = {method: run_episode(episode, method, solver, directory / method, initial)
                   for method in METHODS}
        for result in results.values():
            replay(episode, result)
        paired_success = all(results[m]["status"] == "goal" for m in ("fd_native_dag", "fd_plan_bt"))
        equal = observable(results["fd_native_dag"]) == observable(results["fd_plan_bt"]) if paired_success else None
        if equal is False:
            raise AssertionError("same external plan changed semantics when compiled to BT")
        record = dict(episode=asdict(episode), independent_bfs_witness=oracle,
                      external_initial=asdict(initial), results=results,
                      native_bt_observable_equal=equal)
        with (directory / "report.json").open("x", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2, ensure_ascii=False, default=json_default)
        records.append(record)
    root = Path(__file__).resolve().parents[2]
    paths = sorted(Path(__file__).parent.glob("*.py"))
    paths += sorted((root / "examples/concurrency_discrimination").glob("*.py"))
    paths += sorted((root / "core").rglob("*.py"))
    report: dict[str, Any] = dict(schema_version=2, status="evidence_checks_passed", python=platform.python_version(),
                  py_trees=importlib.metadata.version("py_trees"), hashseed=os.environ["PYTHONHASHSEED"],
                  head=subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
                  fd=dict(path=str(solver.path), version=solver.version, search="astar(lmcut())",
                          commit=solver.commit, dirty=solver.dirty, binary_sha256=solver.binary_sha256),
                  scope="normalized current-core real-state group, NOT full original MRBTP intention-sharing runtime; "
                        "unit-cost classical team STRIPS, synchronous batches, no LLM/macros/joint actions",
                  sources={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                  cases=[dict(name=r["episode"]["case"]["name"],
                              results={m: {k: v for k, v in x.items() if k not in ("trace", "generations")}
                                       for m, x in r["results"].items()},
                              native_bt_observable_equal=r["native_bt_observable_equal"]) for r in records])
    with (args.out_dir / "summary.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=json_default)
    print(json.dumps(dict(status=report["status"], cases=[dict(name=c["name"],
                       outcome={m: [r["status"], r["rounds"], r["actions"], r["replans"]]
                                for m, r in c["results"].items()}) for c in report["cases"]]), indent=2))


if __name__ == "__main__":
    main()
