"""Parallel batch of closed-loop CrossTree runs (one subprocess per run).

    PYTHONHASHSEED=0 python3 scripts/crosstree_batch.py --seeds 0-9 --level 1.0 --jobs 14

Each run writes ``<outdir>/<task>__<rule>__s<seed>.json`` and ``.log``.
Existing JSON files are skipped, so the batch is resumable.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
for p in (str(PROJECT), str(ROOT)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

def pick_python():
    """Interpreter that can import the simulator stack (mujoco, py_trees)."""
    for c in (os.environ.get("CROSSTREE_PYTHON"), sys.executable,
              str(Path.home() / ".workbuddy/binaries/python/envs/mujoco/bin/python"),
              "/usr/bin/python3", str(PROJECT / ".venv" / "bin" / "python")):
        if c and subprocess.run([c, "-c", "import mujoco, py_trees"],
                                capture_output=True).returncode == 0:
            return c
    return sys.executable


try:
    from crosstree.dispatch import PROGRESS_REFS, RULES, UNLOCKS  # noqa: E402
    from crosstree.runner import TASK_IDS  # noqa: E402
except ImportError:  # wrong interpreter: re-exec with one that has the simulator stack
    _py = pick_python()
    if _py != sys.executable:
        os.execv(_py, [_py, str(Path(__file__).resolve()), *sys.argv[1:]])
    raise


def parse_seeds(spec):
    seeds = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            seeds += list(range(int(a), int(b) + 1))
        else:
            seeds.append(int(part))
    return seeds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=",".join(TASK_IDS))
    ap.add_argument("--rules", default=",".join(RULES))
    ap.add_argument("--seeds", default="0-9")
    ap.add_argument("--level", type=float, default=1.0)
    ap.add_argument("--limit", type=float, default=900.0)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 4))
    ap.add_argument("--outdir", default=str(ROOT / "outputs" / "crosstree" / "batch_l1"))
    ap.add_argument("--progress-ref", choices=PROGRESS_REFS, default=None,
                    help="follower progress-test reference for the predicted rules "
                         "(default: inherit CROSSTREE_PROGRESS_REF, else 'locked')")
    ap.add_argument("--unlock", choices=UNLOCKS, default=None,
                    help="leader-lock invalidation for the predicted rules "
                         "(default: inherit CROSSTREE_UNLOCK, else 'none')")
    a = ap.parse_args()

    tasks = a.tasks.split(",")
    rules = a.rules.split(",")
    seeds = parse_seeds(a.seeds)
    outdir = Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    jobs = []
    for task in tasks:
        for rule in rules:
            for seed in seeds:
                stem = f"{task}__{rule}__s{seed}"
                jobs.append((task, rule, seed, outdir / f"{stem}.json", outdir / f"{stem}.log"))
    todo = [j for j in jobs if not j[3].exists()]
    print(f"{len(jobs)} runs, {len(jobs) - len(todo)} already done, {len(todo)} to run "
          f"on {a.jobs} workers", flush=True)

    env = dict(os.environ, PYTHONHASHSEED="0", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    if a.progress_ref:
        env["CROSSTREE_PROGRESS_REF"] = a.progress_ref
    if a.unlock:
        env["CROSSTREE_UNLOCK"] = a.unlock
    python = pick_python()
    t0 = time.perf_counter()
    done = [0]

    def launch(job):
        task, rule, seed, out, log = job
        cmd = [python, "-m", "crosstree.runner", "--task", task, "--rule", rule,
               "--seed", str(seed), "--level", str(a.level), "--limit", str(a.limit), "--out", str(out)]
        with open(log, "w") as fh:
            rc = subprocess.call(cmd, cwd=str(ROOT), env=env, stdout=fh, stderr=subprocess.STDOUT)
        done[0] += 1
        print(f"[{done[0]}/{len(todo)}] rc={rc} {out.stem} ({time.perf_counter() - t0:.0f}s)", flush=True)
        return rc

    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        rcs = list(pool.map(launch, todo))
    print(f"finished: {sum(rc == 0 for rc in rcs)} ok, {sum(rc != 0 for rc in rcs)} failed, "
          f"{time.perf_counter() - t0:.0f}s wall", flush=True)
    return 1 if any(rcs) else 0


if __name__ == "__main__":
    raise SystemExit(main())
