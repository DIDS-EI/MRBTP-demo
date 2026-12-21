"""Plan once per unique model before launching physics, without worker contention."""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import physical_extra
from replay import build, OUT, CASES, MOBILE
import causal

DEST = OUT / "offline_fd"
PLANS = DEST / "plans.json"


def signature(actions, start, goal):
    return dict(actions=[[a.name, a.robot, sorted(a.pre), sorted(a.add), sorted(a.delete)] for a in actions],
                start=sorted(start), goal=sorted(goal))


def prepare():
    DEST.mkdir(exist_ok=True)
    data = []
    for scene in (*CASES, MOBILE):
        c = build(scene).case
        planner = causal.FDMonitor(c.actions, c.start, c.goal)
        print(scene, planner.status, planner.planning_s, flush=True)
        data.append(dict(scene=scene, key=signature(c.actions, c.start, c.goal), status=planner.status,
                         seconds=planner.planning_s, names=planner.plan_names))
    PLANS.write_text(json.dumps(data, indent=1))
    assert all(x["status"] == "solved" for x in data)


def simulate(seed):
    plans = json.loads(PLANS.read_text())
    original = causal.fd_optimal
    physical_extra.OUT = DEST
    for rec in plans:
        name = rec["scene"]
        actions = build(name).case.actions
        lookup = {a.name: a for a in actions}

        def cached(space, start, goal, timeout):
            if signature(actions, start, goal) != rec["key"]:
                return original(space, start, goal, timeout)
            assert all(a in space.relevant_actions for a in [lookup[n] for n in rec["names"]])
            return dict(status=rec["status"], plan=[lookup[n] for n in rec["names"]], seconds=rec["seconds"])

        causal.fd_optimal = cached
        physical_extra.batch([(name, "fd", seed)])


def worker(seed):
    subprocess.run([sys.executable, "-B", __file__, str(seed)], check=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        simulate(int(sys.argv[1]))
    else:
        prepare()
        with ThreadPoolExecutor(10) as pool:
            list(pool.map(worker, range(10)))
