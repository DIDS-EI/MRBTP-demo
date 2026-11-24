"""python -m examples.concurrency_discrimination.run --out NEW.json"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
from time import perf_counter

from .bt import GeneratedPolicy
from .coordination import METHODS, BudgetExceeded, Reference, shortest_witness
from .model import all_cases
from .validation import replay


def json_default(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(type(value))


def run_case(case, structure_sharing=True, max_states=4096):
    policy = GeneratedPolicy(case, structure_sharing=structure_sharing)
    ref = Reference(policy, max_states=max_states)
    runs, timing = {}, {}
    for method in METHODS:
        started = perf_counter()
        runs[method] = ref.run(method)
        timing[method] = perf_counter() - started
        replay(case, runs[method])
    audit_start = perf_counter()
    audit = ref.audit()
    audit_seconds = perf_counter() - audit_start
    witness = shortest_witness(case, ref.graph, case.start)
    if witness is None:
        raise AssertionError("fixture has no independent solution")
    for method in ("serial", "same_node", "same_action", "bt_read_guard", "rank_shield"):
        if runs[method]["status"] != "goal":
            raise AssertionError(f"expected successful baseline: {case.name}/{method}")
    if case.name in {"equal", "subset", "overlap"}:
        for method in ("snapshot", "read_write"):
            if runs[method]["status"] != "repeated_configuration":
                raise AssertionError("expected deterministically blocked configuration")
            if not any(e["goal_reachable_after"] is False for e in runs[method]["trace"]):
                raise AssertionError("missing independently verified loss of reachability")
    if case.name == "occurrence_switch":
        if runs["same_node"]["rounds"] <= runs["same_action"]["rounds"]:
            raise AssertionError("node/action discrimination was not reproduced")
    return dict(
        case=asdict(case), settings=policy.settings, expanded=policy.expanded,
        bfs_witness=witness, trees=policy.trees,
        focus_selection=[asdict(s) for s in policy.select(case.focus)],
        graph=[dict(state=sorted(s), serial_rank=ref.ranks[s],
                    edges=[dict(action=a.name, successor=sorted(n)) for a, n in edges])
               for s, edges in ref.graph.items()],
        runs=runs, audit=audit,
        costs=dict(planning_seconds=policy.planning_seconds,
                   exact_precompute_seconds=ref.precompute_seconds,
                   instrumented_run_seconds=timing, audit_seconds=audit_seconds,
                   selection_query_seconds=policy.query_seconds, fresh_tree_ticks=policy.ticks,
                   cached_states=len(policy.cache), subsets_checked=ref.subsets_checked,
                   decisions=ref.decisions,
                   caveat="shared warm selection cache, trace and BFS included; not a performance comparison"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new JSON, exclusive creation")
    parser.add_argument("--structure-sharing", choices=("on", "off"), default="on")
    parser.add_argument("--max-states", type=int, default=4096)
    args = parser.parse_args()
    if args.max_states < 1:
        parser.error("--max-states must be positive")
    if args.out.exists():
        parser.error("output exists; choose a new path")
    seed = os.environ.get("PYTHONHASHSEED")
    if seed is None or not seed.isdecimal():
        parser.error("set a fixed integer PYTHONHASHSEED for reproducible planner iteration")
    results = []
    for case in all_cases():
        try:
            results.append(run_case(case, args.structure_sharing == "on", args.max_states))
        except BudgetExceeded as error:
            parser.exit(3, f"Unknown (budget exceeded): {error}\n")
    root = Path(__file__).resolve().parents[2]
    sources = sorted(Path(__file__).resolve().parent.glob("*.py"))
    sources += sorted((root / "core" / "btp").rglob("*.py"))
    sources += sorted((root / "core" / "behavior_tree").rglob("*.py"))
    report = dict(
        schema_version=1, status="passed", python=platform.python_version(),
        py_trees=importlib.metadata.version("py_trees"), pythonhashseed=seed,
        scope="symbolic synchronous batch selection adapter; not legacy runtime, not a novel scalable algorithm",
        methods=METHODS, results=results,
        source_sha256={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=json_default)
        handle.write("\n")
    print(json.dumps(dict(status="passed", output=str(args.out),
                         cases=[dict(name=r["case"]["name"],
                                     outcome={m: [v["status"], v["rounds"]] for m, v in r["runs"].items()},
                                     certified_states=r["audit"]["certified_states"],
                                     extra_vs_action=r["audit"]["additional_batch_states_vs_action"])
                                for r in results])))


if __name__ == "__main__":
    main()
