"""Additional closed-loop MuJoCo cases. Run as a script from the demo repository.

Registration is process-local: no change to the original runner or environment.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
OG = PROJECT / "experiments/restaurant_og_v2"
sys.path[:0] = [str(OG), str(PROJECT)]
from crosstree import domains, runner
from crosstree.protect_scene import TASKS, _inspect, _pick
from crosstree.world import CrossTreeWorld

DEFAULT_OUT = PROJECT.parent / "IEEE-TRO-MRBTP/IEEE-TRO-MRBTP_修改版/new_experiments_20261213"
OUT = Path(os.environ.get("TRO_OUT", DEFAULT_OUT))
BASE = runner.make_scene
CASES = ("relay", "kitting", "sorting")
RULES = ("serial", "psi_action_candidates", "noprogress_action_candidates", "bt_gate", "bt_gate_is")
TASKS["kitting"] = dict(TASKS["franka_protect"], title="Two-component kit with independent inspection")
TASKS["sorting"] = dict(TASKS["franka_protect"], title="One sample, one retained part",
                        stations={"binA": [-.5, .02, .72], "binB": [.5, .02, .72],
                                  "sample": [0., 0., .72], "holdA": [-.36, .18, .72],
                                  "holdB": [.36, .18, .72]})
runner.ARM_TASKS = (*runner.ARM_TASKS, "kitting", "sorting")


def make_scene(name, seed, level):
    task, scene, rand = BASE("og_triple_franka" if name == "relay" else name, seed, level)
    if name == "relay":
        task["id"] = name
    if name in ("kitting", "sorting"):
        task["goal"].remove("Inspected(batch)")
        task["goal"].extend(["Checked(partA)", "Checked(partB)"] if name == "kitting"
                            else ["Clear(binA)", "Clear(binB)", "Filled(sample)"])
    return task, scene, rand


def rows(task):
    if task["id"] == "relay":
        stations = ["source", "handoff0", "handoff1", "goal"]
        return [_pick(f"arm{i}", "parcel", a, b)
                for i, (a, b) in enumerate(zip(stations, stations[1:]))]
    actions = []
    for i, side in enumerate("AB"):
        arm, part, src = f"arm{i}", f"part{side}", f"bin{side}"
        if task["id"] == "kitting":
            actions.append(_pick(arm, part, src, f"desk{side}"))
            job, pre, _, delete = _inspect(arm, part, {f"At({part},desk{side})"})
            job["records"] = [f"Checked({part})"]
            actions.append((job, pre, frozenset(job["records"]), delete))
        else:
            # Either lot can supply the sample. Both lots must leave their source.
            # The one-way output bins are a task constraint, not a simulated latch.
            job, pre, add, delete = _pick(arm, part, src, "sample")
            actions.append((job, pre, add | {"Filled(sample)"}, delete))
            actions.append(_pick(arm, part, src, f"hold{side}"))
    return actions


class World(CrossTreeWorld):
    def observe(self):
        facts = super().observe()
        if any(f"At(part{side},sample)" in facts for side in "AB"):
            facts.add("Filled(sample)")
        return facts


domains.DOMAINS.update({name: rows for name in CASES})
runner.make_scene = make_scene
runner.CrossTreeWorld = World


def execute(args):
    case, rule, seed = args
    path = OUT / "closed_loop" / f"{case}__{rule}__s{seed}.json"
    if path.exists():
        return path.stem + " cached"
    result = runner.run(case, rule, seed, level=1.0, limit=900.)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1, default=list))
    return (path.stem, result["reason"], result.get("makespan_s"),
            result.get("failure"), result.get("skill_failures"))


def worker(jobs):
    if jobs:
        subprocess.run([sys.executable, "-B", __file__, "--worker", json.dumps(jobs)], check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="+", default=CASES)
    ap.add_argument("--rules", nargs="+", default=RULES)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--worker")
    opt = ap.parse_args()
    if opt.worker:
        for job in json.loads(opt.worker):
            print(execute(job), flush=True)
        sys.exit()
    jobs = [(c, r, i) for i in range(opt.seeds) for c in opt.cases for r in opt.rules]
    with ThreadPoolExecutor(opt.jobs) as pool:
        list(pool.map(worker, [jobs[i::opt.jobs] for i in range(opt.jobs)]))
