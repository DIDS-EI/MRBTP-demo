"""Language-model subtrees as certified macro actions on the home-service tasks.

The 75 VirtualHome tasks of the conference study (25 per homogeneity level)
are planned with the CrossTree planner under three action spaces: atomic
actions only, the subtrees proposed by GPT-4o-mini without feedback (NF), and
after at most three feedback rounds (F). Proposals are archived outputs; no
model is queried. Each proposal is grounded for every robot; it is rejected if
a step is not in the robot's action space or if the sequence is incoherent
(strict sequential composition fails), and is otherwise added as a macro
action with its exact model. The plan must pass the rank certificate and is
executed under the serial scheduler and sigma^Psi; interference with a macro
uses the union of the models of its steps.

    PYTHONHASHSEED=0 .venv/bin/python -m examples.rank_chain_concurrency.certified_subtrees \
        --out-dir outputs/certified_subtrees_20261203
"""
from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from core.btp.multi_robot_basic import MABTP
from core.utils.composite_action_tools import strict_sequential_composition
from examples.concurrency_discrimination.model import Action, Case
from examples.paper_reproduction.repro.btp_adapter import _ConflictEnv
from examples.paper_reproduction.repro.domains import (
    build_vh_action_lists, make_conflict_fn, vh_start_state)
from examples.paper_reproduction.repro.vh_common import load_task_bundle
from . import executor, ranked
from .evidence import check_execution, provenance
from .ranked import PlanningTimeout, RankedPolicy

LEVELS = ("homo", "half", "hete")
CONFIGS = ("atomic", "nf", "f")
RULES = ("serial", "psi_action_candidates")
KEEP = ("success", "reason", "makespan", "bound", "invariant_violations",
        "roa_violations", "commit_pre_violations", "goal_lost", "max_parallel",
        "leader_ranks_strictly_decreasing")

_ENV = None
_FOOTPRINT: dict[str, tuple[frozenset, frozenset, frozenset]] = {}


class _ConflictMABTP(MABTP):
    def __init__(self, *args, env=None, **kwargs):
        super().__init__(*args, env=_ENV, **kwargs)


def _footprint(a: Action):
    return _FOOTPRINT.get(a.name, (a.pre, a.add, a.delete))


def _interferes(a: Action, b: Action) -> bool:
    pa, aa, da = _footprint(a)
    pb, ab, db = _footprint(b)
    return bool(a.robot == b.robot or da & (pb | ab) or db & (pa | aa))


class _VHCase(Case):
    def __post_init__(self) -> None:
        for a in self.actions:
            if a.add & a.delete:
                raise ValueError(f"invalid action {a.name}")


def ground(task, proposals):
    """Atomic and macro actions per robot, with the outcome of every proposal."""
    lists = build_vh_action_lists(task["objects"], task["action_space"])
    actions, durations = [], {}
    for r, acts in enumerate(lists):
        for a in acts:
            actions.append(Action(a.name, r, frozenset(a.pre), frozenset(a.add),
                                  frozenset(a.del_set)))
            durations[a.name] = a.duration
    outcome = dict(proposals=0, missing=0, incoherent=0, accepted=0, transient=0)
    for r, acts in enumerate(lists):
        by_name = {a.name: a for a in acts}
        agent = f"agent-{r}"
        for comp, seq in proposals:
            outcome["proposals"] += 1
            steps = [by_name.get(re.sub(r"agent-\d+", agent, s).replace("self", agent))
                     for s in seq]
            if not steps or any(s is None for s in steps):
                outcome["missing"] += 1
                continue
            model = strict_sequential_composition(steps)
            if model is None:
                outcome["incoherent"] += 1
                continue
            outcome["accepted"] += 1
            name = f"{comp}({agent})"
            if any(a.name == name for a in actions):
                continue
            pre, add, delete = (frozenset(model["pre"]), frozenset(model["add"]),
                                frozenset(model["del_set"]))
            fp_pre = frozenset().union(*(s.pre for s in steps))
            fp_add = frozenset().union(*(s.add for s in steps))
            fp_del = frozenset().union(*(s.del_set for s in steps))
            if any(agent not in lit for lit in (fp_add | fp_del) - (add | delete)):
                outcome["transient"] += 1
            actions.append(Action(name, r, pre, add, delete))
            _FOOTPRINT[name] = (fp_pre, fp_add, fp_del)
            durations[name] = sum(s.duration for s in steps)
    case = _VHCase(name=f"vh-{task['id']}", actions=tuple(actions),
                   start=vh_start_state(task), goal=frozenset(task["goal"]),
                   witness=(), focus=frozenset(), source="virtualhome",
                   team_size=len(lists))
    return case, durations, outcome


def job(j):
    global _ENV
    level, index, config, time_limit = j
    task, nf, f = load_task_bundle(level)[index]
    proposals = {"atomic": [], "nf": nf, "f": f}[config]
    _FOOTPRINT.clear()
    case, durations, outcome = ground(task, proposals)
    _ENV = _ConflictEnv(make_conflict_fn(case.robots))
    row = dict(level=level, task=task["id"], config=config, robots=case.robots,
               **outcome, results={})
    try:
        policy = RankedPolicy(case, time_limit=time_limit)
    except PlanningTimeout:
        return dict(row, status="planning_timeout")
    except AssertionError as error:
        return dict(row, status="certificate_failed", detail=str(error))
    macros = sum(b.action.name in _FOOTPRINT for b in policy.branches)
    row.update(status="planned", branches=len(policy.branches), macro_branches=macros,
               expanded=policy.expanded, planning_seconds=policy.planning_seconds,
               verification_seconds=policy.verification_seconds,
               start_in_roa=policy.rank_certificate["start_in_roa"])
    for rule in RULES:
        res = executor.simulate(policy, durations, rule)
        try:
            check_execution(policy, durations, res, guaranteed=True)
            replay = "ok"
        except AssertionError as error:
            replay = str(error)
        row["results"][rule] = {k: res[k] for k in KEEP} | dict(replay=replay)
    return row


def _init():
    ranked.MABTP = _ConflictMABTP
    executor.interferes = _interferes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--time-limit", type=float, default=60.0)
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=False)
    (args.out_dir / "manifest.json").write_text(json.dumps(dict(
        provenance=provenance(), arguments={k: str(v) for k, v in vars(args).items()}),
        indent=2))
    jobs = [(lv, i, c, args.time_limit) for lv in LEVELS for i in range(args.limit)
            for c in CONFIGS]
    with ProcessPoolExecutor(args.workers, initializer=_init) as pool:
        rows = list(pool.map(job, jobs))
    with (args.out_dir / "trials.jsonl").open("x") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    print(json.dumps(dict(attempts=len(rows),
                          planned=sum(r["status"] == "planned" for r in rows))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
