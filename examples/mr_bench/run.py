"""Run the coverage benchmark layers (resumable, one JSONL file per layer).

    PYTHONHASHSEED=0 .venv/bin/python -m examples.mr_bench.run \
        --out outputs/mr_bench/full --layers ofat grid situation global_
"""
from __future__ import annotations

import argparse
import json
import platform
import signal
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import partial
from pathlib import Path

from .evaluate import evaluate
from .space import BASE, LAYERS, VARIABLES


class TaskTimeout(Exception):
    pass


def _alarm(signum, frame):
    raise TaskTimeout()


def guarded(job, *, wall: int, **kw) -> dict:
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(wall)
    try:
        return evaluate(job, **kw)
    except TaskTimeout:
        layer, cell, cfg, seed = job
        return dict(layer=layer, cell=cell, cfg=cfg, seed=seed, status="task_timeout")
    finally:
        signal.alarm(0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--layers", nargs="+", default=list(LAYERS))
    ap.add_argument("--count", type=int, default=100, help="tasks per cell")
    ap.add_argument("--global-count", type=int, default=10000)
    ap.add_argument("--limit", type=float, default=10.0, help="CrossTree time limit (s)")
    ap.add_argument("--bte-limit", type=float, default=1.0, help="per-robot BT-Expansion limit")
    ap.add_argument("--trials", type=int, default=10, help="failure trials per task")
    ap.add_argument("--wall", type=int, default=180, help="hard wall time per task (s)")
    ap.add_argument("--fd-limit", type=float, default=10.0,
                    help="Fast Downward A*(LM-cut) limit for h* when BFS does not finish")
    ap.add_argument("--workers", type=int, default=14)
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "manifest.json"
    if not manifest.exists():
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                                text=True).stdout.strip()
        manifest.write_text(json.dumps(dict(
            args=vars(args), base=BASE, variables={k: v[1] for k, v in VARIABLES.items()},
            python=sys.version, platform=platform.platform(), git_head=commit,
            started=time.strftime("%Y-%m-%d %H:%M:%S")), indent=1))
    work = partial(guarded, wall=args.wall, limit=args.limit, bte_limit=args.bte_limit,
                   trials=args.trials, fd_limit=args.fd_limit)
    started = time.time()
    for layer in args.layers:
        maker = LAYERS[layer]
        jobs = maker(args.global_count) if layer == "global_" else maker(args.count)
        path = out / f"{layer}.jsonl"
        done = set()
        if path.exists():
            for line in path.read_text().splitlines():
                row = json.loads(line)
                done.add((row["cell"], row["seed"]))
        todo = [j for j in jobs if (j[1], j[3]) not in done]
        print(f"[{time.time()-started:7.0f}s] {layer}: {len(jobs)} jobs, {len(todo)} to run",
              flush=True)
        with ProcessPoolExecutor(args.workers) as pool, path.open("a") as fh:
            futures = [pool.submit(work, j) for j in todo]
            for i, fut in enumerate(as_completed(futures), 1):
                fh.write(json.dumps(fut.result()) + "\n")
                fh.flush()
                if i % 200 == 0:
                    print(f"[{time.time()-started:7.0f}s] {layer}: {i}/{len(todo)}", flush=True)
        print(f"[{time.time()-started:7.0f}s] {layer} done", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
