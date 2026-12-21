"""Distributed admission under bounded message delay.

This module extends the concurrent finite-time-success guarantee from the
centralised scheduler ``sigma^Psi_rho`` of ``executor.py`` to a setting in
which every robot decides from its own view.  The design, the lemmas and the
bound are in ``research-reports/distributed-admission-protocol-design.md``.

What each robot knows
---------------------
A robot holds a view of the real state, of its own running action, of the
leases it holds, and of the leader *ceiling* and *pending leader*.  Everything
it learns about other robots arrives through ``channel.Channel``.

Three mechanisms carry the guarantee
------------------------------------
1. *Leases* on contended footprints (Lemmas L1/L2/L3).  They make the literals
   a robot depends on immune to other robots, so a stale view is still exact
   on those literals.
2. A *sound under-approximation* ``shat_minus_i`` of the predicted state.
   Because ``Psi`` is antitone, testing progress on a subset is conservative:
   ``Psi(a_L(a(shat_minus))) >= Psi(a_L(a(shat)))``.
3. A *witness* with a rank strictly below the pending leader's rank, whose
   guard is protected by the admitting robot's leases.

Slot discipline (why a ceiling change is safe)
----------------------------------------------
With delay ``delta > 0`` there is always a window in which the ceiling has
changed but some robot has not heard.  A freshness test cannot close it,
because a retransmitted announcement keeps the *old* ceiling looking current.
The protocol therefore makes time slotted, with ``slot = max(1, delta)``:

* an announcement sent at boundary ``t`` carries ``effective_at = t + slot``
  and is retransmitted during the whole slot;
* it is delivered by the end of the slot, so at ``t + slot`` every robot that
  suffered no loss holds it;
* admissions and claims happen only at boundaries, and a robot may act only if
  it holds an announcement with ``effective_at >= t`` (rule D0).

A ceiling can therefore never be lowered without every robot seeing it before
the next decision point.  The cost is one slot of lost concurrency per phase,
which is exactly the ``+delta`` in the bound.

Main bound
----------
``tau <= q * (2 * d_max + delta)`` with ``q <= mu(s0) + 1``, against the
centralised ``tau <= (mu(s0) + 1) * d_max``.

Ablations
---------
``naive_view``, ``no_witness_lease`` and ``no_freshness`` each remove one of
the three mechanisms, so experiments can show each is necessary by counting the
guarantee violations it produces.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Optional

from examples.concurrency_discrimination.model import Action, State

from .channel import Channel, Message
from .executor import Flight, apply_effects
from .leases import Contention, LeaseTable, LeaseViolation, footprint
from .ranked import Branch, RankedPolicy

__all__ = ["RobotView", "simulate_distributed", "DISTRIBUTED_RULES"]

DISTRIBUTED_RULES = ("distributed", "distributed_naive_view",
                     "distributed_no_witness_lease", "distributed_no_freshness")

PSI_INF = 1 << 30


@dataclass
class RobotView:
    """What one robot believes.  It never reads ground truth."""

    robot: int
    s: State
    run: Optional[tuple[Action, int]] = None
    # every action this robot believes to be running, its own included
    known_run: dict[str, tuple[Action, int]] = field(default_factory=dict)
    leased: State = frozenset()
    # (effective_at, ceiling rank, pending leader index or -1)
    ceilings: list[tuple[int, int, int]] = field(default_factory=list)
    announced: set[int] = field(default_factory=set)
    fresh_stalls: int = 0
    lease_waits: int = 0
    no_witness: int = 0

    def _effective(self, t: int) -> Optional[tuple[int, int, int]]:
        """The announcement in force at ``t``.

        The ceiling only ever decreases, so a stale retransmission must not be
        able to raise it again.  We therefore take the minimum ceiling among
        the entries already effective, and among those the newest one, which
        carries the current pending leader.
        """
        effs = [e for e in self.ceilings if e[0] <= t]
        if not effs:
            return None
        cmin = min(e[1] for e in effs)
        return max((e for e in effs if e[1] == cmin), key=lambda e: e[0])

    def ceiling_at(self, t: int) -> int:
        entry = self._effective(t)
        return PSI_INF if entry is None else entry[1]

    def pending_at(self, t: int, policy: RankedPolicy) -> Optional[Branch]:
        entry = self._effective(t)
        if entry is None or entry[2] < 0:
            return None
        return policy.branches[entry[2]]

    def fresh(self, t: int, slot: int) -> bool:
        """Rule D0: this robot holds an announcement from the current slot.

        Announcements are generated at every slot boundary with
        ``effective_at = t_b + slot`` and retransmitted during the slot, so the
        entry that is effective at ``t`` has ``eff`` in ``(t - slot, t]``.
        Holding it means the robot knows the ceiling currently in force.
        """
        effs = [e for e, _c, _p in self.ceilings if e <= t]
        return bool(effs) and max(effs) > t - slot


def under_approx(view: RobotView, known: State, naive: bool) -> State:
    """``shat_minus_i``: a subset of the true predicted state.

    Sound version (``naive=False``).  On ``known`` literals the robot's view is
    exact: no other robot may delete a ``Stable`` literal, and a leased literal
    is exclusively held.  So the only action that can change such a literal is
    the robot's own running action, and adds from other robots are deliberately
    omitted, which keeps the result a subset and therefore conservative.

    Naive version (``naive=True``).  The robot does what the centralised
    scheduler does, but on its own view: it folds *every* action it believes to
    be running over its own state.  This is not sound, because the view is
    stale and the robot may not know every running action, so the result can
    contain literals that a concurrent action has already deleted.
    """
    if naive:
        out = view.s
        for action, _finish in view.known_run.values():
            out = (out - action.delete) | action.add
        return out
    base = view.s & known
    if view.run is None:
        return base
    action, _ = view.run
    return (base - action.delete) | (action.add & known)


def required_lease(contention: Contention, robot: int, action: Action,
                   guard: State) -> State:
    """Leases needed to run ``action`` while relying on ``guard``.

    ``F(a) & Cont_i`` keeps the action interference-free (Lemmas L1/L2).
    ``guard & Rel_i`` protects every guard literal that some other robot could
    delete, including literals outside robot ``i``'s own footprint; without it
    such a literal would be in neither ``Stable_i`` nor any leasable set, so
    the robot could never verify the guard.
    """
    return ((footprint(action) & contention.Cont[robot])
            | (guard & contention.Rel[robot]))


def simulate_distributed(policy: RankedPolicy, durations: dict[str, int], *,
                         delta: int = 0, loss: float = 0.0, seed: int = 0,
                         horizon: Optional[int] = None,
                         rule: str = "distributed",
                         detect_cycles: bool = False) -> dict[str, Any]:
    """Run the distributed admission protocol and audit its guarantees."""
    if rule not in DISTRIBUTED_RULES:
        raise ValueError(rule)
    # ``naive`` drops the sound under-approximation: the robot trusts literals
    # whose value it does not control.  ``no_witness_lease`` additionally drops
    # the lease that protects the witness guard from being deleted by others.
    naive = rule in ("distributed_naive_view", "distributed_no_witness_lease")
    no_witness_lease = rule == "distributed_no_witness_lease"
    no_freshness = rule == "distributed_no_freshness"

    case, goal = policy.case, policy.goal
    n = case.robots
    dmax = max(durations.values())
    slot = max(1, delta)
    contention = Contention.of(case)
    leases = LeaseTable(contention)
    rng = random.Random(seed)
    channel = Channel(n, delay=delta, loss=loss, rng=rng)

    if horizon is None:
        horizon = min(8000, 12 * (len(policy.branches) + 2) * (2 * dmax + slot) + 50)

    state: State = case.start                       # ground truth
    flights: list[Flight] = []
    next_id = 0
    events: list[tuple] = []
    views = [RobotView(i, case.start) for i in range(n)]

    ceiling = PSI_INF                    # rank of the last started leader
    phase = 0
    claim: Optional[tuple[int, Branch, int, int]] = None  # robot, branch, ready, ceil
    announcer = 0                        # robot that re-broadcasts the ceiling
    leader_ranks: list[int] = []
    audit: list[tuple[int, int]] = []
    log = dict(admitted=0, leaders_started=0, commit_pre_violations=0,
               start_pre_violations=0, roa_violations=0, goal_lost=0,
               lease_exclusivity_violations=0, witness_violations=0,
               ceiling_violations=0, progress_rejections=0, fresh_stalls=0,
               lease_waits=0, no_witness=0, leader_target_missed=0,
               stalled_ticks=0, max_parallel=0, busy_ticks=0,
               claims=0, claim_no_branch=0, claim_lease=0,
               claim_guard_unknown=0, claim_guard_false=0, claim_stale=0)
    goal_time: Optional[int] = None
    reason = "horizon"
    seen: dict[tuple, int] = {}
    repeated = None
    t = 0

    # -- bootstrap: every robot shares s0, so the first pending leader and the
    #    initial infinite ceiling are common knowledge.
    first = next(iter(policy.valid(state)), None)
    if first is not None and not goal <= state:
        for v in views:
            v.ceilings.append((0, PSI_INF, first.index))
        claim = (first.robot, first, 0, PSI_INF)
        announcer = first.robot

    def start(action: Action, branch: Optional[Branch], is_leader: bool) -> None:
        nonlocal next_id
        if not action.pre <= state:
            log["start_pre_violations"] += 1
            raise AssertionError(f"distributed: admitted inapplicable {action.name}")
        flights.append(Flight(next_id, action, branch, t,
                              t + durations[action.name], is_leader))
        events.append(("start", t, action.name, is_leader))
        views[action.robot].run = (action, t + durations[action.name])
        views[action.robot].known_run[action.name] = (
            action, t + durations[action.name])
        channel.broadcast(t, action.robot, "START",
                          (action.name, action, t + durations[action.name]))
        next_id += 1
        log["admitted"] += 1
        if is_leader:
            log["leaders_started"] += 1

    def announce(robot: int, ceil_rank: int, pending: Optional[Branch],
                 eff: int) -> None:
        payload = (eff, ceil_rank, -1 if pending is None else pending.index)
        # the announcer knows what it announced, so record it locally too
        views[robot].ceilings.append(payload)
        channel.broadcast(t, robot, "CEILING", payload)

    def deliver(boxes: dict[int, list[Message]]) -> None:
        for robot, msgs in boxes.items():
            v = views[robot]
            for m in msgs:
                if m.kind == "COMMIT":
                    name, add, dele = m.payload
                    v.s = (v.s - dele) | add
                    v.known_run.pop(name, None)
                elif m.kind == "START":
                    name, act, finish = m.payload
                    v.known_run[name] = (act, finish)
                elif m.kind == "CEILING":
                    v.ceilings.append(m.payload)
                elif m.kind == "WITNESS":
                    v.announced.add(m.payload[0])
                elif m.kind == "LEASE":
                    holder, literals, acquired = m.payload
                    if holder == robot:
                        v.leased = ((v.leased | literals) if acquired
                                    else (v.leased - literals))

    def try_lease(robot: int, need: State) -> bool:
        if not need:
            return True
        if not leases.available(robot, need):
            views[robot].lease_waits += 1
            log["lease_waits"] += 1
            return False
        try:
            leases.acquire(robot, need)
        except LeaseViolation:
            log["lease_exclusivity_violations"] += 1
            return False
        views[robot].leased |= need
        channel.broadcast(t, robot, "LEASE", (robot, need, True))
        return True

    while t <= horizon:
        # 1. due commits on ground truth
        for f in sorted([f for f in flights if f.finish == t], key=lambda f: f.id):
            if not f.action.pre <= state:
                log["commit_pre_violations"] += 1
            state = (state - f.action.delete) | f.action.add
            flights.remove(f)
            events.append(("commit", t, f.action.name, f.leader))
            owner = views[f.action.robot]
            if owner.run is not None and owner.run[0].name == f.action.name:
                owner.run = None
            owner.known_run.pop(f.action.name, None)
            owner.s = (owner.s - f.action.delete) | f.action.add
            channel.broadcast(t, f.action.robot, "COMMIT",
                              (f.action.name, f.action.add, f.action.delete))
            # The action's own contended footprint is free as soon as it
            # commits, whether or not it was the leader.
            own_fp = contention.fstar[f.action.name]
            if own_fp:
                leases.release(f.action.robot, own_fp)
                views[f.action.robot].leased = views[f.action.robot].leased - own_fp
                channel.broadcast(t, f.action.robot, "LEASE",
                                  (f.action.robot, own_fp, False))
            if f.leader:
                for ph, idx in audit:
                    if ph == phase and not policy.branches[idx].guard <= state:
                        log["witness_violations"] += 1
                for robot in range(n):
                    keep = frozenset().union(*(
                        contention.fstar[fl.action.name]
                        for fl in flights if fl.action.robot == robot
                    )) if any(fl.action.robot == robot for fl in flights) else frozenset()
                    drop = leases.held(robot) - keep
                    if drop:
                        leases.release(robot, drop)
                        views[robot].leased = views[robot].leased - drop
                        channel.broadcast(t, robot, "LEASE", (robot, drop, False))
                phase += 1
        # 2. messages
        deliver(channel.poll(t))
        # 3. monitors
        if goal_time is not None and not goal <= state:
            log["goal_lost"] += 1
            goal_time = None
        if not policy.in_roa(state):
            log["roa_violations"] += 1
        if goal <= state:
            if goal_time is None:
                goal_time = t
            if not flights:
                reason = "goal"
                break
            t += 1
            continue
        if detect_cycles and repeated is None:
            key = (state, tuple(sorted(f.action.name for f in flights)), phase)
            if key in seen:
                repeated = dict(first_tick=seen[key], repeat_tick=t,
                                period_ticks=t - seen[key])
            else:
                seen[key] = t

        busy = {f.action.robot for f in flights}
        boundary = t % slot == 0

        # 4. leader start at a boundary, once the claim has propagated
        if claim is not None and boundary and t >= claim[2]:
            robot, b, _ready, _ceil = claim
            v = views[robot]
            if robot not in busy and b.action.pre <= v.s:
                if b.rank >= ceiling:
                    log["ceiling_violations"] += 1
                    claim = None
                elif try_lease(robot, required_lease(contention, robot, b.action,
                                                     b.guard)):
                    start(b.action, b, True)
                    leader_ranks.append(b.rank)
                    busy.add(robot)
                    ceiling = b.rank
                    claim = None
                    announcer = robot
                    announce(robot, ceiling, None, t + slot)
            elif t > claim[2] + 4 * slot:
                claim = None

        # 5. non-leader admissions, only at boundaries and only with a pending
        #    leader (the centralised rule admits no non-leader without one)
        if boundary and claim is None:
            for i in range(n):
                if i in busy:
                    continue
                v = views[i]
                if not (v.fresh(t, slot) or no_freshness):
                    v.fresh_stalls += 1
                    log["fresh_stalls"] += 1
                    continue
                L = v.pending_at(t, policy)
                if L is None:
                    continue
                bound_rank = L.rank
                chosen = chosen_w = chosen_need = None
                for b in policy.branches:
                    if b.robot != i or not b.action.pre <= v.s:
                        continue
                    base = under_approx(v, contention.known(i, v.leased), naive)
                    if b.target <= base:
                        continue
                    if any((b.action.delete & (f.action.pre | f.action.add)) or
                           (f.action.delete & (b.action.pre | b.action.add))
                           for f in flights):
                        continue
                    fstar = contention.fstar[b.action.name]
                    for w in policy.branches:
                        if w.rank >= bound_rank:
                            break
                        need = (fstar if no_witness_lease
                                else required_lease(contention, i, b.action,
                                                    w.guard))
                        if not leases.available(i, need):
                            v.lease_waits += 1
                            log["lease_waits"] += 1
                            continue
                        known_w = contention.known(i, v.leased | need)
                        if not naive and not w.guard <= known_w:
                            continue
                        pred = under_approx(v, known_w, naive)
                        after = apply_effects(apply_effects(pred, b.action),
                                              L.action)
                        if not w.guard <= after:
                            log["progress_rejections"] += 1
                            continue
                        chosen, chosen_w, chosen_need = b, w, need
                        break
                    if chosen is not None:
                        break
                if chosen is None:
                    v.no_witness += 1
                    log["no_witness"] += 1
                    continue
                if not try_lease(i, chosen_need):
                    continue
                start(chosen.action, chosen, False)
                busy.add(i)
                if chosen_w is not None:
                    audit.append((phase, chosen_w.index))
                    views[i].announced.add(chosen_w.index)
                    channel.broadcast(t, i, "WITNESS", (chosen_w.index, phase))

        # 6. leader claim: a robot that can verify a branch below its ceiling
        if boundary and claim is None:
            for i in range(n):
                v = views[i]
                if i in busy:
                    continue
                if not (v.fresh(t, slot) or no_freshness):
                    continue
                known_ceiling = v.ceiling_at(t)
                if known_ceiling >= PSI_INF:
                    log["claim_stale"] += 1
                    continue
                picked = None
                for b in policy.branches:
                    if b.robot != i or b.rank >= known_ceiling:
                        continue
                    need = required_lease(contention, i, b.action, b.guard)
                    if not leases.available(i, need):
                        log["claim_lease"] += 1
                        continue
                    known_b = contention.known(i, v.leased | need)
                    if not b.guard <= known_b:
                        log["claim_guard_unknown"] += 1
                        continue
                    if not b.guard <= under_approx(v, known_b, naive):
                        log["claim_guard_false"] += 1
                        continue
                    picked = b
                    break
                if picked is None:
                    log["claim_no_branch"] += 1
                    continue
                eff = t + slot
                claim = (i, picked, eff, known_ceiling)
                announcer = i
                log["claims"] += 1
                announce(i, known_ceiling, picked, eff)
                break

        # 7. the announcer re-broadcasts the ceiling for the whole slot, so
        #    every robot keeps an announcement from the current slot
        if announcer >= 0:
            va = views[announcer]
            pend = claim[1] if claim is not None else va.pending_at(t, policy)
            eff = (t // slot) * slot + slot
            announce(announcer, va.ceiling_at(t), pend, eff)

        log["max_parallel"] = max(log["max_parallel"], len(flights))
        log["busy_ticks"] += len(flights)
        if not flights:
            log["stalled_ticks"] += 1
            if log["stalled_ticks"] > 12 * slot:
                reason = "stalled"
                break
        else:
            log["stalled_ticks"] = 0
        t += 1

    # Was the continuation destroyed, or merely unverifiable by the protocol?
    # ``final_valid_ranks`` are the branches whose guard holds in the final
    # state; comparing the smallest one with the ceiling separates a true
    # deadlock from a protocol-level stall.
    final_valid = sorted(b.rank for b in policy.valid(state))
    strictly = all(x > y for x, y in zip(leader_ranks, leader_ranks[1:]))
    mu0 = min((b.rank for b in policy.valid(case.start)), default=0)
    bound = (mu0 + 1) * (2 * dmax + delta)
    makespan = goal_time if reason == "goal" else None
    log["lease_exclusivity_violations"] += leases.exclusivity_violations
    return dict(rule=rule, delta=delta, loss=loss, seed=seed, slot=slot,
                success=reason == "goal", reason=reason, makespan=makespan,
                end_time=t, leader_ranks=leader_ranks,
                leader_ranks_strictly_decreasing=strictly,
                mu0=mu0, bound=bound,
                final_valid_ranks=final_valid,
                final_min_valid_rank=(final_valid[0] if final_valid else None),
                continuation_below_ceiling=int(
                    bool(final_valid) and final_valid[0] < ceiling),
                continuation_destroyed=int(not final_valid),
                final_leases=leases.snapshot(),
                final_state=sorted(state),
                final_views=[sorted(v.s) for v in views],
                view_matches_truth=[v.s == state for v in views],
                still_running=[f.action.name for f in flights],
                bound_exceeded=int(makespan is None or makespan > bound),
                repeated_configuration=repeated,
                channel=channel.stats(), **log, events=events)
