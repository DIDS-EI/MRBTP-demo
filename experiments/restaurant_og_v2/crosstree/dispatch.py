"""Event-driven form of the dispatch rules of examples.rank_chain_concurrency.executor.

``executor.simulate`` couples the scheduler with a discrete clock. A physical
world needs the scheduler alone: at every decision point it observes the
committed state s, the running set Run and its own leader lock L, and returns
the actions to start. ``Dispatcher.decide`` is that function, transcribed rule
by rule from ``simulate`` (same candidate order, same tie-breaking, same
counters). ``replay`` re-attaches a discrete clock so tests can check that the
transcription reproduces ``simulate`` event for event.

Rules: serial (sigma_rho), psi_action_candidates (sigma^Psi_rho, the paper's
scheduler), noprogress_action_candidates (its ablation without the progress
test), pred_progress, gate_rank, bt_gate, bt_gate_is.
"""
from __future__ import annotations

import os
import random
from dataclasses import dataclass, field
from typing import Any, Optional

from examples.concurrency_discrimination.model import Action, State
from examples.rank_chain_concurrency.executor import apply_effects, interferes, potential
from examples.rank_chain_concurrency.ranked import Branch, RankedPolicy

PREDICTED_RULES = ("pred_progress", "pred_noprogress", "psi_action_candidates",
                   "noprogress_action_candidates")
ACTION_CANDIDATE_RULES = ("psi_action_candidates", "noprogress_action_candidates")
# rank_chain and leader_gate of executor.simulate: the leader is chosen and locked on the
# real state, and (rank_chain only) non-leaders may not delete the leader's protected set.
CHAIN_RULES = ("chain_protection", "leader_only")
RULES = ("serial", "gate_rank", "bt_gate", "bt_gate_is") + CHAIN_RULES + PREDICTED_RULES
LABELS = {"serial": "sigma_rho (serial)", "psi_action_candidates": "sigma^Psi_rho (CrossTree)",
          "noprogress_action_candidates": "sigma^Psi_rho without progress test",
          "pred_noprogress": "sigma^Psi_rho without progress test (guard candidates)",
          "pred_progress": "sigma^Psi_rho (branch selector)", "gate_rank": "Local-rank + gate",
          "bt_gate": "BT + gate", "bt_gate_is": "BT + gate + pred",
          "chain_protection": "Chain protection", "leader_only": "Leader-only (no protection)"}

# Experiment switch for the follower progress test of the predicted rules.
#   locked  (default, as in executor.simulate): the candidate must keep a
#           smaller-rank branch valid once the *next* chain step (already
#           re-locked on the predicted state) has run;
#   running: the candidate must keep a smaller-rank branch valid once the leader
#           action *currently in flight* has committed, i.e. the team may switch
#           to another branch of the stored policy after the running leader.
PROGRESS_REFS = ("locked", "running")

# Experiment switch for the leader lock of the predicted rules.
#   none  (default, as in executor.simulate): the queued leader chain is kept until
#         a quiesce-and-restart clears it;
#   guard: as in rank_chain, a lock whose guard no longer holds in the predicted
#         state is released (no leader in flight) and the leader is re-chosen.
UNLOCKS = ("none", "guard")


@dataclass
class Flight:
    id: int
    action: Action
    branch: Optional[Branch]
    leader: bool
    meta: dict = field(default_factory=dict)


def predicted(state: State, flights: list[Flight]) -> State:
    for f in sorted(flights, key=lambda f: f.id):
        state = (state - f.action.delete) | f.action.add
    return state


class Dispatcher:
    def __init__(self, policy: RankedPolicy, rule: str, *, seed: int = 0, randomize: bool = False,
                 progress_ref: Optional[str] = None, unlock: Optional[str] = None):
        if rule not in RULES:
            raise ValueError(rule)
        self.policy, self.rule = policy, rule
        self.rng = random.Random(seed)
        self.randomize = randomize
        self.progress_ref = progress_ref or os.environ.get("CROSSTREE_PROGRESS_REF", "locked")
        if self.progress_ref not in PROGRESS_REFS:
            raise ValueError(f"progress_ref must be one of {PROGRESS_REFS}, got {self.progress_ref!r}")
        self.unlock = unlock or os.environ.get("CROSSTREE_UNLOCK", "none")
        if self.unlock not in UNLOCKS:
            raise ValueError(f"unlock must be one of {UNLOCKS}, got {self.unlock!r}")
        self.locked: Optional[Branch] = None
        self.next_id = 0
        self.log: dict[str, Any] = dict(admitted=0, progress_rejections=0, chain_rejections=0,
                                        invariant_violations=0, leader_target_missed=0,
                                        pred_roa_violations=0, leader_invalidated=0,
                                        progress_ref=self.progress_ref, unlock=self.unlock)
        self.leader_ranks: list[int] = []
        self.phase_ranks: list[int] = []
        self._leader_id: Optional[int] = None
        self._leader_branch: Optional[Branch] = None

    def _leader_choice(self, state: State, flights: list[Flight], protect: bool) -> Optional[Branch]:
        """Smallest-rank valid branch on the real state whose protected set no follower deletes."""
        for b in self.policy.valid(state):
            prot = self.policy.protected[b.index] if protect else frozenset()
            if all(not (f.action.delete & prot) for f in flights if not f.leader):
                return b
        return None

    def _progress_ref(self, flights: list[Flight], locked: Optional[Branch]) -> Optional[Branch]:
        """Branch the follower progress test is measured against (see PROGRESS_REFS)."""
        if self.progress_ref == "running":
            for f in reversed(flights):
                if f.leader and f.branch is not None:
                    return f.branch
        return locked

    def reset_lock(self) -> None:
        """Quiesce-and-restart: forget the leader so it is re-chosen from the observed state."""
        self.locked = None
        self._leader_id, self._leader_branch = None, None

    def _flight(self, action: Action, branch: Optional[Branch], leader: bool, state: State) -> Flight:
        if not action.pre <= state:
            raise AssertionError(f"{self.rule}: admitted inapplicable {action.name}")
        f = Flight(self.next_id, action, branch, leader)
        self.next_id += 1
        self.log["admitted"] += 1
        return f

    def decide(self, state: State, running: list[Flight]) -> list[Flight]:
        """Actions to start now, given committed state ``state`` and the running set."""
        policy, rule, goal = self.policy, self.rule, self.policy.goal
        flights = list(running)
        started: list[Flight] = []

        def start(action: Action, branch: Optional[Branch], leader: bool) -> None:
            f = self._flight(action, branch, leader, state)
            flights.append(f)
            started.append(f)

        if goal <= state:
            return started
        busy = {f.action.robot for f in flights}
        if rule == "serial":
            if not flights:
                b = next(iter(policy.valid(state)), None)
                if b is not None:
                    start(b.action, b, True)
        elif rule in CHAIN_RULES:
            protect = rule == "chain_protection"
            # a leader that has committed releases the lock (executor.simulate, step 1)
            if self._leader_id is not None and all(f.id != self._leader_id for f in flights):
                done = self._leader_branch
                self._leader_id, self._leader_branch = None, None
                if done is not None:
                    self.leader_ranks.append(done.rank)
                    if not done.target <= state:
                        self.log["leader_target_missed"] += 1
                self.locked = None
            running_leader = next((f for f in flights if f.leader), None)
            if running_leader is None:
                if self.locked is not None and self.locked.target <= state:
                    self.locked = None
                elif self.locked is not None and not self.locked.guard <= state:
                    self.log["leader_invalidated"] += 1
                    self.locked = None
                if self.locked is None:
                    self.locked = self._leader_choice(state, flights, protect)
                    if self.locked is not None:
                        self.phase_ranks.append(self.locked.rank)
            leader = running_leader.branch if running_leader is not None else self.locked
            prot = frozenset()
            if protect and leader is not None:
                prot = policy.protected[leader.index]
                if any(f.action.delete & prot for f in flights if not f.leader):
                    self.log["invariant_violations"] += 1
            leader_action = None if leader is None else leader.action
            leader_pending = leader is not None and running_leader is None

            def admissible(b: Branch) -> bool:
                if not b.guard <= state or b.target <= predicted(state, flights):
                    return False
                if any(interferes(b.action, f.action) for f in flights):
                    return False
                if leader_pending and (b.robot == leader.robot or interferes(b.action, leader_action)):
                    return False
                if b.action.delete & prot:
                    self.log["chain_rejections"] += 1
                    return False
                return True

            if leader_pending and leader.robot not in busy \
                    and not any(interferes(leader.action, f.action) for f in flights):
                f = self._flight(leader.action, leader, True, state)
                flights.append(f)
                started.append(f)
                busy.add(leader.robot)
                self._leader_id, self._leader_branch = f.id, leader
            for robot in range(policy.case.robots):
                if robot in busy:
                    continue
                choice = next((b for b in policy.branches if b.robot == robot and admissible(b)), None)
                if choice is not None:
                    start(choice.action, choice, False)
                    busy.add(robot)
        elif rule in PREDICTED_RULES:
            pred = predicted(state, flights)

            def progresses(view: State, leader: Branch) -> bool:
                psi = potential(policy, apply_effects(view, leader.action))
                return psi is not None and psi < leader.rank

            def lock(view: State) -> Optional[Branch]:
                if goal <= view:
                    return None
                b = next(iter(policy.valid(view)), None)
                if b is None:
                    self.log["pred_roa_violations"] += 1
                else:
                    self.phase_ranks.append(b.rank)
                return b

            if self.unlock == "guard" and self.locked is not None \
                    and not any(f.leader for f in flights) and not self.locked.guard <= pred:
                self.log["leader_invalidated"] += 1
                self.locked = None
            if self.locked is None and not goal <= pred:
                self.locked = lock(pred)
            locked = self.locked
            if locked is not None and not (locked.action.pre <= pred and progresses(pred, locked)):
                self.log["invariant_violations"] += 1
            while (locked is not None and locked.robot not in busy
                   and locked.action.pre <= state
                   and not any(interferes(locked.action, f.action) for f in flights)):
                start(locked.action, locked, True)
                self.leader_ranks.append(locked.rank)
                busy.add(locked.robot)
                pred = predicted(state, flights)
                if not locked.target <= pred:
                    self.log["leader_target_missed"] += 1
                locked = self.locked = lock(pred)
            if locked is not None:
                for robot in range(policy.case.robots):
                    if robot in busy or robot == locked.robot or goal <= pred:
                        continue
                    ref = self._progress_ref(flights, locked)
                    choice, candidates = None, []
                    for b in policy.branches:
                        if rule in ACTION_CANDIDATE_RULES:
                            enabled = apply_effects(pred, b.action) != pred
                        else:
                            enabled = b.guard <= pred and not b.target <= pred
                        if (b.robot != robot or not enabled or not b.action.pre <= state
                                or any(interferes(b.action, f.action) for f in flights)
                                or interferes(b.action, locked.action)):
                            continue
                        if rule in ("pred_noprogress", "noprogress_action_candidates"):
                            blocked = False
                        else:
                            blocked = not progresses(apply_effects(pred, b.action), ref)
                            if blocked:
                                self.log["progress_rejections"] += 1
                        if blocked:
                            self.log["chain_rejections"] += 1
                            continue
                        if not self.randomize:
                            choice = b
                            break
                        candidates.append(b)
                    if self.randomize and candidates and self.rng.random() < 0.7:
                        choice = self.rng.choice(candidates)
                    if choice is not None:
                        start(choice.action, choice, False)
                        busy.add(robot)
                        pred = predicted(state, flights)
        elif rule == "gate_rank":
            for robot in range(policy.case.robots):
                if robot in busy:
                    continue
                pred = predicted(state, flights)
                choice = next((b for b in policy.branches
                               if b.robot == robot and b.guard <= state and not b.target <= pred
                               and not any(interferes(b.action, f.action) for f in flights)), None)
                if choice is not None:
                    start(choice.action, choice, False)
                    busy.add(robot)
        else:  # bt_gate / bt_gate_is
            for robot in range(policy.case.robots):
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
        return started

    def summary(self) -> dict[str, Any]:
        dec = lambda xs: all(x > y for x, y in zip(xs, xs[1:]))
        return dict(self.log, leader_ranks=self.leader_ranks, phase_ranks=self.phase_ranks,
                    leader_ranks_strictly_decreasing=dec(self.leader_ranks),
                    phase_ranks_strictly_decreasing=dec(self.phase_ranks))


def replay(policy: RankedPolicy, durations: dict[str, int], rule: str, *,
           horizon: Optional[int] = None) -> dict[str, Any]:
    """Discrete-clock driver with the semantics of ``executor.simulate``."""
    d = Dispatcher(policy, rule)
    dmax = max(durations.values())
    if horizon is None:
        horizon = min(4000, 4 * (len(policy.branches) + 2) * dmax + 50)
    state, flights, events = policy.case.start, [], []
    finish: dict[int, int] = {}
    goal_time, reason, t = None, "horizon", 0
    while t <= horizon:
        for f in sorted([f for f in flights if finish[f.id] == t], key=lambda f: f.id):
            state = (state - f.action.delete) | f.action.add
            flights.remove(f)
            events.append(("commit", t, f.action.name, f.leader))
        if goal_time is not None and not policy.goal <= state:
            goal_time = None
        if policy.goal <= state:
            if goal_time is None:
                goal_time = t
            if not flights:
                reason = "goal"
                break
            t += 1
            continue
        for f in d.decide(state, flights):
            flights.append(f)
            finish[f.id] = t + durations[f.action.name]
            events.append(("start", t, f.action.name, f.leader))
        if not flights:
            reason = "stalled"
            break
        t += 1
    return dict(rule=rule, success=reason == "goal", reason=reason,
                makespan=goal_time if reason == "goal" else None, events=events, **d.summary())


__all__ = ["Dispatcher", "Flight", "RULES", "LABELS", "PROGRESS_REFS", "UNLOCKS", "predicted", "replay"]
