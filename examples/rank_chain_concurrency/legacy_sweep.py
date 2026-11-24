"""Run the random suite on the paper reproduction runtime (atomic intention sharing).

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.legacy_sweep \
        --out outputs/rank_chain_concurrency/legacy_sweep.json

The runtime plans with its own Algorithm 2 implementation and ticks robots in
order with intention sharing off and on (``examples/tro_baseline_pilot``).
Durations are update thresholds of that runtime, not the time model of
``executor.py``; makespans are therefore not comparable across the two.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from examples.paper_reproduction.repro.core import Action as PaperAction
from examples.paper_reproduction.repro.legacy_runtime import build_runtime

from .run import RANDOM_SETTINGS, hetero
from .tasks import random_case


def paper_actions(case, durations):
    by_robot = {}
    for a in case.actions:
        by_robot.setdefault(a.robot, []).append(
            PaperAction(name=a.name, pre=frozenset(a.pre), add=frozenset(a.add),
                        del_set=frozenset(a.delete), cost=1,
                        duration=durations[a.name], kind="atomic"))
    return [by_robot.get(r, []) for r in range(case.robots)]


def run_case(case, durations, max_steps, max_time):
    runtime = build_runtime(paper_actions(case, durations), frozenset(case.start),
                            frozenset(case.goal), cost_aware=False, atom_is=True,
                            max_time=max_time)
    plan = runtime.plan_result
    if plan is None or not plan.solved:
        return dict(solved=False, timed_out=bool(plan and plan.timed_out))
    out = dict(solved=True)
    for key, share in (("off", False), ("on", True)):
        res = runtime.run(atom_is=share, max_steps=max_steps, seed=0)
        out[key] = dict(success=res.success, ts=res.ts, rs=res.rs, comm=res.comm)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--count", type=int, default=3000)
    ap.add_argument("--max-steps", type=int, default=400)
    ap.add_argument("--max-time", type=float, default=5.0)
    args = ap.parse_args()
    out = Path(args.out)
    if out.exists():
        sys.exit(f"refusing to overwrite {out}")
    began = time.time()
    rows = []
    for setting, kwargs in RANDOM_SETTINGS.items():
        for seed in range(args.count):
            case = random_case(seed, 2 + seed % 3, **kwargs)
            unit = {a.name: 1 for a in case.actions}
            rows.append(dict(setting=setting, name=case.name, seed=seed,
                             unit=run_case(case, unit, args.max_steps, args.max_time),
                             hetero=run_case(case, hetero(case, seed), args.max_steps,
                                             args.max_time)))
        print(f"[{time.time() - began:7.1f}s] {setting} done", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(rows=rows, seconds=time.time() - began)))
    print(f"wrote {out}", flush=True)


if __name__ == "__main__":
    main()
