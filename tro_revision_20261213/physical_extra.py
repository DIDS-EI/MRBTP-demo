"""Plug three alternative controllers into the same 20 ms physical runner."""
import json
import sys
import subprocess
from concurrent.futures import ThreadPoolExecutor

from physical import OUT, runner, CASES
from crosstree.dispatch import Flight
from dispatchers import Baseline, EXTRA


class Alternative:
    def __init__(self, policy, rule, **kwargs):
        self.control = Baseline(policy, rule)
        self.previous = {}
        self.next_id = 0
        self.reset = False

    def reset_lock(self):
        self.reset = True

    def decide(self, state, running):
        c = self.control
        current = {f.id: f.action for f in running}
        for i, a in self.previous.items():
            if i not in current:
                if self.reset and not a.add <= state:
                    if c.rule == "fd":
                        # After a real failure the residual DAG must be rebuilt
                        # from observation, not advanced as if the skill committed.
                        continue
                    c.active.pop(a.name)
                else:
                    c.commit(a)
        if self.reset and c.rule == "fd":
            if c.fd.calls < 3:
                c.fd.replan(state)
            else:
                c.fd.status = "repair_budget"
                c.fd.plan = []
        self.reset = False
        new = []
        for a in c.ready(state, list(current.values())):
            current[self.next_id] = a
            new.append(Flight(self.next_id, a, None, False))
            self.next_id += 1
        self.previous = current
        return new

    def summary(self):
        c = self.control
        result = dict(c.log, admitted=self.next_id, auctions=c.records)
        if c.rule == "fd":
            result.update(calls=c.fd.calls + c.log["previous_calls"], plan=c.fd.plan_names,
                          fd_seconds=c.fd.planning_s, status=c.fd.status)
        return result


def batch(work):
    runner.Dispatcher = Alternative
    runner.RULES += EXTRA
    runner.LABELS.update(cbt="Resource/barrier BT", auction="Auction BT", fd="FD + monitor")
    for name, rule, seed in work:
        path = OUT / "closed_loop" / f"{name}__{rule}__s{seed}.json"
        if path.exists():
            continue
        output = runner.run(name, rule, seed, level=1., limit=900., out=path)
        print(name, rule, seed, output["reason"], output.get("makespan_s"), flush=True)


def run_chunk(chunk):
    subprocess.run([sys.executable, "-B", __file__, json.dumps(chunk)], check=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        batch(json.loads(sys.argv[1]))
    else:
        work = [(name, rule, seed) for seed in range(10) for name in (*CASES, "og_fetch_go2")
                for rule in EXTRA]
        with ThreadPoolExecutor(12) as pool:
            list(pool.map(run_chunk, [work[i::12] for i in range(12)]))
