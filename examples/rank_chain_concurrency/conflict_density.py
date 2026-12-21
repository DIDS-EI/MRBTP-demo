"""RQ4: descriptive mixed-factor density and scale sweep.

Each case is planned once with CrossTree and then dispatched under the serial,
protected, progress-preserving and BT+gate rules. The report records the
measured interference density, completion, makespan, and the number of rule
(iv) rejections caused by the progress test.

    .venv/bin/python -m examples.rank_chain_concurrency.conflict_density \
        --out outputs/rank_chain_concurrency/conflict_density.json --count 80
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

from .executor import EXTRA_RULES, RULES, simulate
from .ranked import PlanningTimeout, RankedPolicy
from .run import hetero, strip
from .tasks import density, random_case

SETTINGS = {
    "sparse": dict(literals=10, witness=4, distractors=3, dup=0.2, delete=0.2),
    "low": dict(literals=9, witness=4, distractors=5, dup=0.4, delete=0.4),
    "medium": dict(literals=8, witness=4, distractors=7, dup=0.6, delete=0.6),
    "high": dict(literals=7, witness=5, distractors=10, dup=0.8, delete=0.8),
    "scale6": dict(literals=12, witness=6, distractors=12, dup=0.7, delete=0.7),
    "scale8": dict(literals=14, witness=7, distractors=14, dup=0.8, delete=0.75),
}
RULES_TO_RUN = ("serial", "rank_chain", "pred_progress", "pred_noprogress",
                "psi_is", "bt_gate_is")


def run_case(policy, durations) -> dict:
    row = dict(name=policy.case.name, robots=policy.case.robots,
               actions=len(policy.case.actions), branches=len(policy.branches),
               density=density(policy.case))
    for rule in RULES_TO_RUN:
        row[rule] = strip(simulate(policy, durations, rule))
    return row


def summarize(rows: list[dict]) -> dict:
    out = {}
    for setting, subset in sorted(defaultdict(list,
            {k: [r for r in rows if r["setting"] == k] for k in SETTINGS}).items()):
        block = dict(n=len(subset),
                     density=round(statistics.mean(r["density"]["pair"] for r in subset), 3)
                     if subset else None,
                     label_density=round(statistics.mean(r["density"]["label"] for r in subset), 3)
                     if subset else None)
        for rule in RULES_TO_RUN:
            ok = [r for r in subset if r[rule]["success"]]
            block[rule] = dict(
                success=len(ok),
                makespan=round(statistics.mean(r[rule]["makespan"] for r in ok), 3)
                if ok else None,
                chain_rejections=sum(r[rule]["chain_rejections"] for r in subset),
                chain_rejection_tasks=sum(r[rule]["chain_rejections"] > 0 for r in subset),
                progress_rejection_tasks=sum(r[rule]["progress_rejections"] > 0 for r in subset),
                progress_rejections=sum(r[rule]["progress_rejections"] for r in subset))
        out[setting] = block
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--count", type=int, default=80)
    ap.add_argument("--limit", type=float, default=6.0)
    args = ap.parse_args(argv)
    out = Path(args.out)
    if out.exists():
        print(f"refusing to overwrite {out}", file=sys.stderr)
        return 2
    started, rows, status = time.time(), [], {}
    for setting, kwargs in SETTINGS.items():
        for seed in range(args.count):
            robots = (6 if setting == "scale6" else 8 if setting == "scale8"
                      else 2 + seed % 3)
            case = random_case(10000 + seed, robots, **kwargs)
            try:
                policy = RankedPolicy(case, time_limit=args.limit)
            except PlanningTimeout:
                status[setting] = status.get(setting, 0) + 1
                continue
            rows.append(dict(setting=setting, **run_case(policy, hetero(case, seed))))
        print(f"[{time.time()-started:6.1f}s] {setting}: {len(rows)} planned", flush=True)
    report = dict(rules=list(RULES_TO_RUN), settings=list(SETTINGS), rows=rows,
                  planning_timeouts=status, summary=summarize(rows),
                  seconds=time.time() - started)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report["summary"], indent=1))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
