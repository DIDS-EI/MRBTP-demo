"""Separate controlled-prefix loss experiment; no changes to the main runs."""
from copy import copy
import json
from run import Controller, Kitchen, OUT, SCENES, compile_policy, op


def reachable(actions, state, goal):
    """Full finite-state oracle, used for labeling only, never for dispatch."""
    seen, todo = {state}, [state]
    for s in todo:
        if goal <= s:
            return True
        for a in actions:
            if a.pre <= s and a.apply(s) not in seen:
                seen.add(a.apply(s))
                todo.append(a.apply(s))
    return False


def trial(c, scene, seed, prefix):
    w = Kitchen(c, scene, seed)
    p = compile_policy(scene, "same", False)
    state = w.observe()
    assert state == p.case.start
    actions = []

    def execute(a):
        nonlocal state
        cmds = w.commands(a)
        assert cmds
        for cmd in cmds:
            if not w.execute(cmd, len(w.trace)+1):
                raise RuntimeError(w.trace[-1])
        state = a.apply(state)
        assert state == w.observe()
        actions.append(a.name)

    # Externally impose one applicable primitive skill, then retire agent 0.
    execute(next(a for a in p.case.actions if a.robot == 0 and op(a) == prefix))
    after = sorted(state)
    remaining = [a for a in p.case.actions if a.robot == 1]
    raw = [b for b in p.branches if b.robot == 1]
    keep = []
    for b in raw:
        if b.target == p.goal or any(x.guard == b.target and x.rank < b.rank for x in keep):
            keep.append(b)
    q = copy(p)
    q.branches = tuple(keep)
    record = dict(scene=scene, seed=seed, prefix=prefix, retired=0, draw=w.draw,
                  loss_state=after, loss_round=len(w.trace), raw_size=len(raw), closed_size=len(keep),
                  raw_valid=sum(b.guard <= state for b in raw), closed_valid=len(q.valid(state)),
                  solvable=reachable(remaining, state, p.goal))
    ranks = []
    while not p.goal <= state and q.valid(state):
        b = q.valid(state)[0]
        assert not ranks or b.rank < ranks[-1]
        ranks.append(b.rank)
        execute(b.action)
    return dict(record, success=p.goal <= w.observe(), final=sorted(w.observe()), ranks=ranks,
                actions=actions, trace=w.trace)


if __name__ == "__main__":
    directory = OUT/"loss"
    directory.mkdir(exist_ok=True)
    c = Controller(scene="FloorPlan1", agentCount=2, width=160, height=160, gridSize=.25,
                   allowAgentsToIntersect=True)
    try:
        for scene in SCENES:
            for seed in range(10):
                for prefix in ("pick", "open"):
                    path = directory/f"{scene}__{prefix}__{seed}.json"
                    if path.exists():
                        continue
                    r = trial(c, scene, seed, prefix)
                    temp = path.with_suffix(".tmp")
                    temp.write_text(json.dumps(r, separators=(",", ":")))
                    temp.replace(path)
                    print(path.stem, r["solvable"], r["success"], r["raw_size"], r["closed_size"],
                          r["raw_valid"], r["closed_valid"], flush=True)
    finally:
        c.stop()
