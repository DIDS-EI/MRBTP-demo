"""CrossTree versus a temporal planner, and FIFO versus h_add regression.

For every task of the matrix (48 fault-free cells), structured (3 structures x
{4, 8, 12} robots x alpha in {0.5, 1} x 20 assignments), deep-stage
(controlled_stress: 5 team sizes x depths 4/8/12 x conflict fractions x 20
seeds) and, optionally, random families, with the durations used in the paper:

  * Algorithm 2 with the FIFO worklist and with the h_add worklist, each under
    the same wall-clock budget B; every returned policy is executed under
    sigma_rho, sigma^Psi_rho with the default selector and with the
    action-candidate selector (all checked by the independent replay and the
    bound of Theorem 1);
  * OPTIC (anytime, same budget B) on the same grounded actions and durations,
    the best plan VAL-validated (temporal_baseline.py);
  * OPTIC without duration information (unit durations), its plan dispatched
    order-preservingly under the actual durations (dispatch_plan), i.e. with
    the same information as CrossTree;
  * on deep-stage tasks also Fast Downward (A*, LM-cut) under budget B.

Planning times are recorded so that coverage at any smaller budget b <= B can
be read off as #(time <= b); this is exact for the deterministic regression
search, whose time check only stops it.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.temporal_comparison \
        --out-dir outputs/temporal_comparison_20261203 --budget 5 --workers 12
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from examples.mr_bench.search import Space, fd_optimal
from .evidence import check_execution, paired, provenance, wilson
from .executor import simulate
from .ranked import PlanningTimeout, RankedPolicy
from .temporal_baseline import run_optic, run_optic_blind

GUARANTEED = ("serial", "pred_progress", "psi_action_candidates")
REFERENCE = ("bt_gate", "bt_gate_is")
KEEP = ("success", "reason", "makespan", "bound", "progress_rejections", "admitted",
        "max_parallel")
RANDOM_SETTINGS = {
    "mild": dict(),
    "interfering": dict(literals=6, distractors=10, delete=0.7, dup=0.8),
    "dense": dict(literals=6, distractors=14, delete=0.8, dup=1.0, witness=5),
}


def hetero(case, seed: int) -> dict[str, int]:
    rng = random.Random(seed)
    return {a.name: rng.randint(1, 3) for a in case.actions}


def build(job):
    family = job[0]
    if family == "matrix":
        from examples.tro_unified_benchmark.cases import matrix
        trial = next(t for t in matrix() if t.case.name == job[1])
        return trial.case, hetero(trial.case, 0), dict(name=job[1], **trial.factors)
    if family == "structured":
        from examples.paper_reproduction.repro.exp_psi_is_efficiency import make_case
        _, domain, n, p, seed = job
        case, durations = make_case(domain, n, p, seed)
        return case, durations, dict(domain=domain, robots=n, p=p, seed=seed)
    if family == "deep":
        from .controlled_stress import fixture
        _, n, depth, k, seed = job
        case, durations = fixture(n, depth, k, seed)
        return case, durations, dict(robots=n, depth=depth, conflicts=k, seed=seed)
    if family == "random":
        from .tasks import random_case
        _, setting, seed = job
        robots = 2 + seed % 3
        case = random_case(seed, robots, **RANDOM_SETTINGS[setting])
        return case, hetero(case, seed), dict(setting=setting, robots=robots, seed=seed)
    raise ValueError(family)


def execute(policy, durations, rules) -> dict:
    out = {}
    for rule in rules:
        res = simulate(policy, durations, rule)
        try:
            check_execution(policy, durations, res, guaranteed=rule in GUARANTEED)
            replay = "ok"
        except AssertionError as error:
            replay = str(error)
        out[rule] = {k: res[k] for k in KEEP} | dict(replay=replay)
    return out


def run_job(args):
    job, budget = args
    case, durations, meta = build(job)
    row = dict(family=job[0], **meta, case=case.name, actions=len(case.actions), planners={})
    for worklist in ("fifo", "hadd"):
        entry = {}
        try:
            policy = RankedPolicy(case, time_limit=budget, worklist=worklist)
        except PlanningTimeout:
            entry["status"] = "timeout"
        else:
            entry.update(status="planned", seconds=policy.planning_seconds,
                         expanded=policy.expanded, branches=len(policy.branches),
                         in_roa=policy.in_roa(case.start))
            if entry["in_roa"]:
                rules = GUARANTEED + (REFERENCE if worklist == "fifo" else ())
                entry["results"] = execute(policy, durations, rules)
        row["planners"][worklist] = entry
    row["optic"] = {k: v for k, v in run_optic(case, durations, budget).items() if k != "plan"}
    row["optic_blind"] = run_optic_blind(case, durations, budget)
    if job[0] == "deep":
        fd = fd_optimal(Space(case.actions, case.start, case.goal), case.start, case.goal,
                        timeout=budget)
        row["fd"] = {k: v for k, v in fd.items() if k != "plan"}
    return row


def jobs_for(families, count, random_count):
    jobs = []
    if "matrix" in families:
        from examples.tro_unified_benchmark.cases import matrix
        jobs += [("matrix", t.case.name) for t in matrix() if t.factors["fault"] == "none"]
    if "structured" in families:
        jobs += [("structured", d, n, p, s) for d in ("flat", "room_package", "pipeline")
                 for n in (4, 8, 12) for p in (.5, 1.0) for s in range(count)]
    if "deep" in families:
        jobs += [("deep", n, depth, k, s) for n in (2, 4, 8, 16, 32) for depth in (4, 8, 12)
                 for k in sorted({0, depth // 2, depth}) for s in range(count)]
    if "random" in families:
        jobs += [("random", setting, s) for setting in RANDOM_SETTINGS for s in range(random_count)]
    return jobs


def makespan(row, who):
    if who == "optic":
        o = row["optic"]
        return o["makespan"] if o.get("status") == "solved" and o.get("validated") else None
    if who == "optic_blind":
        o = row["optic_blind"]
        return o.get("makespan") if o.get("executed_success") else None
    worklist, rule = who
    entry = row["planners"][worklist]
    res = entry.get("results", {}).get(rule)
    return res["makespan"] if res and res["success"] else None


def summarize(rows, budget):
    out = {}
    groups = {}
    for r in rows:
        key = r["family"] if r["family"] != "deep" else f"deep_d{r['depth']}"
        groups.setdefault(key, []).append(r)
        if r["family"] == "deep":
            groups.setdefault("deep", []).append(r)
    marks = [b for b in (0.1, 0.3, 1.0, 3.0, 5.0, 10.0) if b <= budget]
    for key, cells in sorted(groups.items()):
        block = dict(attempts=len(cells))
        cov = {}
        for worklist in ("fifo", "hadd"):
            times = [c["planners"][worklist].get("seconds") for c in cells
                     if c["planners"][worklist]["status"] == "planned"]
            cov[f"ct_{worklist}"] = {str(b): sum(t <= b for t in times) for b in marks}
            block[f"ct_{worklist}_branches_mean"] = (statistics.mean(
                c["planners"][worklist]["branches"] for c in cells
                if c["planners"][worklist]["status"] == "planned")
                if times else None)
        optic_first = [c["optic"].get("first_seconds") for c in cells
                       if c["optic"].get("status") == "solved" and c["optic"].get("validated")]
        cov["optic_first_plan"] = {str(b): sum(t <= b for t in optic_first) for b in marks}
        block["optic_invalid"] = sum(c["optic"].get("status") == "solved"
                                     and not c["optic"].get("validated") for c in cells)
        block["optic_blind_executed"] = sum(bool(c["optic_blind"].get("executed_success"))
                                            for c in cells)
        block["optic_blind_failed"] = sum(c["optic_blind"].get("executed_success") is False
                                          for c in cells)
        if key.startswith("deep"):
            fd = [c["fd"]["seconds"] for c in cells if c["fd"]["status"] == "solved"]
            cov["fd"] = {str(b): sum(t <= b for t in fd) for b in marks}
        block["coverage"] = cov
        execution = {}
        for worklist in ("fifo", "hadd"):
            for rule in GUARANTEED + REFERENCE:
                vals = [c["planners"][worklist].get("results", {}).get(rule) for c in cells]
                vals = [v for v in vals if v is not None]
                if not vals:
                    continue
                ok = [v for v in vals if v["success"]]
                execution[f"{worklist}:{rule}"] = dict(
                    success=len(ok), trials=len(vals), ci95=wilson(len(ok), len(vals)),
                    replay_failures=sum(v["replay"] != "ok" for v in vals),
                    mean_ticks=statistics.mean(v["makespan"] for v in ok) if ok else None)
        block["execution"] = execution
        comparisons = {}
        for left, right in ((("fifo", "pred_progress"), "optic"),
                            (("fifo", "psi_action_candidates"), "optic"),
                            (("hadd", "pred_progress"), "optic"),
                            (("hadd", "psi_action_candidates"), "optic"),
                            (("fifo", "bt_gate_is"), "optic"),
                            (("fifo", "pred_progress"), "optic_blind"),
                            (("fifo", "psi_action_candidates"), "optic_blind"),
                            (("hadd", "psi_action_candidates"), "optic_blind"),
                            (("fifo", "bt_gate_is"), "optic_blind"),
                            ("optic_blind", "optic"),
                            (("fifo", "serial"), "optic"),
                            (("fifo", "psi_action_candidates"), ("fifo", "pred_progress")),
                            (("hadd", "psi_action_candidates"), ("hadd", "pred_progress")),
                            (("hadd", "pred_progress"), ("fifo", "pred_progress")),
                            (("fifo", "psi_action_candidates"), ("fifo", "serial")),
                            (("hadd", "psi_action_candidates"), ("hadd", "serial"))):
            name = f"{':'.join(left) if isinstance(left, tuple) else left} / " \
                   f"{':'.join(right) if isinstance(right, tuple) else right}"
            comparisons[name] = paired([makespan(c, left) for c in cells],
                                       [makespan(c, right) for c in cells])
        block["paired"] = comparisons
        out[key] = block
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--budget", type=float, default=5.0)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--random-count", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--families", nargs="+", default=["matrix", "structured", "deep"])
    ap.add_argument("--resume", action="store_true",
                    help="continue an interrupted run; rows are written in job order")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=args.resume)
    meta = provenance()
    jobs = jobs_for(args.families, args.count, args.random_count)
    rows = []
    trials = args.out_dir / "trials.jsonl"
    if args.resume and trials.exists():
        rows = [json.loads(line) for line in trials.read_text().splitlines() if line.strip()]
        trials.write_text("".join(json.dumps(r) + "\n" for r in rows))
    else:
        (args.out_dir / "manifest.json").write_text(json.dumps(dict(
            provenance=meta, arguments=vars(args) | {"out_dir": str(args.out_dir)}), indent=2))
    workers = min(args.workers, len(jobs), os.cpu_count() or 1)
    print(f"{len(jobs)} tasks ({len(rows)} done), {workers} workers, budget {args.budget}s",
          flush=True)
    with trials.open("a" if rows else "x") as handle:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for row in ex.map(run_job, [(j, args.budget) for j in jobs[len(rows):]], chunksize=1):
                rows.append(row)
                handle.write(json.dumps(row) + "\n")
                handle.flush()
                if len(rows) % 50 == 0:
                    print(f"{len(rows)}/{len(jobs)}", flush=True)
    (args.out_dir / "summary.json").write_text(json.dumps(dict(
        attempts=len(rows), budget=args.budget, families=summarize(rows, args.budget),
        provenance=meta,
        note=("OPTIC plans are open-loop schedules validated by VAL; CrossTree makespans "
              "are closed-loop executions of reactive policies with a completion guarantee. "
              "Structured alpha=1 assignments coincide and are not independent samples.")),
        indent=2))


if __name__ == "__main__":
    main()
