"""One bounded minimal-instance round with priority and monitor/replan controls."""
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
from .coordination import METHODS, BudgetExceeded, Reference, batch_successor, shortest_witness
from .model import all_cases, minimal_domain_cases
from .online import replay_online, run_monitor_replan
from .run import json_default
from .validation import replay_reference


def strict_gain(candidate: dict, controls: list[dict]) -> bool:
    if candidate["status"] != "goal":
        return False
    if any("unknown" in r["status"] for r in controls):
        return False
    successful = [r["rounds"] for r in controls if r["status"] == "goal"]
    return not successful or candidate["rounds"] < min(successful)


def run_minimal_case(case, *, structure_sharing=False, max_states=4096):
    priorities = (tuple(range(case.robots)), tuple(reversed(range(case.robots))))
    online = {}
    for priority in priorities:
        result = run_monitor_replan(case, priority, structure_sharing=structure_sharing)
        replay_online(case, result)
        online[str(priority)] = result
    refs = {p: Reference(GeneratedPolicy(case, structure_sharing=structure_sharing),
                         max_states=max_states, priority=p) for p in priorities}
    groups = []
    evidence = []
    gains = []
    for priority, ref in refs.items():
        runs = {m: ref.run(m) for m in METHODS}
        for result in runs.values():
            replay_reference(case, result, structure_sharing=structure_sharing, max_states=max_states)
        audit = ref.audit()
        for state, rank in ref.ranks.items():
            if rank in (None, 0):
                continue
            certified, _ = ref.choose(state, "rank_shield")
            conservative, reasons = ref.choose(state, "same_action")
            accepted_names = {a.name for a in certified}
            switches = [r for r in reasons if r.get("accepted") is False
                        and r.get("predicted_action") is not None
                        and r["predicted_action"] != r.get("action")
                        and r.get("action") in accepted_names]
            if len(certified) > len(conservative) and switches:
                alternatives = [other.choose(state, "same_action")[0] for other in refs.values()]
                candidate = ref.run("rank_shield", state)
                simple = [other.run(m, state) for other in refs.values()
                          for m in ("same_action", "serial", "read_write", "bt_read_guard")]
                monitors = [run_monitor_replan(case, p, start=state,
                                                structure_sharing=structure_sharing) for p in priorities]
                for monitor in monitors:
                    replay_online(case, monitor)
                for control in [candidate] + simple:
                    replay_reference(case, control, structure_sharing=structure_sharing, max_states=max_states)
                successful = [r for r in simple + monitors if r["status"] == "goal"]
                best = min((r["rounds"] for r in successful), default=None)
                item = dict(state=sorted(state), priority=priority, switches=switches,
                            certified_batch=[a.name for a in certified],
                            same_action_batch=[a.name for a in conservative],
                            best_priority_batch=max(len(b) for b in alternatives),
                            rank_before=rank, rank_after=ref.ranks[batch_successor(state, certified)],
                            rank_rounds=candidate["rounds"], best_simple_rounds=best,
                            monitor_runs=monitors, candidate_run=candidate, control_runs=simple,
                            simple_runs=[dict(method=r["method"], priority=r["priority"],
                                              status=r["status"], rounds=r["rounds"], actions=r["actions"])
                                         for r in simple])
                evidence.append(item)
                if strict_gain(candidate, simple + monitors):
                    gains.append(item)
        result = online[str(priority)]
        for event in result["trace"]:
            state = frozenset(event["next_state"])
            event["posthoc_goal_reachable"] = (
                shortest_witness(case, ref.graph, state) is not None if state in ref.graph else None)
        final = frozenset(result["final_state"])
        posthoc = shortest_witness(case, ref.graph, final) if final in ref.graph else None
        groups.append(dict(priority=priority, runs=runs, monitor_replan=result, audit=audit,
                           posthoc_final_goal_reachable=None if final not in ref.graph else posthoc is not None,
                           costs=dict(initial_planning_seconds=ref.policy.planning_seconds,
                                      expanded=ref.policy.expanded,
                                      exact_precompute_seconds=ref.precompute_seconds,
                                      fresh_tree_ticks=ref.policy.ticks,
                                      subsets_checked=ref.subsets_checked,
                                      caveat="exact-reference warm cache and audit instrumentation; not a timing ranking")))
    return dict(case=asdict(case), settings=next(iter(refs.values())).policy.settings,
                trees=next(iter(refs.values())).policy.trees,
                graph=[dict(state=sorted(s), edges=[dict(action=a.name, successor=sorted(n)) for a, n in edges])
                       for s, edges in next(iter(refs.values())).graph.items()],
                priorities=groups, different_action_evidence=evidence,
                strict_gain_candidates=gains,
                caveat="priority envelope is a retrospective strong comparator, not an oracle-controlled policy")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--max-states", type=int, default=4096)
    parser.add_argument("--structure-sharing", choices=("on", "off"), default="off")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("output exists; choose a new path")
    if args.max_states < 1:
        parser.error("--max-states must be positive")
    seed = os.environ.get("PYTHONHASHSEED")
    if seed is None or not seed.isdecimal():
        parser.error("set a fixed integer PYTHONHASHSEED")
    started = perf_counter()
    try:
        reports = [run_minimal_case(c, structure_sharing=args.structure_sharing == "on",
                                   max_states=args.max_states)
                   for c in all_cases() + minimal_domain_cases()]
    except (BudgetExceeded, RuntimeError) as error:
        parser.exit(3, f"Unknown (budget/planning error): {error}\n")
    evidence = sum(len(r["different_action_evidence"]) for r in reports)
    gain_count = sum(len(r["strict_gain_candidates"]) for r in reports)
    decision = ("continue_validation_only" if gain_count else "archive_current_minimal_candidate")
    root = Path(__file__).resolve().parents[2]
    sources = sorted(Path(__file__).resolve().parent.glob("*.py"))
    sources += sorted((root / "core" / "btp").rglob("*.py"))
    sources += sorted((root / "core" / "behavior_tree").rglob("*.py"))
    report = dict(schema_version=2, status="completed_and_replayed", decision=decision,
                  python=platform.python_version(), py_trees=importlib.metadata.version("py_trees"),
                  pythonhashseed=seed, structure_sharing=args.structure_sharing,
                  contract="finite deterministic fully observed synchronous atomic batches; no intentions, faults or exogenous events",
                  controls=dict(priority_variation="fixed forward and reverse orders; no robot renumbering or planner reordering",
                                monitor_replan="independent fresh policies, read/write batches, local alarms, same-action recovery; no oracle",
                                max_rounds=100, max_replans=2),
                  different_action_evidence=evidence, strict_gain_candidates=gain_count,
                  elapsed_seconds=perf_counter() - started, results=reports,
                  source_sha256={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                  interpretation="zero gain archives this bounded candidate only; positive gain still needs monitor comparison and scalable certificate")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=json_default)
        handle.write("\n")
    print(json.dumps(dict(status=report["status"], decision=decision,
                         output=str(args.out), different_action_evidence=evidence,
                         strict_gain_candidates=gain_count,
                         cases=[dict(name=r["case"]["name"],
                                     priorities=[dict(priority=p["priority"],
                                                      outcomes={m: [v["status"], v["rounds"]] for m, v in p["runs"].items()},
                                                      monitor=[p["monitor_replan"]["status"], p["monitor_replan"]["rounds"],
                                                               p["monitor_replan"]["replans"]],
                                                      extra_vs_action=p["audit"]["additional_batch_states_vs_action"])
                                                 for p in r["priorities"]]) for r in reports])))


if __name__ == "__main__":
    main()
