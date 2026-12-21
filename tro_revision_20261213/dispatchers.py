"""Dispatcher extensions and a separate Eq. (9) audit at commit epochs."""
from collections import Counter

import py_trees as bt

from crosstree.dispatch import predicted
from examples.rank_chain_concurrency.executor import apply_effects, interferes, potential

PSI = "psi_action_candidates"
ABL = "noprogress_action_candidates"
EXTRA = ("cbt", "auction", "fd")


def audit(policy, state, running, started, lock):
    """Reconstruct the nonleader scan in order, once per distinct grounded action.

    The original code checks duplicate branches and polls at 50 Hz in physics.
    Neither duplicates nor idle polling constitute new scheduling opportunities.
    """
    flights = list(running)
    view = predicted(state, flights)
    for f in started:
        if not f.leader:
            break
        flights.append(f)
        view = apply_effects(view, f.action)
    checks = []
    expected = [f for f in started if not f.leader]
    if lock is not None:
        for r in range(policy.case.robots):
            if r == lock.robot or any(f.action.robot == r for f in flights) or policy.goal <= view:
                continue
            tried = set()
            for b in policy.branches:
                a = b.action
                if b.robot != r or a.name in tried:
                    continue
                tried.add(a.name)
                after = apply_effects(view, a)
                if (not a.pre <= state or after == view or interferes(a, lock.action)
                        or any(interferes(a, f.action) for f in flights)):
                    continue
                rank = potential(policy, apply_effects(after, lock.action))
                reject = rank is None or rank >= lock.rank
                carried = sorted(a.delete & (lock.target - lock.action.add))
                guarded = lock.guard <= view
                assert not (reject and guarded and not carried)
                checks.append(dict(action=a.name, leader=lock.action.name, leader_rank=lock.rank,
                                   guarded=guarded, carried=carried, reject=reject, after_rank=rank))
                if not reject:
                    flight = expected.pop(0)
                    assert flight.action == a
                    flights.append(flight)
                    view = after
                    break
    assert not expected
    return checks


def jobs(case):
    """Hand-written subtask decomposition. Each alternative is a local Sequence.

    Stage labels are absolute barriers for CBT. Auction uses guards, not barriers.
    """
    actions = list(case.actions)
    if case.name == "sorting":
        return [(0, [[actions[0]], [actions[2]]]), (1, [[actions[1]], [actions[3]]])]
    if case.name == "kitting":
        return [(0, [[actions[0]]]), (0, [[actions[2]]]), (1, [[actions[1]]]), (1, [[actions[3]]])]
    if case.name == "relay":
        return [(i, [[a]]) for i, a in enumerate(actions)]
    if case.name == "og_fetch_go2":
        stages = {"NavigateDock": 0, "Load": 1, "WalkLoaded": 2, "Unload": 3, "Retreat": 4}
        return [(stages[a.name.split("(")[0]], [[a]]) for a in actions]
    raise KeyError(case.name)


def resources(a):
    """Designer annotations not inferred from regression."""
    op, args = a.name[:-1].split("(")
    parts = args.split(",")
    if op == "PickPlace":
        return set(parts[1:])
    if op == "Inspect":
        return {parts[1]}
    if op in {"NavigateDock", "Retreat"}:
        return {"bay_" + parts[0]}
    return {"tray"}


class Leaf(bt.behaviour.Behaviour):
    def __init__(self, name, callback):
        super().__init__(name)
        self.callback = callback

    def update(self):
        return self.callback()


def local_tree(owner, actions):
    status = bt.common.Status

    def subtree(a):
        def select():
            owner.selected = a
            return status.RUNNING

        return bt.composites.Sequence(a.name, False, children=[
            Leaf("Assigned", lambda: status.SUCCESS if owner.assignment == a else status.FAILURE),
            Leaf("Applicable", lambda: status.SUCCESS if a.pre <= owner.state else status.FAILURE),
            Leaf("Start", select)])

    return bt.composites.Selector("Local capabilities", False, children=[subtree(a) for a in actions])


class Baseline:
    def __init__(self, policy, rule):
        self.rule, self.policy = rule, policy
        self.done, self.active = set(), {}
        self.log = Counter()
        self.records = []
        case = policy.case
        if rule == "fd":
            from causal import FDMonitor
            self.fd = FDMonitor(case.actions, case.start, case.goal)
        else:
            self.tasks = jobs(case)
            self.loads = Counter()
            self.trees = [local_tree(self, [a for a in case.actions if a.robot == r])
                          for r in range(case.robots)]

    def commit(self, a):
        if self.rule == "fd":
            self.fd.commit(a)
        else:
            self.done.add(self.active.pop(a.name))

    def ready(self, state, running):
        busy = {a.robot for a in running}

        def eligible(a):
            return a.robot not in busy and a.pre <= state and not any(interferes(a, b) for b in running)

        if self.rule == "fd":
            for a in self.fd.ready(state, running):
                if eligible(a):
                    self.fd.start(a)
                    busy.add(a.robot)
                    running.append(a)
                    yield a
            return
        unfinished = [(i, stage, options) for i, (stage, options) in enumerate(self.tasks)
                      if i not in self.done]
        barrier = min((s for _, s, _ in unfinished), default=0)
        for i, stage, options in unfinished:
            if i in self.active.values() or (self.rule == "cbt" and stage > barrier):
                continue
            bids = []
            for seq in options:
                # A single grounded capability is the leaf subtree
                # Sequence(assigned, preconditions, action) on the bidder's BT.
                a, = seq
                if not eligible(a):
                    continue
                if a.name.startswith("Retreat"):
                    prerequisite = "Load(" if "fetch0" in a.name else "Unload("
                    if not any(self.tasks[j][1][0][0].name.startswith(prerequisite) for j in self.done):
                        continue
                if self.rule == "cbt" and any(resources(a) & resources(b) for b in running):
                    self.log["resource_blocks"] += 1
                    continue
                bids.append((self.loads[a.robot] + len(seq), a.robot, a))
            if not bids:
                continue
            if self.rule == "auction":
                _, _, a = min(bids, key=lambda x: x[:2])
                self.log.update(bids=len(bids), awards=1, contested=int(len(bids) > 1))
                self.records.append(dict(task=i, bids=[(r, c) for c, r, _ in bids], winner=a.robot))
            else:
                a = bids[0][-1]
            self.assignment, self.state, self.selected = a, state, None
            self.trees[a.robot].tick_once()
            assert self.selected == a
            self.active[a.name] = i
            self.loads[a.robot] += 1
            busy.add(a.robot)
            running.append(a)
            yield self.selected
