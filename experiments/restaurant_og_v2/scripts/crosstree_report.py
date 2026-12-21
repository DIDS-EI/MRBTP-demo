"""Aggregate CrossTree runs into CSV/Markdown tables and Gantt charts.

    python3 scripts/crosstree_report.py --dirs outputs/crosstree/batch_l1 outputs/crosstree/smoke

Writes ``<outdir>/runs.csv``, ``<outdir>/summary.md`` and
``<outdir>/gantt_<task>__<rule>__s<seed>.png`` for the runs selected by
``--gantt`` (default: seed 0 of every task x rule, if present).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
for p in (str(PROJECT), str(ROOT)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)


def pick_python():
    for c in (os.environ.get("CROSSTREE_PYTHON"), sys.executable,
              str(Path.home() / ".workbuddy/binaries/python/envs/mujoco/bin/python")):
        if c and subprocess.run([c, "-c", "import matplotlib"], capture_output=True).returncode == 0:
            return c
    return sys.executable


try:
    from crosstree.dispatch import LABELS, RULES  # noqa: E402
    from crosstree.runner import TASK_IDS  # noqa: E402
except ImportError:
    _py = pick_python()
    if _py != sys.executable:
        os.execv(_py, [_py, str(Path(__file__).resolve()), *sys.argv[1:]])
    raise

FIELDS = ["task", "rule", "rule_label", "seed", "randomization_level", "success", "reason",
          "failure", "makespan_s", "sim_time_s", "wall_s", "commits", "commit_pre_violations",
          "mismatch_literals", "commits_with_mismatch", "skill_failures", "roa_violation_ticks",
          "max_parallel", "decision_median_us", "decision_p95_us", "decision_max_us",
          "invariant_violations", "leader_ranks_strictly_decreasing", "admitted",
          "progress_rejections", "chain_rejections", "progress_ref", "unlock",
          "leader_invalidated"]


def load(dirs):
    runs = []
    for d in dirs:
        for f in sorted(Path(d).glob("*.json")):
            try:
                r = json.loads(f.read_text())
            except json.JSONDecodeError:
                print(f"skip (unreadable): {f}")
                continue
            if "timeline" not in r:
                continue
            r["_file"] = str(f)
            runs.append(r)
    return runs


def row(r):
    d, du = r.get("dispatcher", {}), r.get("decision_us", {})
    return {
        "task": r["task"], "rule": r["rule"], "rule_label": r.get("rule_label", ""),
        "seed": r["seed"], "randomization_level": r.get("randomization_level"),
        "success": int(bool(r["success"])), "reason": r["reason"], "failure": r.get("failure") or "",
        "makespan_s": r.get("makespan_s"), "sim_time_s": r.get("sim_time_s"),
        "wall_s": r.get("wall_s"), "commits": r.get("commits"),
        "commit_pre_violations": r.get("commit_pre_violations"),
        "mismatch_literals": r.get("mismatch_literals"),
        "commits_with_mismatch": r.get("commits_with_mismatch"),
        "skill_failures": len(r.get("skill_failures") or []),
        "roa_violation_ticks": r.get("roa_violation_ticks"),
        "max_parallel": r.get("max_parallel"),
        "decision_median_us": du.get("median"), "decision_p95_us": du.get("p95"),
        "decision_max_us": du.get("max"),
        "invariant_violations": d.get("invariant_violations"),
        "leader_ranks_strictly_decreasing": d.get("leader_ranks_strictly_decreasing"),
        "admitted": d.get("admitted"),         "progress_rejections": d.get("progress_rejections"),
        "chain_rejections": d.get("chain_rejections"),
        "progress_ref": d.get("progress_ref", "locked"),
        "unlock": d.get("unlock", "none"),
        "leader_invalidated": d.get("leader_invalidated", 0),
    }


def fmt(x, nd=1):
    return "-" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def summarize(runs):
    groups = defaultdict(list)
    for r in runs:
        d = r.get("dispatcher", {})
        ref = f"{d.get('progress_ref', 'locked')}/unlock={d.get('unlock', 'none')}"
        groups[(r["task"], r["rule"], ref)].append(r)
    serial_ref = {}
    for (task, rule, ref), rs in groups.items():
        if rule == "serial":
            ms = [r["makespan_s"] for r in rs if r["success"]]
            if ms:
                serial_ref[(task, ref)] = median(ms)
    lines = ["| task | rule | variant | n | success | makespan med (s) | vs serial | max parallel | "
             "commits | mismatch | skill fail | pre viol | RoA viol ticks | decision p95 (us) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    order = {r: i for i, r in enumerate(RULES)}
    for (task, rule, ref) in sorted(groups, key=lambda k: (TASK_IDS.index(k[0]) if k[0] in TASK_IDS else 99,
                                                           order.get(k[1], 99), k[2])):
        rs = groups[(task, rule, ref)]
        ms = [r["makespan_s"] for r in rs if r["success"]]
        med = median(ms) if ms else None
        base = serial_ref.get((task, ref)) or next((v for (t, _), v in serial_ref.items() if t == task), None)
        speed = f"{base / med:.2f}x" if med and base else "-"
        p95 = [r["decision_us"]["p95"] for r in rs if r.get("decision_us", {}).get("p95")]
        lines.append(
            f"| {task} | {LABELS.get(rule, rule)} | {ref} | {len(rs)} | "
            f"{sum(bool(r['success']) for r in rs)}/{len(rs)} | "
            f"{fmt(med, 2)} | {speed} | {fmt(mean(r['max_parallel'] for r in rs), 2)} | "
            f"{fmt(mean(r['commits'] for r in rs), 1)} | {sum(r['mismatch_literals'] for r in rs)} | "
            f"{sum(len(r.get('skill_failures') or []) for r in rs)} | "
            f"{sum(r['commit_pre_violations'] for r in rs)} | {sum(r['roa_violation_ticks'] for r in rs)} | "
            f"{fmt(median(p95) if p95 else None, 0)} |")
    return "\n".join(lines)


def gantt(r, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    recs = [t for t in r["timeline"] if t["robot"] != "*" and t.get("start") is not None]
    robots = r.get("robots") or sorted({t["robot"] for t in recs})
    fig, ax = plt.subplots(figsize=(11, 0.6 * len(robots) + 1.6))
    colors = {True: "#c0392b", False: "#2e86c1"}
    for t in recs:
        end = t.get("end") if t.get("end") is not None else r["sim_time_s"]
        y = robots.index(t["robot"])
        ax.barh(y, end - t["start"], left=t["start"], height=0.55,
                color=colors[bool(t.get("leader"))], edgecolor="black", linewidth=0.4)
        label = t["action"].split("(")[0]
        if end - t["start"] > 0.04 * max(r["sim_time_s"], 1e-6):
            ax.text(t["start"] + (end - t["start"]) / 2, y, label, ha="center", va="center",
                    fontsize=7, color="white")
    for t in r["timeline"]:
        if t["robot"] == "*":
            ax.axvline(t["start"], color="black", linestyle=":", linewidth=1)
    ax.set_yticks(range(len(robots)), robots)
    ax.invert_yaxis()
    ax.set_xlabel("simulated time (s)")
    ax.set_xlim(0, max(r["sim_time_s"], 1e-6))
    title = f"{r['task']} | {r.get('rule_label', r['rule'])} | seed {r['seed']} | " \
            f"{r['reason']}" + (f" | makespan {r['makespan_s']:.1f}s" if r.get("makespan_s") else "")
    ax.set_title(title, fontsize=10)
    ax.legend(handles=[Patch(color="#c0392b", label="leader"), Patch(color="#2e86c1", label="follower")],
              loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="+", default=[str(ROOT / "outputs" / "crosstree" / "batch_l1")])
    ap.add_argument("--outdir", default=str(ROOT / "outputs" / "crosstree" / "report"))
    ap.add_argument("--gantt", default="", help="comma list of task:rule:seed; empty = seed 0 of each")
    ap.add_argument("--no-gantt", action="store_true")
    a = ap.parse_args()

    runs = load(a.dirs)
    if not runs:
        print("no runs found")
        return 1
    outdir = Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    rows = [row(r) for r in runs]
    with open(outdir / "runs.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    table = summarize(runs)
    (outdir / "summary.md").write_text(table + "\n")
    print(table)

    if not a.no_gantt:
        if a.gantt:
            want = {tuple(x.split(":")) for x in a.gantt.split(",")}
            sel = [r for r in runs if (r["task"], r["rule"], str(r["seed"])) in want]
        else:
            sel = [r for r in runs if r["seed"] == 0]
        for r in sel:
            d = r.get("dispatcher", {})
            ref = f"{d.get('progress_ref', 'locked')}-unlock-{d.get('unlock', 'none')}"
            p = outdir / f"gantt_{r['task']}__{r['rule']}__{ref}__s{r['seed']}.png"
            try:
                gantt(r, p)
            except Exception as exc:  # plotting must not kill the report
                print(f"gantt failed for {p.name}: {exc}")
        print(f"wrote {len(sel)} gantt charts to {outdir}")
    print(f"wrote {outdir / 'runs.csv'} and {outdir / 'summary.md'} ({len(runs)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
