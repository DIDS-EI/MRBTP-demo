"""Exact-stock stratum of kitchen.py; only the physical grounding is new."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kitchen
import causal
import dispatchers
from offline_fd import signature
from physical import OUT as ROOT, RULES as BASE

OUT = ROOT / "irreversible"
RULES = (*BASE, *dispatchers.EXTRA)
CASES = {c.name: c for c, _, spare in kitchen.instances() if c.robots == 3 and not spare}
assert len(CASES) == 60


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False))
    part.replace(path)


def portion(a):
    # Identify a loading action by its resource precondition, not by robot ID.
    return next((x for x in kitchen.FRUIT if f"P({x})" in a.pre), None)


def jobs(case):
    # With exactly three portions, all must be dispatched. Visit feeders in
    # physical left-to-right order; all applicable carts can bid for a dose.
    return ([(0, [[a] for a in case.actions if portion(a) == x]) for x in case.name.split("_")[3:]]
            + [(1, [[a]]) for a in case.actions if portion(a) is None])


def resources(a):
    return {f"bowl{a.robot}"} | ({portion(a)} if portion(a) else set())


def plan(c):
    path = OUT / "plans" / (c.name+".json")
    key = signature(c.actions, c.start, c.goal)
    if not path.exists():
        monitor = causal.FDMonitor(c.actions, c.start, c.goal)
        if monitor.status != "solved":
            raise RuntimeError((c.name, monitor.status))
        write(path, dict(key=key, names=monitor.plan_names, seconds=monitor.planning_s))
    rec = json.loads(path.read_text())
    assert key == rec["key"]
    return rec


def register(c):
    dispatchers.jobs, dispatchers.resources = jobs, resources
    rec = plan(c)
    lookup = {a.name: a for a in c.actions}

    def cached(space, start, goal, timeout):
        if signature(c.actions, start, goal) != rec["key"]:
            return original(space, start, goal, timeout)
        seq = [lookup[n] for n in rec["names"]]
        assert set(seq) <= set(space.relevant_actions)
        return dict(status="solved", plan=seq, seconds=rec["seconds"])

    causal.fd_optimal = cached


original = causal.fd_optimal
if __name__ == "__main__":
    for case in CASES.values():
        print(case.name, plan(case)["seconds"], flush=True)
