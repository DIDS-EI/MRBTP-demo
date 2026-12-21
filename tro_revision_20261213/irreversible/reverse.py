"""Out-of-policy physical check: back up and physically reclose the emptied gate."""
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from cell import FEED
from run import run, OUT, CASES, RankedPolicy, write
from dispatchers import ABL, PSI


def test(task):
    p = RankedPolicy(CASES[task])
    results = Counter()
    for seed in range(10):
        path = OUT / "reverse" / f"{task}__s{seed}.json"
        if not path.exists():
            directory = OUT / "raw" / task
            old = json.loads((directory / f"{ABL}__s{seed}.json").read_text())
            if old["reason"] != "stalled":
                continue
            control = json.loads((directory / f"{PSI}__s{seed}.json").read_text())
            reject, = [x for x in control["checks"] if x["reject"]]
            a, = [x for x in old["timeline"] if x["action"] == reject["action"]]
            terminal = []
            repeat = run(p, ABL, seed, terminal=terminal)
            assert repeat["reason"] == "stalled" and old["final"] == repeat["final"]
            c, = terminal
            r, i = a["robot"], c.labels.index(a["fruit"])
            assert c.in_bowl(r, i) and not c.stock(i)
            stable, max_z = 0, 0.
            for k in range(750):
                err = FEED[i]-c.bowl[r].xpos[0]
                if abs(err) < .004:
                    v = 0.
                    stable += 1
                    c.d.ctrl[13+2*i] = 0.
                else:
                    v = max(-.32, min(.32, 4*err))
                    stable = 0
                c.d.ctrl[4*r:4*r+4] = v/.0481
                c.tick()
                max_z = max(max_z, float(c.food[i].xpos[2]))
                if stable == 50:
                    break
            assert stable == 50 and abs(c.snapshot()["gates"][i]) < .002
            write(path, dict(task=task, seed=seed, fruit=a["fruit"], robot=r,
                             before=old["final"], after=c.snapshot(), max_z=max_z,
                             elapsed_s=(k+1)/50, recovered=bool(c.stock(i)),
                             retained=bool(c.in_bowl(r, i))))
        row = json.loads(path.read_text())
        results.update(n=1, recovered=int(row["recovered"]), retained=int(row["retained"]))
    return results


if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=4) as pool:
        print(sum(pool.map(test, CASES), Counter()))
