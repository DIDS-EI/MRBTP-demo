"""Units, provenance, paired statistics and fail-closed execution checks."""
from __future__ import annotations

import hashlib
import math
import os
import platform
import random
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _host_hardware() -> dict:
    info = dict(cpu_count=os.cpu_count())
    if sys.platform == "darwin":
        for key, field in (("cpu_brand", "machdep.cpu.brand_string"),
                           ("memory_bytes", "hw.memsize")):
            try:
                val = subprocess.check_output(["sysctl", "-n", field], text=True).strip()
                info[key] = int(val) if key == "memory_bytes" else val
            except Exception:
                pass
    return info


def provenance() -> dict:
    sources = {}
    for directory in ("core/btp", "core/behavior_tree", "examples/rank_chain_concurrency",
                      "examples/concurrency_discrimination", "examples/mr_bench",
                      "examples/paper_reproduction/repro", "examples/tro_unified_benchmark"):
        for path in sorted((ROOT / directory).rglob("*.py")):
            sources[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return dict(python=sys.version, platform=platform.platform(), machine=platform.machine(),
                hardware=_host_hardware(),
                git_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                                   text=True).strip(),
                hash_seed=os.environ.get("PYTHONHASHSEED", "not fixed"), sources=sources,
                units=dict(planning="wall-clock seconds", execution="logical ticks"),
                rank_check="explicit verify_rank_chain, independent of environment hook")


def wilson(successes: int, attempts: int) -> list[float] | None:
    if not attempts:
        return None
    z = 1.959963984540054
    p = successes / attempts
    denom = 1 + z * z / attempts
    centre = (p + z * z / (2 * attempts)) / denom
    half = z * math.sqrt(p * (1 - p) / attempts + z * z / (4 * attempts**2)) / denom
    return [max(0.0, centre - half), min(1.0, centre + half)]


def bootstrap_mean(values, *, seed=17, draws=2000):
    values = list(values)
    if not values:
        return None
    rng = random.Random(seed)
    boot = sorted(statistics.mean(rng.choices(values, k=len(values))) for _ in range(draws))
    return [boot[int(.025 * draws)], boot[min(draws - 1, int(.975 * draws))]]


def paired(left, right) -> dict:
    pairs = [(a, b) for a, b in zip(left, right) if a is not None and b is not None
             and a > 0 and b > 0]
    logs = [math.log(a / b) for a, b in pairs]
    interval = bootstrap_mean(logs)
    return dict(n_common=len(pairs), geometric_ratio=math.exp(statistics.mean(logs)) if logs else None,
                ratio_ci95=[math.exp(x) for x in interval] if interval else None,
                faster=sum(a < b for a, b in pairs), equal=sum(a == b for a, b in pairs),
                slower=sum(a > b for a, b in pairs))


def check_execution(policy, durations: dict, result: dict, *, initial_state=None,
                    guaranteed=False) -> dict:
    from .executor import apply_effects, interferes

    state = policy.case.start if initial_state is None else frozenset(initial_state)
    models = {a.name: a for a in policy.case.actions}
    active = {}
    for event in result["events"]:
        kind, tick, name = event[:3]
        if kind not in ("start", "commit"):
            raise AssertionError(f"unexpected replay event: {kind}")
        action = models[name]
        if not action.pre <= state:
            raise AssertionError(f"{kind}: false precondition for {name}")
        if kind == "start":
            if name in active or any(interferes(action, models[x]) for x in active):
                raise AssertionError(f"conflicting admission: {name}")
            active[name] = tick
        else:
            if name not in active or tick - active.pop(name) != durations[name]:
                raise AssertionError(f"invalid commit time: {name}")
            state = apply_effects(state, action)
    if result["success"] and (active or not policy.goal <= state):
        raise AssertionError("reported success is not a quiescent real goal")
    if guaranteed:
        mu = min((b.rank for b in policy.valid(policy.case.start if initial_state is None
                                               else frozenset(initial_state))), default=-1)
        bound = (mu + 1) * max(durations.values())
        violations = ("commit_pre_violations", "invariant_violations", "goal_lost",
                      "pred_roa_violations")
        if result["rule"] == "serial":
            violations += ("leader_target_missed",)
        if (not result["success"] or any(result.get(k, 0) for k in violations)
                or not result["leader_ranks_strictly_decreasing"]
                or not result["phase_ranks_strictly_decreasing"]
                or result["makespan"] > bound):
            raise AssertionError(f"guaranteed execution failed: {result['rule']}")
    return dict(events=len(result["events"]), final_state=sorted(state),
                quiescent=not active, guarantee_checked=guaranteed)
