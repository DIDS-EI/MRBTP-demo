"""The event-driven Dispatcher must reproduce executor.simulate event for event.

PYTHONHASHSEED=0 python -m crosstree.check_dispatch [--tasks 300]
(run from experiments/restaurant_og_v2)
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
for p in (str(ROOT), str(PROJECT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from examples.concurrency_discrimination.model import conflict_case, independent_case  # noqa: E402
from examples.rank_chain_concurrency.executor import simulate  # noqa: E402
from examples.rank_chain_concurrency.run import RANDOM_SETTINGS, hetero, plan  # noqa: E402
from examples.rank_chain_concurrency.tasks import random_case  # noqa: E402

from crosstree.dispatch import RULES, replay  # noqa: E402

COUNTERS = ("progress_rejections", "invariant_violations", "leader_target_missed")


def compare(policy, durations, tag):
    bad = []
    for rule in RULES:
        a, b = simulate(policy, durations, rule), replay(policy, durations, rule)
        same = (a["success"] == b["success"] and a["makespan"] == b["makespan"]
                and a["events"] == b["events"] and all(a[k] == b[k] for k in COUNTERS))
        if not same:
            bad.append(dict(case=tag, rule=rule, simulate=a["reason"], replay=b["reason"]))
    return bad


def main(n_tasks):
    cases = [("protect_" + k, conflict_case(k)) for k in ("equal", "subset", "overlap")]
    cases.append(("independent", independent_case()))
    for i in range(n_tasks):
        setting = ("mild", "interfering", "dense")[i % 3]
        cases.append((f"{setting}_{i}", random_case(i, 2 + i % 3, **RANDOM_SETTINGS[setting])))
    checked, bad = 0, []
    for tag, case in cases:
        policy, status = plan(case, 10.0)
        if policy is None:
            continue
        for seed in range(2):
            bad += compare(policy, hetero(case, seed), f"{tag}/d{seed}")
            checked += len(RULES)
    report = dict(cases=len(cases), rule_runs=checked, mismatches=len(bad), examples=bad[:10])
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", type=int, default=300)
    raise SystemExit(1 if main(ap.parse_args().tasks)["mismatches"] else 0)
