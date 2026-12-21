"""Failure-robust concurrent admission: closing the gap of L426 of the paper.

The paper's ``sigma^Psi_rho`` (implemented as ``executor.pred_progress``) admits
a non-leader action on the single predicted state in which *every* running
action commits.  If some running action then fails, the state the team restarts
from need not lie in ``R_Phi``, which is why the paper leaves "making concurrent
admission closed under the failure of any subset of the running actions" as
future work.

This module adds the missing admission test and measures what it costs.  The
existing executor is **not** modified: the rule is re-implemented here, mirroring
``pred_progress`` line for line, so that the new test and the leader wait can be
switched on and off.  With ``variant="none"`` and no failures the run reproduces
``executor.simulate(..., "pred_progress")`` exactly.

Invariant (J3)
--------------
At the admission of an action ``b`` (rule (iii) with ``b = a_L``, rule (iv)
with ``b = a``), for every set ``F`` of at most ``f`` of the actions running
*before* the admission, the state reached by letting ``b`` and all actions
outside ``F`` commit while those in ``F`` fail lies in ``R_Phi``.

Only subsets of the previously running set are checked.  A subset containing
``b`` gives the state as if ``b`` had never been admitted, which was checked at
the earlier admission; the same holds for subsets containing ``a_L``.  Cost:
``sum_{k<=f} C(|Run|, k) <= (|Run|+1)^f`` scans, each ``O(|B(Phi)| |L|)``; for
``f = 1`` this is ``|Run| + 1`` scans.

Variants
--------
``none``  ``sigma^Psi_rho`` as in the paper: the (J3) test is *evaluated* for the
          monitor but not enforced, so its violations are counted.
``a``     (J3) enforced.  When rule (iii) cannot start ``a_L`` because (J3)
          fails, the leader waits and **no** non-leader is admitted meanwhile.
          The theorem is based on this variant: the running set is then
          guaranteed to empty by ``t*``, so the leader starts and the bound
          ``q d_max`` is unchanged.
``b``     (J3) enforced, and during a leader wait **at most one** non-leader may
          be admitted, and only at the first decision point of the wait.  This
          condition does not refer to durations, cannot starve the leader, and
          still empties the running set by ``t*``.
"""
from __future__ import annotations

import itertools
import random
from typing import Any, Callable, Optional

from examples.concurrency_discrimination.model import Action, State
from .executor import Flight, apply_effects, interferes, potential, predicted
from .ranked import Branch, RankedPolicy

VARIANTS = ("none", "a", "b")


def j3_violation(policy: RankedPolicy, state: State, flights: list[Flight],
                 action: Action, f: int) -> Optional[State]:
    """Return a state outside ``R_Phi`` reachable by at most ``f`` failures.

    The state is the one in which ``action`` and every currently running action
    outside ``F`` commit, while the actions of ``F`` fail and apply no effect.
    ``None`` means (J3) holds.  Running actions are pairwise non-interfering and
    ``action`` has passed the interference test, so the order in which the
    effects are applied does not matter.
    """
    others = [fl.action for fl in sorted(flights, key=lambda x: x.id)]
    for k in range(0, min(f, len(others)) + 1):
        for failed in itertools.combinations(range(len(others)), k):
            bad = set(failed)
            z = state
            for i, a in enumerate(others):
                if i not in bad:
                    z = (z - a.delete) | a.add
            z = (z - action.delete) | action.add
            if potential(policy, z) is None:
                return z
    return None


def simulate_robust(policy: RankedPolicy, durations: dict[str, int], *,
                    variant: str = "none", f: int = 1,
                    selector: str = "branch", checks: str = "",
                    fail_when: Optional[Callable[[Action, Branch, bool, int],
                                                 bool]] = None,
                    max_failures: int = 1, horizon: Optional[int] = None,
                    seed: int = 0) -> dict[str, Any]:
    """Run ``sigma^Psi_rho`` with the (J3) test and optional action failures.

    ``selector`` picks the candidate pool of rule (iv), mirroring the executor:
    ``"branch"`` is ``pred_progress`` (a candidate needs its guard to hold in
    the predicted state), ``"action"`` is ``psi_action_candidates`` (any stored
    branch whose action changes the predicted state).  The admission test is
    the same in both; only the pool differs, which is why the paper's L597 says
    the guarantee does not depend on the selector but the makespan does.

    ``fail_when(action, branch, is_leader, t)`` decides whether a started action
    fails when it reaches its commit time.  At most ``max_failures`` actions
    fail in total.  A failed action applies no effect, and the rule then
    quiesces and restarts as in Corollary ``cor:perturb``.
    """
    if variant not in VARIANTS:
        raise ValueError(variant)
    if selector not in ("branch", "action"):
        raise ValueError(selector)
    if any(c not in "AB2" for c in checks):
        raise ValueError(checks)
    use_a, use_b, use_b2 = "A" in checks, "B" in checks, "2" in checks
    case, goal = policy.case, policy.goal
    rng = random.Random(seed)
    n = case.robots
    dmax = max(durations.values())
    if horizon is None:
        horizon = min(4000, 4 * (len(policy.branches) + 2) * dmax + 50)

    state: State = case.start
    flights: list[Flight] = []
    next_id = 0
    locked: Optional[Branch] = None
    leader_ranks: list[int] = []
    phase_ranks: list[int] = []
    goal_time: Optional[int] = None
    events: list[tuple] = []
    reason = "horizon"

    log = dict(admitted=0, leaders_started=0, non_leader_admissions=0,
               j3_checks=0, j3_violations=0, j3_violations_leader=0,
               j3_violations_non_leader=0, j3_fail_at_empty_run=0,
               leader_waits=0, leader_wait_ticks=0,
               wait_admissions=0, starved=0,
               check_a_rejections=0, check_b_rejections=0, check_b2_rejections=0,
               failures=0, restarts=0, restart_outside_roa=0,
               restart_inside_roa=0, roa_violations=0, goal_lost=0,
               commit_pre_violations=0, start_pre_violations=0,
               max_parallel=0)

    quiescing = False
    failures_in_cycle = 0
    waiting_since: Optional[int] = None
    wait_admitted = 0
    t = 0

    def start(action: Action, branch: Optional[Branch], leader: bool) -> None:
        nonlocal next_id
        if not action.pre <= state:
            log["start_pre_violations"] += 1
        flights.append(Flight(next_id, action, branch, t,
                              t + durations[action.name], leader))
        events.append(("start", t, action.name, leader))
        next_id += 1
        log["admitted"] += 1
        if leader:
            log["leaders_started"] += 1
        else:
            log["non_leader_admissions"] += 1

    def lock(view: State) -> Optional[Branch]:
        if goal <= view:
            return None
        b = next(iter(policy.valid(view)), None)
        if b is not None:
            phase_ranks.append(b.rank)
        return b

    def check_j3(action: Action, leader: bool) -> bool:
        """(J3) test; always evaluated, enforced only outside variant ``none``."""
        log["j3_checks"] += 1
        bad = j3_violation(policy, state, flights, action, f)
        if bad is None:
            return True
        log["j3_violations"] += 1
        if leader:
            log["j3_violations_leader"] += 1
        else:
            log["j3_violations_non_leader"] += 1
        if not flights:
            log["j3_fail_at_empty_run"] += 1
        events.append(("j3_violation", t, action.name, leader, sorted(bad)))
        return variant == "none"

    while t <= horizon:
        # 1. commits and failures
        for fl in sorted([x for x in flights if x.finish == t],
                         key=lambda x: x.id):
            fails = (not quiescing and failures_in_cycle < f
                     and log["failures"] < max_failures
                     and fail_when is not None
                     and fail_when(fl.action, fl.branch, fl.leader, t))
            flights.remove(fl)
            if fails:
                log["failures"] += 1
                failures_in_cycle += 1
                quiescing = True
                events.append(("fail", t, fl.action.name, fl.leader))
            else:
                if not fl.action.pre <= state:
                    log["commit_pre_violations"] += 1
                state = (state - fl.action.delete) | fl.action.add
                events.append(("commit", t, fl.action.name, fl.leader))

        # 2. quiesce and restart after a failure
        if quiescing:
            if flights:
                t += 1
                continue
            log["restarts"] += 1
            if policy.in_roa(state):
                log["restart_inside_roa"] += 1
            else:
                log["restart_outside_roa"] += 1
            events.append(("restart", t, sorted(state),
                           int(policy.in_roa(state))))
            quiescing = False
            failures_in_cycle = 0
            locked = None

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

        # 4. dispatch -- mirrors executor.pred_progress
        busy = {fl.action.robot for fl in flights}
        pred = predicted(state, flights)
        if locked is None and not goal <= pred:
            locked = lock(pred)

        # rule (iii): the leader's action.  As in the reference the loop repeats,
        # so several leader actions may start within one decision point.
        while (locked is not None
               and locked.robot not in busy
               and locked.action.pre <= state
               and not any(interferes(locked.action, fl.action)
                           for fl in flights)):
            if use_a and any(fl.action.delete & locked.guard for fl in flights):
                log["check_a_rejections"] += 1
                break
            if not check_j3(locked.action, True):
                # (J3) fails: the leader waits for the running set to empty
                if waiting_since is None:
                    waiting_since = t
                    log["leader_waits"] += 1
                    wait_admitted = 0
                log["leader_wait_ticks"] += 1
                break
            start(locked.action, locked, True)
            # The reference records the leader rank at start for the rules in
            # EXTRA_RULES, which includes every sigma^Psi_rho selector, and only
            # at commit for the others; see executor.py lines 177 and 320.
            leader_ranks.append(locked.rank)
            busy.add(locked.robot)
            waiting_since = None
            wait_admitted = 0
            pred = predicted(state, flights)
            locked = lock(pred)

        # rule (iv): a non-leader action
        if locked is not None and not goal <= pred:
            allow = True
            if waiting_since is not None:
                # variant a: none while the leader waits; variant b: at most
                # one, and only at the first decision point of the wait
                allow = (variant == "b" and wait_admitted == 0
                         and t == waiting_since)
            if allow:
                for robot in range(n):
                    if robot in busy or robot == locked.robot:
                        continue
                    choice = None
                    for b in policy.branches:
                        if b.robot != robot:
                            continue
                        if selector == "branch":
                            enabled = (b.guard <= pred
                                       and not b.target <= pred)
                        else:
                            enabled = apply_effects(pred, b.action) != pred
                        if not enabled:
                            continue
                        if not b.action.pre <= state:
                            continue
                        if any(interferes(b.action, fl.action)
                               for fl in flights):
                            continue
                        if interferes(b.action, locked.action):
                            continue
                        psi = potential(policy, apply_effects(
                            apply_effects(pred, b.action), locked.action))
                        if psi is None or psi >= locked.rank:
                            continue
                        # Check A: no running action may delete a literal of the
                        # pending leader's guard.  This is what makes the case
                        # "a_L fails, everything else commits" safe, because c_L
                        # then still holds and L stays valid.
                        if use_a and any(fl.action.delete & locked.guard
                                         for fl in flights):
                            log["check_a_rejections"] += 1
                            continue
                        # Check B: the witness must not depend on b's own
                        # effects, so that the case "b fails, a_L succeeds"
                        # still leaves a branch of rank below rho(L).
                        if use_b:
                            base = potential(policy, pred)
                            if base is None or base >= locked.rank:
                                log["check_b_rejections"] += 1
                                continue
                        # B2: the case "b fails, the pending leader succeeds" is
                        # already guaranteed by (J2), whose condition is about
                        # apply_{a_L'}(pred) and not about pred itself.
                        if use_b2:
                            base2 = potential(policy, apply_effects(
                                pred, locked.action))
                            if base2 is None or base2 >= locked.rank:
                                log["check_b2_rejections"] += 1
                                continue
                        if not check_j3(b.action, False):
                            continue
                        choice = b
                        break
                    if choice is not None:
                        start(choice.action, choice, False)
                        busy.add(robot)
                        pred = predicted(state, flights)
                        if waiting_since is not None:
                            wait_admitted += 1
                            log["wait_admissions"] += 1
        log["max_parallel"] = max(log["max_parallel"], len(flights))
        t += 1

    if reason == "horizon" and waiting_since is not None:
        log["starved"] = 1
    strictly = all(x > y for x, y in zip(leader_ranks, leader_ranks[1:]))
    phases_decreasing = all(x > y for x, y in zip(phase_ranks, phase_ranks[1:]))
    return dict(success=reason == "goal", reason=reason, makespan=goal_time,
                end_time=t, leader_ranks=leader_ranks,
                leader_ranks_strictly_decreasing=strictly,
                phase_ranks=phase_ranks,
                phase_ranks_strictly_decreasing=phases_decreasing,
                final_state=sorted(state), events=events, **log)
