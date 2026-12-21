"""compare_pred with the action-candidate selector as the default of sigma^Psi.

Same tasks, durations and planner as compare_pred.py (48 matrix cells, 3 x 3000
random tasks). Besides the rules of compare_pred, every task is executed with
psi_action_candidates and its no-progress ablation, and ``--random-choices``
extra runs of psi_action_candidates pick a random admissible non-leader action
(or none) to exercise arbitrary selections.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.compare_pred_ac \
        --out outputs/rank_chain_concurrency/pred_compare_ac_20261203.json --workers 15
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from examples.tro_unified_benchmark.cases import matrix
from .compare_pred import compact
from .executor import simulate
from .run import RANDOM_SETTINGS, hetero, plan
from .tasks import random_case

RULES = ("serial", "rank_chain", "pred_progress", "pred_noprogress", "psi_action_candidates",
         "noprogress_action_candidates", "leader_gate", "gate_rank", "bt_gate", "bt_gate_is")
RANDOMIZED = ("pred_progress", "psi_action_candidates")


def evaluate(policy, durations, choices: int) -> dict:
    out = {r: compact(simulate(policy, durations, r)) for r in RULES}
    for rule in RANDOMIZED:
        out[rule + "_random"] = [compact(simulate(policy, durations, rule, seed=s, randomize=True))
                                 for s in range(choices)]
    return out


def matrix_job(args):
    name, limit, choices = args
    trial = next(t for t in matrix() if t.case.name == name)
    policy, status = plan(trial.case, limit)
    row = dict(suite="matrix", name=name, factors=trial.factors, status=status)
    if policy is not None:
        row["uniform"] = evaluate(policy, trial.durations, choices)
        row["hetero"] = evaluate(policy, hetero(trial.case, 0), choices)
    return row


def random_job(args):
    setting, seed, limit, choices = args
    robots = 2 + seed % 3
    case = random_case(seed, robots, **RANDOM_SETTINGS[setting])
    policy, status = plan(case, limit)
    row = dict(suite="random", setting=setting, name=case.name, robots=robots, status=status)
    if policy is not None:
        row["hetero"] = evaluate(policy, hetero(case, seed), choices)
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--random", type=int, default=3000)
    ap.add_argument("--limit", type=float, default=30.0)
    ap.add_argument("--random-limit", type=float, default=5.0)
    ap.add_argument("--random-choices", type=int, default=3)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--matrix-workers", type=int, default=None,
                    help="fewer workers keep the 30-s planning budget free of CPU contention")
    args = ap.parse_args(argv)
    out = Path(args.out)
    if out.exists():
        print(f"refusing to overwrite {out}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    names = [t.case.name for t in matrix() if t.factors["fault"] == "none"]
    jobs_m = [(n, args.limit, args.random_choices) for n in names]
    jobs_r = [(s, seed, args.random_limit, args.random_choices)
              for s in RANDOM_SETTINGS for seed in range(args.random)]
    with ProcessPoolExecutor(args.matrix_workers or args.workers) as pool:
        rows = list(pool.map(matrix_job, jobs_m))
    print(f"[{time.time()-started:7.1f}s] matrix done", flush=True)
    with ProcessPoolExecutor(args.workers) as pool:
        rows += list(pool.map(random_job, jobs_r, chunksize=20))
        print(f"[{time.time()-started:7.1f}s] random done", flush=True)
    out.write_text(json.dumps(dict(rules=RULES, randomized=RANDOMIZED, rows=rows,
                                   seconds=time.time() - started)))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
