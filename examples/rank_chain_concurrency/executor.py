"""Discrete-time execution of a ranked Multi-BT under several dispatch rules.

Semantics (shared by every rule): an admitted action starts at boundary t,
applies no effect at start and commits at t + d. At every boundary, due
completions are applied first (in admission order), then the goal is
evaluated, then new actions are dispatched. Real preconditions are checked
at admission and recorded again at commit. One robot runs at most one action.

Rules
-----
serial       sigma_rho: one action at a time, smallest-rank valid branch.
rank_chain   sigma^par_rho: a leader chosen as in sigma_rho among branches
             whose protected set no running action deletes, and locked until it
             commits or its target holds in the real state; other idle robots
             may run a valid branch that does not interfere with any running
             action or the pending leader, does not use the pending leader's
             robot, and deletes nothing in P(leader).
leader_gate  ablation of rank_chain without the protected sets: the leader is
             the smallest-rank valid branch (re-chosen if its guard is lost)
             and non-leaders pass the common gate only.
gate_rank    each idle robot runs its own smallest-rank valid branch whenever
             it does not interfere with running actions (common gate only).
bt_gate      each idle robot runs what its planned py_trees BT selects on the
             real state, subject to the common gate (no intentions).
bt_gate_is   as bt_gate, but the BT is ticked on the state predicted from the
             running actions (atomic intention sharing); the selected action
             must be really applicable.

``delay`` and ``loss`` model delayed and refused admission of rank_chain
non-leaders on top of a shared, exact execution state: a proposal made at t
starts at t + delay only if it was accepted (probability (1 - loss)^(n - 1))
and it still passes the admission test against the real state and running
set. This is a centralized abstraction; it does not model robots holding
different views of the running set.

Each rank_chain run also checks the bound
    goal time <= sum of started leader durations + phases * (d_max + delay),
where a phase is one locked leader.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Optional

from examples.concurrency_discrimination.model import Action, State
from .ranked import Branch, RankedPolicy

RULES = ("serial", "rank_chain", "leader_gate", "gate_rank", "bt_gate", "bt_gate_is")
# pred_leader: the leader is the smallest-rank branch valid in the predicted
# state (all running actions committed) and is re-locked as soon as its action
# starts; other robots may run any branch valid in the predicted state whose
# action is applicable, interferes with no running action or the pending
# leader, and deletes nothing in the pending leader's guard.
# pred_progress: as pred_leader, but a non-leader may delete literals of the
# pending leader's guard as long as starting the leader afterwards still
# leads to a predicted state with a valid branch of smaller rank (or the goal).
# pred_noprogress: ablation of pred_progress without the potential test.
# psi_is: as pred_progress, but the non-leader candidate is selected by the
#         robot's planned BT ticked on the state predicted from running actions
#         (atomic intention sharing); the σΨ admission test is still enforced.
# psi_action_candidates: as pred_progress, but a non-leader candidate is any
#         action of a stored branch that changes the predicted state; its guard
#         need not hold. noprogress_action_candidates: its ablation without
#         the potential test.
EXTRA_RULES = ("pred_leader", "pred_progress", "pred_noprogress", "psi_is",
               "psi_action_candidates", "noprogress_action_candidates")
ACTION_CANDIDATE_RULES = ("psi_action_candidates", "noprogress_action_candidates")


def potential(policy: RankedPolicy, state: State) -> Optional[int]:
    """Smallest rank of a branch valid in ``state``; -1 at the goal; None outside R_Phi."""
    if policy.goal <= state:
        return -1
    b = next(iter(policy.valid(state)), None)
    return None if b is None else b.rank


def apply_effects(state: State, action: Action) -> State:
    return (state - action.delete) | action.add


def interferes(a: Action, b: Action) -> bool:
    return bool(a.robot == b.robot or a.delete & (b.pre | b.add)
                or b.delete & (a.pre | a.add))


@dataclass
class Flight:
    id: int
    action: Action
    branch: Optional[Branch]
    start: int
    finish: int
    leader: bool


def predicted(state: State, flights: list[Flight]) -> State:
    for f in sorted(flights, key=lambda f: f.id):
        state = (state - f.action.delete) | f.action.add
    return state


def simulate(policy: RankedPolicy, durations: dict[str, int], rule: str, *,
             delay: int = 0, loss: float = 0.0, seed: int = 0,
             horizon: Optional[int] = None, randomize: bool = False,
             perturb_at: Optional[int] = None,
             perturb_add: frozenset[str] = frozenset(),
             perturb_del: frozenset[str] = frozenset(),
             initial_state: Optional[State] = None,
             detect_cycles: bool = False) -> dict[str, Any]:
    if rule not in RULES + EXTRA_RULES:
        raise ValueError(rule)
    if (delay or loss) and rule != "rank_chain":
        raise ValueError("delay/loss only model the rank_chain protocol")
    if detect_cycles and (rule not in ("pred_progress", "pred_noprogress")
                          + ACTION_CANDIDATE_RULES
                          or randomize or delay or loss or perturb_at is not None):
        raise ValueError("cycle certificate requires deterministic predicted-rule execution")
    seen_configurations = {}
    repeated_configuration = None
    case, goal = policy.case, policy.goal
    rng = random.Random(seed)
    n = case.robots
    dmax = max(durations.values())
    if horizon is None:
        horizon = min(4000, 4 * (len(policy.branches) + 2) * (dmax + delay) + 50)
    state: State = case.start if initial_state is None else frozenset(initial_state)
    flights: list[Flight] = []
    pending: dict[int, tuple[Branch, int]] = {}  # robot -> (branch, start time)
    next_id = 0
    goal_time: Optional[int] = None
    log = dict(admitted=0, redundant=0, commit_pre_violations=0, roa_violations=0,
               invariant_violations=0, goal_lost=0, leader_target_missed=0,
               chain_rejections=0, proposals_lost=0, proposals_dropped=0,
               leader_invalidated=0, max_parallel=0, busy_ticks=0,
               progress_rejections=0,
               perturbed=0, perturb_in_roa=None, perturb_with_flights=0)
    leader_ranks: list[int] = []
    phase_ranks: list[int] = []
    locked: Optional[Branch] = None
    leader_time = 0
    events: list[tuple] = []
    reason = "horizon"
    t = 0

    def start(action: Action, branch: Optional[Branch], leader: bool) -> None:
        nonlocal next_id, leader_time
        if leader:
            leader_time += durations[action.name]
        if not action.pre <= state:
            raise AssertionError(f"{rule}: admitted inapplicable {action.name}")
        flights.append(Flight(next_id, action, branch, t, t + durations[action.name], leader))
        events.append(("start", t, action.name, leader))
        next_id += 1
        log["admitted"] += 1

    protect = rule == "rank_chain"

    def leader_choice() -> Optional[Branch]:
        for b in policy.valid(state):
            prot = policy.protected[b.index] if protect else frozenset()
            if all(not (f.action.delete & prot) for f in flights if not f.leader):
                return b
        return None

    while t <= horizon:
        # 1. completions
        for f in sorted([f for f in flights if f.finish == t], key=lambda f: f.id):
            if not f.action.pre <= state:
                log["commit_pre_violations"] += 1
            if f.action.add <= state and not (f.action.delete & state):
                log["redundant"] += 1
            state = (state - f.action.delete) | f.action.add
            flights.remove(f)
            events.append(("commit", t, f.action.name, f.leader))
            if f.leader and rule not in EXTRA_RULES:
                leader_ranks.append(f.branch.rank)
                locked = None
                if not f.branch.target <= state:
                    log["leader_target_missed"] += 1
        # 2. exogenous state perturbation at a decision point
        if perturb_at is not None and t == perturb_at and not log["perturbed"]:
            before = state
            state = (state - perturb_del) | perturb_add
            log["perturbed"] = 1
            log["perturb_in_roa"] = int(policy.in_roa(state))
            log["perturb_with_flights"] = int(bool(flights))
            events.append(("perturb", t, sorted(before), sorted(state),
                           int(bool(flights))))
        # 3. monitors
        if goal_time is not None and not goal <= state:
            log["goal_lost"] += 1
            goal_time = None
        if not policy.in_roa(state):
            log["roa_violations"] += 1
        if goal <= state:
            if goal_time is None:
                goal_time = t
            pending.clear()
            if not flights:
                reason = "goal"
                break
            t += 1
            continue
        if detect_cycles and repeated_configuration is None:
            running = tuple((f.action.name, f.branch.index if f.branch else None,
                             f.finish - t, f.leader) for f in sorted(flights, key=lambda x: x.id))
            leader_index = None if locked is None else locked.index
            key = (state, running, leader_index)
            if key in seen_configurations:
                first = seen_configurations[key]
                repeated_configuration = dict(first_tick=first, repeat_tick=t,
                    period_ticks=t-first, state=sorted(state), running=running,
                    locked_branch=leader_index, locked_rank=None if locked is None else locked.rank)
            else:
                seen_configurations[key] = t
        # 3. dispatch
        busy = {f.robot for f in (x.action for x in flights)}
        if rule == "serial":
            if not flights:
                b = next(iter(policy.valid(state)), None)
                if b is not None:
                    start(b.action, b, True)
        elif rule in ("rank_chain", "leader_gate"):
            running_leader = next((f for f in flights if f.leader), None)
            if running_leader is None:
                if locked is not None and locked.target <= state:
                    locked = None
                elif locked is not None and not locked.guard <= state:
                    log["leader_invalidated"] += 1
                    locked = None
                if locked is None:
                    locked = leader_choice()
                    if locked is not None:
                        phase_ranks.append(locked.rank)
            leader = running_leader.branch if running_leader else locked
            if protect and leader is not None:
                prot = policy.protected[leader.index]
                if any(f.action.delete & prot for f in flights if not f.leader):
                    log["invariant_violations"] += 1
            leader_action = None if leader is None else leader.action
            leader_pending = leader is not None and running_leader is None
            prot = (policy.protected[leader.index]
                    if protect and leader is not None else frozenset())

            def admissible(b: Branch) -> bool:
                if not b.guard <= state or b.target <= predicted(state, flights):
                    return False
                if any(interferes(b.action, f.action) for f in flights):
                    return False
                if leader_pending and (b.robot == leader.robot
                                       or interferes(b.action, leader_action)):
                    return False
                if b.action.delete & prot:
                    log["chain_rejections"] += 1
                    return False
                return True

            # proposals due now
            for robot in sorted(pending):
                b, due = pending[robot]
                if due != t:
                    continue
                del pending[robot]
                if admissible(b):
                    start(b.action, b, False)
                    busy.add(robot)
                else:
                    log["proposals_dropped"] += 1
            # The leader is tried only after due proposals are resolved, so a
            # proposal it blocks is dropped first and frees its robot.
            if leader_pending:
                guard_ok = leader.robot not in busy and leader.robot not in pending
                clash = any(interferes(leader.action, f.action) for f in flights)
                if guard_ok and not clash:
                    start(leader.action, leader, True)
                    busy.add(leader.robot)
                    leader_pending = False
            for robot in range(n):
                if robot in busy or robot in pending:
                    continue
                choice = next((b for b in policy.branches
                               if b.robot == robot and admissible(b)), None)
                if choice is None:
                    continue
                if loss and rng.random() >= (1.0 - loss) ** (n - 1):
                    log["proposals_lost"] += 1
                elif delay == 0:
                    start(choice.action, choice, False)
                    busy.add(robot)
                else:
                    pending[robot] = (choice, t + delay)
        elif rule in EXTRA_RULES:
            pred = predicted(state, flights)

            def progresses(view: State, leader: Branch) -> bool:
                psi = potential(policy, apply_effects(view, leader.action))
                return psi is not None and psi < leader.rank

            def lock(view: State) -> Optional[Branch]:
                if goal <= view:
                    return None
                b = next(iter(policy.valid(view)), None)
                if b is None:
                    log["pred_roa_violations"] = log.get("pred_roa_violations", 0) + 1
                else:
                    phase_ranks.append(b.rank)
                return b

            if locked is None and not goal <= pred:
                locked = lock(pred)
            if locked is not None and not (locked.action.pre <= pred
                                           and progresses(pred, locked)):
                log["invariant_violations"] += 1
            while (locked is not None and locked.robot not in busy
                   and locked.action.pre <= state
                   and not any(interferes(locked.action, f.action) for f in flights)):
                start(locked.action, locked, True)
                leader_ranks.append(locked.rank)
                busy.add(locked.robot)
                pred = predicted(state, flights)
                if not locked.target <= pred:
                    log["leader_target_missed"] += 1
                locked = lock(pred)
            if locked is not None:
                for robot in range(n):
                    if robot in busy or robot == locked.robot or goal <= pred:
                        continue
                    choice = None
                    candidates = []
                    pool = policy.branches
                    if rule == "psi_is":
                        selected = policy.bt_select(robot, pred)
                        pool = ([b for b in policy.branches if b.action.name == selected.name]
                                if selected is not None else [])
                    for b in pool:
                        if rule in ACTION_CANDIDATE_RULES:
                            candidate_enabled = apply_effects(pred, b.action) != pred
                        else:
                            candidate_enabled = b.guard <= pred and not b.target <= pred
                        if (b.robot != robot or not candidate_enabled
                                or not b.action.pre <= state
                                or any(interferes(b.action, f.action) for f in flights)
                                or interferes(b.action, locked.action)):
                            continue
                        if rule == "pred_leader":
                            blocked = bool(b.action.delete & locked.guard)
                        elif rule in ("pred_noprogress", "noprogress_action_candidates"):
                            blocked = False
                        else:
                            blocked = not progresses(apply_effects(pred, b.action), locked)
                            if blocked:
                                log["progress_rejections"] += 1
                        if blocked:
                            log["chain_rejections"] += 1
                            continue
                        if not randomize:
                            choice = b
                            break
                        candidates.append(b)
                    if randomize and candidates and rng.random() < 0.7:
                        choice = rng.choice(candidates)
                    if choice is not None:
                        start(choice.action, choice, False)
                        busy.add(robot)
                        pred = predicted(state, flights)
        elif rule == "gate_rank":
            for robot in range(n):
                if robot in busy:
                    continue
                pred = predicted(state, flights)
                choice = next((b for b in policy.branches
                               if b.robot == robot and b.guard <= state
                               and not b.target <= pred
                               and not any(interferes(b.action, f.action) for f in flights)),
                              None)
                if choice is not None:
                    start(choice.action, choice, False)
                    busy.add(robot)
        else:  # bt_gate / bt_gate_is
            for robot in range(n):
                if robot in busy:
                    continue
                view = predicted(state, flights) if rule == "bt_gate_is" else state
                a = policy.bt_select(robot, view)
                if a is None or not a.pre <= state:
                    continue
                if any(interferes(a, f.action) for f in flights):
                    continue
                start(a, None, False)
                busy.add(robot)
        log["max_parallel"] = max(log["max_parallel"], len(flights))
        log["busy_ticks"] += len(flights)
        if not flights and not pending:
            reason = "stalled"
            break
        t += 1

    strictly_decreasing = all(x > y for x, y in zip(leader_ranks, leader_ranks[1:]))
    phases_decreasing = all(x > y for x, y in zip(phase_ranks, phase_ranks[1:]))
    makespan = goal_time if reason == "goal" else None
    if rule in EXTRA_RULES:
        bound = len(phase_ranks) * dmax
    else:
        bound = leader_time + len(phase_ranks) * (dmax + delay)
    return dict(rule=rule, delay=delay, loss=loss, seed=seed,
                success=reason == "goal", reason=reason,
                makespan=makespan,
                end_time=t, leader_ranks=leader_ranks,
                leader_ranks_strictly_decreasing=strictly_decreasing,
                phase_ranks=phase_ranks, phase_ranks_strictly_decreasing=phases_decreasing,
                bound=bound,
                bound_exceeded=int(makespan is None or makespan > bound),
                repeated_configuration=repeated_configuration,
                **log, events=events)


__all__ = ["RULES", "simulate", "interferes", "predicted"]
