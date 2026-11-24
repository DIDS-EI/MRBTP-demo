"""Paper atomic-intention-sharing execution group (fourth, separately scoped).

This group reuses the current reproduction runtime verbatim
(``examples/paper_reproduction/repro/legacy_runtime``). Its correspondence to
the originally submitted source revision is unverified. It is *not* part of
the three synchronous-batch groups in :mod:`execution`: this runtime uses
ordered per-robot ticks, action-update counters and intention broadcasts.
Its blocking, belief and duration details differ from the paper description.

Scope: mechanism check only --- intention publish, belief success/failure
(``BS``/``BF``), action blocking, redundant-effect skip --- under ``atom_is``
off vs on. No LLM, no macro/subtree intention sharing, no re-implementation of
the runtime. ``bridge`` only converts the pilot's task models into the paper
runtime's ``Action`` model; the planning (paper Alg. 2 semantics) and execution
are the reproduction's own.
"""
from __future__ import annotations

from typing import Any, Sequence

from examples.concurrency_discrimination.model import Case
from examples.paper_reproduction.repro.core import Action as PaperAction
from examples.paper_reproduction.repro.legacy_runtime import build_runtime

from .cases import Episode, episodes

Facts = frozenset[str]


def bridge(case: Case) -> list[list[PaperAction]]:
    """Convert a pilot ``Case`` into per-robot ``PaperAction`` lists.

    The pilot model is unit-duration atomic STRIPS; the paper runtime's action
    model carries ``duration``/``kind``. We map ``pre/add/delete`` verbatim and
    set ``duration=1``, ``kind="atomic"``, ``cost=1``. No effect semantics are
    invented or dropped.
    """
    by_robot: dict[int, list[PaperAction]] = {}
    for action in case.actions:
        by_robot.setdefault(action.robot, []).append(
            PaperAction(name=action.name, pre=frozenset(action.pre),
                        add=frozenset(action.add), del_set=frozenset(action.delete),
                        cost=1, duration=1, kind="atomic"))
    return [by_robot.get(robot, []) for robot in range(case.robots)]


def semantic_cases() -> tuple[tuple[str, list[list[PaperAction]], Facts, Facts, str], ...]:
    """Minimal intention-semantics cases that isolate the paper's mechanisms.

    * ``dedup_homogeneous`` --- two homogeneous robots can both ``Open``
      (duration 2) then ``Get`` (duration 1). Intention sharing lets the
      later-ticking robot skip its own redundant ``Open``: robot steps ``rs``
      drop, team steps ``ts`` are unchanged (no parallelizable downstream work).
    * ``blocking_wait`` --- heterogeneous: r0 ``Produce`` (duration 2), r1
      ``Consume`` (pre ``P(item)``). r1 must block until ``P(item)`` is real.
    * ``parallel_unlock`` --- r0 can only ``Open`` (2); r1 can ``Open`` (2),
      ``Walk`` (2, independent of ``P(open)``) then ``Get`` (1). The observed BT
      starts r1's Walk first. Its intention lets r0 start Open in round 2
      instead of round 3, before Walk's real completion; r1's own Open is
      skipped. Team steps drop 5 -> 4 and robot steps drop 7 -> 6. The numeric
      duration parameters are update thresholds, not physical time.
    """
    def mk(name: str, pre: set[str], add: set[str], dur: int) -> PaperAction:
        return PaperAction(name=name, pre=frozenset(pre), add=frozenset(add),
                           del_set=frozenset(), cost=1, duration=dur, kind="atomic")

    dedup = [
        [mk("Step(r0,Open)", {"P(ready)"}, {"P(open)"}, 2),
         mk("Step(r0,Get)", {"P(open)"}, {"P(got)"}, 1)],
        [mk("Step(r1,Open)", {"P(ready)"}, {"P(open)"}, 2),
         mk("Step(r1,Get)", {"P(open)"}, {"P(got)"}, 1)],
    ]
    blocking = [
        [mk("Step(r0,Produce)", {"P(ready)"}, {"P(item)"}, 2)],
        [mk("Step(r1,Consume)", {"P(item)"}, {"P(got)"}, 1)],
    ]
    parallel = [
        [mk("Step(r0,Open)", {"P(ready)"}, {"P(open)"}, 2)],
        [mk("Step(r1,Open)", {"P(ready)"}, {"P(open)"}, 2),
         mk("Step(r1,Walk)", {"P(ready)"}, {"P(at)"}, 2),
         mk("Step(r1,Get)", {"P(at)", "P(open)"}, {"P(got)"}, 1)],
    ]
    return (
        ("dedup_homogeneous", dedup, frozenset({"P(ready)"}), frozenset({"P(got)"}),
         "homogeneous: redundant Open(2) deduplicated, rs drops, ts unchanged"),
        ("blocking_wait", blocking, frozenset({"P(ready)"}), frozenset({"P(got)"}),
         "heterogeneous: Consume must block-wait for a real P(item)"),
        ("parallel_unlock", parallel, frozenset({"P(ready)"}), frozenset({"P(got)"}),
         "asymmetric: Walk intention lets r0 start Open before Walk completes; ts 5->4, rs 7->6"),
    )


def run_atom_is(action_lists: Sequence[Sequence[PaperAction]], start, goal, *,
                max_steps: int = 100, max_time: float = 60.0, seed: int = 0) -> dict[str, Any]:
    """Plan once (paper Alg. 2), then run the same BT with atom_is off and on.

    The runtime reuses one planned BT and only toggles the intention-sharing
    switch, matching the paper's Table-2 "plan once, re-run per switch" design.
    """
    runtime = build_runtime(list(action_lists), frozenset(start), frozenset(goal),
                            cost_aware=False, atom_is=True, max_time=max_time)
    off = runtime.run(atom_is=False, max_steps=max_steps, seed=seed)
    on = runtime.run(atom_is=True, max_steps=max_steps, seed=seed)
    plan_result = runtime.plan_result
    assert plan_result is not None, "runtime produced no plan result"
    return dict(
        solved=bool(plan_result.solved),
        timed_out=bool(plan_result.timed_out),
        expanded_num=plan_result.expanded_num,
        planning_time=plan_result.planning_time,
        off=dict(success=off.success, ts=off.ts, rs=off.rs, comm=off.comm),
        on=dict(success=on.success, ts=on.ts, rs=on.rs, comm=on.comm),
    )


def run_all(episode_list: Sequence[Episode] | None = None, *, seed: int = 0,
            max_steps: int = 100, max_time: float = 60.0) -> list[dict[str, Any]]:
    """Run the paper atomic-intention-sharing off/on comparison over every case.

    ``pilot_*`` rows are the seven controlled pilot fixtures bridged into the
    paper runtime; ``semantic_*`` rows are the three mechanism-isolation cases.

    No fault disturbance is injected here: the paper runtime has no disturbance
    hook, and the takeover fixture therefore runs unperturbed. This group is a
    mechanism check only; fault recovery combined with intention sharing is
    explicitly out of scope for this stage.
    """
    out: list[dict[str, Any]] = []
    for episode in (episode_list if episode_list is not None else episodes()):
        case = episode.case
        result = run_atom_is(bridge(case), case.start, case.goal,
                             max_steps=max_steps, max_time=max_time, seed=seed)
        out.append(dict(name=f"pilot_{case.name}", family=episode.family,
                        note="no disturbance injected; mechanism check only", **result))
    for name, action_lists, start, goal, note in semantic_cases():
        result = run_atom_is(action_lists, start, goal,
                             max_steps=max_steps, max_time=max_time, seed=seed)
        out.append(dict(name=f"semantic_{name}", note=note, **result))
    return out


def fault_case() -> tuple[list[list[PaperAction]], Facts, Facts, str]:
    """Fault-takeover case: r0 and r2 can both ``Open`` (duration 2); r1 ``Get``.

    r0 opens first and broadcasts ``P(open)``. If r0's action fails, the paper
    runtime must withdraw r0's intention and let r2 take over the ``Open``;
    r1 then completes ``Get`` once ``P(open)`` is real.
    """
    def mk(name: str, pre: set[str], add: set[str], dur: int) -> PaperAction:
        return PaperAction(name=name, pre=frozenset(pre), add=frozenset(add),
                           del_set=frozenset(), cost=1, duration=dur, kind="atomic")
    action_lists = [
        [mk("Step(r0,Open)", {"P(ready)"}, {"P(open)"}, 2)],
        [mk("Step(r1,Get)", {"P(open)"}, {"P(got)"}, 1)],
        [mk("Step(r2,Open)", {"P(ready)"}, {"P(open)"}, 2)],
    ]
    return (action_lists, frozenset({"P(ready)"}), frozenset({"P(got)"}),
            "r0 opens+broadcasts, fails; r2 must take over Open, r1 finishes Get")


def run_fault_takeover(*, fp: float = 0.5, seed: int = 1, max_steps: int = 30,
                       max_time: float = 60.0) -> dict[str, Any]:
    """Run the fault-takeover case with the paper's probabilistic action failure.

    Uses the paper runtime's own ``action_fail_p`` mechanism (``env.action_fail_p``),
    *not* a manual ``is_fail`` flip: a manual flip bypasses the withdraw path and
    leaves a stale intention, which is not the paper's failure semantics.
    """
    from .mechanism_audit import audit

    action_lists, start, goal, _note = fault_case()
    report = audit(action_lists, start, goal, share=True, fp=fp, seed=seed,
                   max_steps=max_steps, max_time=max_time)
    trace = []
    for event in report["events"]:
        if event["kind"] != "round":
            continue
        after = event["after"]
        trace.append(dict(tick=after["tick"] - 1, state=after["state"],
                          done=event["root_done"],
                          failed=[a["failed"] for a in after["agents"]],
                          queue=[q["robot"] for q in after["queue"]],
                          actions=[a["action"] for a in after["agents"]],
                          tasks=[a["task"] for a in after["agents"]],
                          predict_success={a["robot"]: a["success"] for a in after["agents"]}))
    return dict(terminal=report["terminal"], success=report["success"],
                r0_failed=report["final"]["agents"][0]["failed"],
                r2_survived=not report["final"]["agents"][2]["failed"],
                ts=report["metrics"]["ts"], comm=report["metrics"]["comm"],
                trace=trace, audit=report)
