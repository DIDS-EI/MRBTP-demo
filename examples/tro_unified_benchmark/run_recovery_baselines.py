"""Pilot controls on frozen original-task world-state probes, with a declared split."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter
import statistics
import zipfile

from examples.paper_reproduction.repro.legacy_runtime import build_runtime
from examples.tro_baseline_pilot.external import FastDownward
from .audit_original_tasks import ROOT, convert, instances, sources, write
from .recovery_baselines import OriginalTree, execute, library_bt, regression_bt


class DirectPlan:
    def __init__(self, plan):
        self.plan = plan

    def reset(self):
        self.cursor = 0

    def propose(self, state):
        if self.cursor == len(self.plan):
            return None
        name = self.plan[self.cursor]
        self.cursor += 1
        return name


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--reference", type=Path, default=ROOT / "outputs/tro_original_recovery_audit_20261111/run_v2")
    args = parser.parse_args()
    if args.out_dir.exists() or os.environ.get("PYTHONHASHSEED") != "0":
        parser.error("requires new output path and PYTHONHASHSEED=0")
    solver = FastDownward(timeout=5)
    if solver.version != "release-24.06":
        raise RuntimeError("unexpected planner build")
    references = {str(p): digest(p) for p in args.reference.rglob("*.json")}
    frozen = sources()
    specs = []
    for name, lists, start, goal, conflict_fn, provenance in instances():
        prior = json.loads((args.reference/name/"domain.json").read_text())
        domain = convert(name, lists, start, goal)
        assert json.loads(json.dumps(asdict(domain), default=lambda v: sorted(v))) == prior["domain"]
        fd = json.loads((args.reference/name/"fd_prefix_audit.json").read_text())
        native = json.loads((args.reference/name/"native_audit.json").read_text())
        observations = fd["rows"]+native["rows"]
        training = {(frozenset(r["state"]), r["failed"]) for r in fd["rows"] if r["prefix_length"] % 2 == 0}
        probes = {}
        for row in observations:
            key = frozenset(row["state"]), row["failed"]
            if key not in probes:
                probes[key] = dict(state=sorted(key[0]), failed=key[1],
                                   split="construction" if key in training else "held_out_state",
                                   source_status=row["full_domain"]["status"], origins=[])
            probes[key]["origins"].append(dict(family=row["family"], index=row.get("prefix_length", row.get("nominal_tick"))))
        specs.append((domain, lists, conflict_fn, provenance, training, list(probes.values()), tuple(fd["initial_plan"]["plan"])))
    args.out_dir.mkdir(parents=True)
    manifest = dict(schema_version=1, source_hashes=frozen, reference_hashes=references,
                    fd=dict(commit=solver.commit, binary_sha256=solver.binary_sha256), hashseed=0,
                    protocol=dict(tasks="three archived original tasks, no capability or action changes",
                    evaluation="same real state and failed robot; common quiescent serialized recovery, NOT continuation of original in-flight/BT progress",
                    original_mr="original preplanned BTML, fixed robot-order reactive tick through proposal leaves; no replan; native checkpoint results remain separate",
                    regression="generic backward regression of whole conjunction, no initial-state early stop or subset pruning; rank-ordered guarded py_trees BT",
                    regression_budgets=[32,128,512], per_failure_graph_seconds=5,
                    plan_library="FD plans from even-index initial nominal plan prefixes; offline executor rebinding (local-state roles consistent, shared-only actions independent); suffix and stronger subsequence-closed variants; both pay full recorded planning costs; no probe lookup online",
                    held_out="exclude exact state/failed tuples used for construction; same tasks, not independent unseen-task generalization",
                    failure_knowledge="all methods know identities eligible for one permanent failure; libraries compiled for each identity",
                    fairness="coverage and measured pilot cost, not equal total compute or statistical speedup; graph cap and FD call budget differ",
                    timing="generation and actual py_trees construction charged, planner input/output included as wrapper measures; verification/manifest/snapshot IO excluded; symbolic durations not physical latency",
                    native_probes="native world states are imported as quiescent probes for ALL methods; no claim this cancels or preserves source in-flight actions"),
                    split=[dict(task=d.name, probes=rows) for d,_,_,_,_,rows,_ in specs])
    write(args.out_dir/"manifest.json", manifest)
    with zipfile.ZipFile(args.out_dir/"sources.zip", "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in frozen:
            archive.write(ROOT/path, path)
    summaries = []
    for domain, lists, conflict_fn, provenance, training, probes, initial_plan in specs:
        folder = args.out_dir/domain.name
        folder.mkdir()
        write(folder/"domain.json", dict(domain=asdict(domain), provenance=provenance))
        durations = {a.name:a.duration for group in lists for a in group}
        controllers, builds = {}, {}
        for cap in (32,128,512):
            method = f"regression_bt_{cap}"
            controllers[method], builds[method] = {}, []
            for failed in range(domain.robots):
                controller, evidence = regression_bt(domain, failed, cap)
                controllers[method][failed] = controller
                builds[method].append(evidence)
            print(f"{domain.name} {method}: built", flush=True)
        plans, calls = [initial_plan], []
        for index, (state, failed) in enumerate(sorted(training, key=lambda k:(k[1], tuple(sorted(k[0]))))):
            result = solver.solve(replace(domain, actions=tuple(a for a in domain.actions if a.robot != failed)),
                                  state, folder/"offline_library"/f"call_{index:03d}")
            if result.status == "error":
                raise RuntimeError(result.directory)
            calls.append(dict(state=sorted(state), failed=failed, **asdict(result)))
            if result.status == "solved":
                plans.append(result.plan)
            print(f"{domain.name} library construction {index+1}/{len(training)}", flush=True)
        nominal_call = solver.solve(domain, domain.start, folder/"offline_library"/"nominal")
        if nominal_call.status != "solved" or nominal_call.plan != initial_plan:
            raise RuntimeError("nominal plan no longer matches frozen split")
        for method, skips in (("plan_library", False), ("plan_library_subsequences", True)):
            controllers[method], builds[method] = {}, []
            for failed in range(domain.robots):
                controller, evidence = library_bt(domain, failed, plans, allow_skips=skips)
                controllers[method][failed] = controller
                builds[method].append(evidence)
        write(folder/"offline_library_calls.json", dict(nominal=asdict(nominal_call), construction=calls))
        started = perf_counter()
        runtime = build_runtime(lists, domain.start, domain.goal, conflict_fn=conflict_fn, atom_is=False,
                                comp_is=False, max_time=20, max_expansions=20000)
        mr_generation = perf_counter()-started
        if runtime.plan_result.solved and not runtime.plan_result.timed_out:
            controllers["original_mr"], builds["original_mr"] = {}, []
            for failed in range(domain.robots):
                started = perf_counter()
                controller = OriginalTree(domain, deepcopy(runtime.plan_result.btml_list), failed)
                controllers["original_mr"][failed] = controller
                builds["original_mr"].append(dict(nodes=controller.node_count, failed=failed,
                                                adaptation_seconds=perf_counter()-started))
        build_report = dict(methods=builds, plan_library_planning_seconds=nominal_call.seconds+sum(c["seconds"] for c in calls),
                            original_mr_generation_and_native_construction_seconds=mr_generation,
                            original_mr_solved=runtime.plan_result.solved, original_mr_timed_out=runtime.plan_result.timed_out,
                            original_mr_native_nodes=sum(len(list(t.root.iterate())) for t in runtime.bt_list))
        write(folder/"builds.json", build_report)
        for method, policies in controllers.items():
            if method == "original_mr":
                write(folder/"original_mr_trees.json", [__import__("py_trees").display.ascii_tree(t.root) for t in runtime.bt_list])
                continue
            write(folder/f"{method}_rules.json", {str(f):[asdict(r) for r in p.rules] for f,p in policies.items()})
        rows = []
        for index, probe in enumerate(probes):
            state, failed = frozenset(probe["state"]), probe["failed"]
            results = {method:execute(domain, policies[failed], state, failed, durations)
                       for method,policies in controllers.items()}
            online = solver.solve(replace(domain, actions=tuple(a for a in domain.actions if a.robot != failed)),
                                  state, folder/"online_reference"/f"call_{index:03d}")
            if online.status == "error":
                raise RuntimeError(online.directory)
            reference = dict(planner=asdict(online), success=False, online_task_planner_calls=1)
            if online.status == "solved":
                reference.update(execute(domain, DirectPlan(online.plan), state, failed, durations))
                reference["online_task_planner_calls"] = 1
            if online.status == "unreachable":
                assert not any(r["success"] for r in results.values())
            results["online_fd"] = reference
            rows.append(dict(**probe, results=results))
            print(f"{domain.name}: probe {index+1}/{len(probes)} {probe['split']}", flush=True)
        write(folder/"evaluation.json", dict(rows=rows))
        aggregates = {}
        for split in ("construction","held_out_state"):
            selected = [r for r in rows if r["split"] == split]
            aggregates[split] = dict(probes=len(selected), full_domain_status=dict(Counter(r["results"]["online_fd"]["planner"]["status"] for r in selected)),
                methods={m:dict(success=sum(r["results"][m]["success"] for r in selected),
                                terminal=dict(Counter(r["results"][m].get("terminal",r["results"][m].get("planner",{}).get("status")) for r in selected)),
                                execution_seconds_median=statistics.median([r["results"][m]["execution_seconds"] for r in selected if "execution_seconds" in r["results"][m]]) if any("execution_seconds" in r["results"][m] for r in selected) else None,
                                execution_timed_probes=sum("execution_seconds" in r["results"][m] for r in selected))
                         for m in rows[0]["results"]})
        summaries.append(dict(task=domain.name, builds=build_report, aggregates=aggregates))
        print(json.dumps(dict(task=domain.name, aggregates=aggregates)), flush=True)
    assert sources() == frozen
    assert all(digest(Path(p)) == h for p,h in references.items())
    write(args.out_dir/"summary.json", dict(schema_version=1, tasks=summaries, sources_unchanged=True,
            references_unchanged=True, selective_new_algorithm=False,
            conclusion_scope="pilot of explicitly implemented generic controls, no third-party reproduction or novelty claim"))
    print(json.dumps(dict(summary=str(args.out_dir/"summary.json"))), flush=True)


if __name__ == "__main__":
    main()
