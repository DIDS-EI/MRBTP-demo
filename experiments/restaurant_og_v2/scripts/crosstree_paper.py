"""Paper-ready tables and figures from the closed-loop CrossTree runs.

    python3 scripts/crosstree_paper.py --dirs outputs/crosstree/batch_l1 \
        --variant-dirs outputs/crosstree/batch_l1_running outputs/crosstree/batch_l1_running_guard

Writes into ``--outdir`` (default ``outputs/crosstree/paper``):

  tab_physical_rules.tex     rule x task table (success, makespan, ratio vs serial, RoA ticks)
  tab_physical_diag.tex      progress_ref / unlock diagnostic table
  fig_physical_ratios.pdf    ECDF of per-instance makespan ratios against serial execution
  fig_physical_gantt.pdf     sigma^Psi_rho timelines on the three tasks (seed 0)
  summary.md, runs.csv       the numbers behind both tables

Statistics follow the protocol of the article: paired per-seed comparisons on the same
instance and randomization, geometric-mean ratios with 95% paired bootstrap intervals
(10000 resamples), two-sided Wilcoxon signed-rank tests on the non-tied pairs, and Wilson
intervals for success rates.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
for p in (str(PROJECT), str(ROOT), str(Path(__file__).resolve().parent)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)


def pick_python():
    for c in (os.environ.get("CROSSTREE_PYTHON"), sys.executable,
              str(Path.home() / ".workbuddy/binaries/python/envs/mujoco/bin/python")):
        if c and subprocess.run([c, "-c", "import matplotlib, scipy"], capture_output=True).returncode == 0:
            return c
    return sys.executable


try:
    from crosstree.dispatch import RULES  # noqa: E402
    from crosstree.runner import TASK_IDS  # noqa: E402
    import crosstree_report as rep  # noqa: E402
except ImportError:
    _py = pick_python()
    if _py != sys.executable:
        os.execv(_py, [_py, str(Path(__file__).resolve()), *sys.argv[1:]])
    raise

import numpy as np  # noqa: E402
from scipy.stats import wilcoxon  # noqa: E402

PAPER_LABEL = {
    "serial": r"$\sigma_\rho$ (serial)",
    "psi_action_candidates": r"$\sigma^{\Psi}_\rho$ (default selector)",
    "pred_progress": r"$\sigma^{\Psi}_\rho$ (branch selector)",
    "noprogress_action_candidates": "No-progress ablation",
    "pred_noprogress": "No-progress ablation (branch selector)",
    "chain_protection": "Chain protection",
    "leader_only": "Leader-only (no protection)",
    "gate_rank": "Local-rank + gate",
    "bt_gate": "BT + gate",
    "bt_gate_is": "BT + gate + pred",
}
TASK_LABEL = {"og_fetch_go2": "Fetch/Go2", "franka_protect": "Protect (Ex.~1)",
              "franka_carried": "Carried (Ex.~2)"}
RULE_ORDER = [r for r in ("serial", "psi_action_candidates", "pred_progress",
                          "noprogress_action_candidates", "pred_noprogress", "chain_protection",
                          "leader_only", "gate_rank", "bt_gate", "bt_gate_is") if r in RULES]
# Rows of the main table. Rules in the same tuple are reported as one row when their runs
# coincide on a task (checked per task; a mismatch is printed as a warning).
ROW_GROUPS = [("serial",), ("psi_action_candidates",), ("pred_progress",),
              ("noprogress_action_candidates",), ("pred_noprogress",), ("chain_protection",),
              ("leader_only", "gate_rank", "bt_gate"), ("bt_gate_is",)]
GROUP_LABEL = {("leader_only", "gate_rank", "bt_gate"): "Leader-only / Local-rank / BT + gate"}
SHORT_LABEL = {"leader_only": "Leader-only", "gate_rank": "Local-rank", "bt_gate": "BT + gate"}


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def paired_stats(ratios, seed=0, n_boot=10000):
    """Geometric-mean ratio, 95% paired bootstrap CI, W/E/L and Wilcoxon p on non-ties."""
    r = np.asarray(ratios, dtype=float)
    n = len(r)
    if n == 0:
        return dict(n=0, geo=None, lo=None, hi=None, w=0, e=0, l=0, p=None)
    log = np.log(r)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    boots = np.exp(log[idx].mean(axis=1))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    w, e, l = int((r < 1 - 1e-9).sum()), int((np.abs(r - 1) <= 1e-9).sum()), int((r > 1 + 1e-9).sum())
    nz = log[np.abs(log) > 1e-9]
    p = float(wilcoxon(nz).pvalue) if len(nz) >= 5 else None
    return dict(n=n, geo=float(np.exp(log.mean())), lo=float(lo), hi=float(hi), w=w, e=e, l=l, p=p)


def index_runs(runs):
    out = {}
    for r in runs:
        d = r.get("dispatcher", {})
        variant = (d.get("progress_ref", "locked"), d.get("unlock", "none"))
        out[(r["task"], r["rule"], r["seed"], variant)] = r
    return out


def collect(runs, variant=("locked", "none")):
    by = defaultdict(dict)  # (task, rule) -> seed -> run
    for r in runs:
        d = r.get("dispatcher", {})
        v = (d.get("progress_ref", "locked"), d.get("unlock", "none"))
        if v != variant:
            continue
        by[(r["task"], r["rule"])][r["seed"]] = r
    return by


def cell(by, task, rule):
    rs = by.get((task, rule), {})
    n = len(rs)
    ok = [r for r in rs.values() if r["success"]]
    ms = [r["makespan_s"] for r in ok]
    serial = by.get((task, "serial"), {})
    ratios = [r["makespan_s"] / serial[s]["makespan_s"]
              for s, r in rs.items() if r["success"] and serial.get(s, {}).get("success")]
    st = paired_stats(ratios)
    lo, hi = wilson(len(ok), n)
    return dict(n=n, succ=len(ok), wilson=(lo, hi), med=median(ms) if ms else None, stats=st,
                roa=sum(r["roa_violation_ticks"] for r in rs.values()),
                pre=sum(r["commit_pre_violations"] for r in rs.values()),
                mm=sum(r["mismatch_literals"] for r in rs.values()),
                sf=sum(len(r.get("skill_failures") or []) for r in rs.values()),
                par=float(np.mean([r["max_parallel"] for r in rs.values()])) if rs else None)


def signature(c):
    st = c["stats"]
    return (c["n"], c["succ"], c["med"], c["roa"], c["mm"], c["sf"], c["pre"],
            st["w"], st["e"], st["l"], None if st["geo"] is None else round(st["geo"], 6))


def tex_rules(by, tasks):
    head = ["\\begin{table*}[t]", "\\centering",
            "\\caption{Closed-loop MuJoCo runs, 20 randomization seeds per cell. Succ.: successes/attempts "
            "with 95\\% Wilson interval; Time: median makespan over successes (s); Ratio: geometric-mean "
            "makespan ratio against $\\sigma_\\rho$ on the paired seeds with 95\\% bootstrap interval; "
            "W/E/L: faster/equal/slower pairs; RoA: ticks with the state outside $R_\\Phi$. "
            "Wilcoxon $p<10^{-2}$ unless marked $\\dagger$ ($p>0.05$) or $\\ddagger$ (too few non-tied pairs). "
            "Rules whose runs coincide on a task are reported as one row.}",
            "\\label{tab:physical_rules}", "\\footnotesize", "\\setlength{\\tabcolsep}{4pt}",
            "\\begin{tabular}{llccccc}", "\\toprule",
            "Task & Rule & Succ. & Time & Ratio vs $\\sigma_\\rho$ & W/E/L & RoA \\\\", "\\midrule"]
    body, merges = [], []
    for task in tasks:
        first = True
        for group in ROW_GROUPS:
            cells = [(rule, cell(by, task, rule)) for rule in group]
            cells = [(rule, c) for rule, c in cells if c["n"]]
            if not cells:
                continue
            # split the group into blocks of rules whose runs coincide on this task
            blocks: dict = {}
            for rule, c in cells:
                blocks.setdefault(signature(c), []).append((rule, c))
            for entries in blocks.values():
                rule, c = entries[0]
                st = c["stats"]
                if len(entries) > 1:
                    merges.append(f"{task}: " + " = ".join(r for r, _ in entries))
                    label = " / ".join(SHORT_LABEL.get(r, PAPER_LABEL.get(r, r)) for r, _ in entries)
                else:
                    label = PAPER_LABEL.get(rule, rule)
                succ = f"{c['succ']}/{c['n']} ({100 * c['wilson'][0]:.0f}--{100 * c['wilson'][1]:.0f}\\%)"
                time = "--" if c["med"] is None else f"{c['med']:.1f}"
                if rule == "serial" or st["geo"] is None:
                    ratio = "--"
                else:
                    mark = ""
                    if st["p"] is None:
                        mark = r"$\ddagger$"
                    elif st["p"] > 0.05:
                        mark = r"$\dagger$"
                    ratio = f"{st['geo']:.2f} [{st['lo']:.2f},{st['hi']:.2f}]{mark}"
                wel = f"{st['w']}/{st['e']}/{st['l']}" if st["n"] else "--"
                body.append(f"{TASK_LABEL.get(task, task) if first else ''} & {label} & "
                            f"{succ} & {time} & {ratio} & {wel} & {c['roa']} \\\\")
                first = False
        body.append("\\midrule")
    body = body[:-1]
    if merges:
        print("merged rows (identical runs):", *merges, sep="\n  ")
    return "\n".join(head + body + ["\\bottomrule", "\\end{tabular}", "\\end{table*}"]) + "\n"


def tex_diag(by_variant, tasks, n_seeds):
    head = ["\\begin{table*}[t]", "\\centering",
            "\\caption{Diagnostic variants of the follower progress test (Section~\\ref{sec:concurrent}), "
            f"{n_seeds} paired seeds per cell, default selector. \\emph{{locked}}: the test is measured against "
            "the next chain step already re-locked on the predicted state (the scheduler of the article); "
            "\\emph{running}: against the leader action in flight; \\emph{unlock=guard}: a lock whose guard "
            "no longer holds on the predicted state is released and the leader re-chosen. Only the first row "
            "carries the guarantee of Theorem~\\ref{thm:concurrent}.}",
            "\\label{tab:physical_diag}", "\\footnotesize", "\\setlength{\\tabcolsep}{4pt}",
            "\\begin{tabular}{llccccc}", "\\toprule",
            "Task & Variant & Succ. & Time & Ratio vs $\\sigma_\\rho$ & W/E/L & RoA \\\\", "\\midrule"]
    body = []
    for task in tasks:
        first = True
        for variant, rs_by in by_variant:
            for rule in ("psi_action_candidates",):
                c = cell(rs_by, task, rule)
                if c["n"] == 0:
                    continue
                st = c["stats"]
                ratio = "--" if st["geo"] is None else f"{st['geo']:.2f} [{st['lo']:.2f},{st['hi']:.2f}]"
                med = "--" if c["med"] is None else f"{c['med']:.1f}"
                body.append(f"{TASK_LABEL.get(task, task) if first else ''} & "
                            f"{variant} & {c['succ']}/{c['n']} & {med} & {ratio} & "
                            f"{st['w']}/{st['e']}/{st['l']} & {c['roa']} \\\\")
                first = False
        body.append("\\midrule")
    body = body[:-1]
    return "\n".join(head + body + ["\\bottomrule", "\\end{tabular}", "\\end{table*}"]) + "\n"


def fig_ratios(by, tasks, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, len(tasks), figsize=(3.4 * len(tasks), 2.6), sharey=True)
    if len(tasks) == 1:
        axes = [axes]
    for ax, task in zip(axes, tasks):
        serial = by.get((task, "serial"), {})
        for rule, color, ls in (("psi_action_candidates", "#c0392b", "-"),
                                ("bt_gate_is", "#2e86c1", "--")):
            rs = by.get((task, rule), {})
            ratios = sorted(r["makespan_s"] / serial[s]["makespan_s"]
                            for s, r in rs.items() if r["success"] and serial.get(s, {}).get("success"))
            if not ratios:
                continue
            y = np.arange(1, len(ratios) + 1) / len(ratios)
            ax.step(ratios, y, where="post", color=color, linestyle=ls,
                    label=f"{PAPER_LABEL[rule]} (n={len(ratios)})")
        ax.axvline(1.0, color="grey", linewidth=0.8, linestyle=":")
        ax.set_title(TASK_LABEL.get(task, task), fontsize=9)
        ax.set_xlabel("makespan ratio vs serial")
        ax.set_xlim(0.4, 1.6)
        ax.set_xticks([0.6, 0.8, 1.0, 1.2, 1.4])
        ax.tick_params(axis="both", labelsize=7)
    axes[0].set_ylabel("empirical CDF")
    axes[0].legend(fontsize=6, loc="lower right")
    fig.tight_layout(w_pad=1.2)
    fig.savefig(path)
    fig.savefig(Path(path).with_suffix(".png"), dpi=150)
    plt.close(fig)


def fig_gantt(runs, tasks, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    sel = {}
    for r in runs:
        d = r.get("dispatcher", {})
        if (r["rule"] == "psi_action_candidates" and r["seed"] == 0
                and (d.get("progress_ref", "locked"), d.get("unlock", "none")) == ("locked", "none")
                and r["task"] in tasks):
            sel[r["task"]] = r
    fig, axes = plt.subplots(len(sel), 1, figsize=(7.0, 1.5 * len(sel) + 0.6), squeeze=False)
    for ax, (task, r) in zip(axes[:, 0], sorted(sel.items(), key=lambda kv: tasks.index(kv[0]))):
        robots = r.get("robots") or sorted({t["robot"] for t in r["timeline"]})
        for t in r["timeline"]:
            if t["robot"] == "*" or t.get("start") is None:
                continue
            end = t.get("end") if t.get("end") is not None else r["sim_time_s"]
            y = robots.index(t["robot"])
            ax.barh(y, end - t["start"], left=t["start"], height=0.55,
                    color="#c0392b" if t.get("leader") else "#2e86c1",
                    edgecolor="black", linewidth=0.4)
            if end - t["start"] > 0.05 * max(r["sim_time_s"], 1e-6):
                ax.text(t["start"] + (end - t["start"]) / 2, y, t["action"].split("(")[0],
                        ha="center", va="center", fontsize=6, color="white")
        ax.set_yticks(range(len(robots)), robots, fontsize=7)
        ax.invert_yaxis()
        ax.set_xlim(0, max(r["sim_time_s"], 1e-6))
        ax.set_title(f"{TASK_LABEL.get(task, task)}: makespan "
                     f"{r['makespan_s']:.1f} s" if r.get("makespan_s") else f"{task}: {r['reason']}",
                     fontsize=8)
    axes[-1, 0].set_xlabel("simulated time (s)")
    fig.legend(handles=[Patch(color="#c0392b", label="leader"), Patch(color="#2e86c1", label="non-leader")],
               loc="upper right", fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(path)
    fig.savefig(Path(path).with_suffix(".png"), dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="+", default=[str(ROOT / "outputs" / "crosstree" / "batch_l1")])
    ap.add_argument("--variant-dirs", nargs="*", default=[])
    ap.add_argument("--outdir", default=str(ROOT / "outputs" / "crosstree" / "paper"))
    a = ap.parse_args()

    runs = rep.load(a.dirs)
    if not runs:
        print("no runs found")
        return 1
    outdir = Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    tasks = [t for t in TASK_IDS if any(r["task"] == t for r in runs)]
    by = collect(runs)

    rows = [rep.row(r) for r in runs]
    with open(outdir / "runs.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=rep.FIELDS)
        w.writeheader()
        w.writerows(rows)
    (outdir / "summary.md").write_text(rep.summarize(runs) + "\n")

    (outdir / "tab_physical_rules.tex").write_text(tex_rules(by, tasks))
    fig_ratios(by, tasks, outdir / "fig_physical_ratios.pdf")
    fig_gantt(runs, tasks, outdir / "fig_physical_gantt.pdf")

    if a.variant_dirs:
        variants, common = [], None
        for d in a.variant_dirs:
            vruns = rep.load([d])
            if not vruns:
                continue
            dd = vruns[0].get("dispatcher", {})
            v = (dd.get("progress_ref", "locked"), dd.get("unlock", "none"))
            seeds = {r["seed"] for r in vruns}
            common = seeds if common is None else (common & seeds)
            # the variant runs carry no serial baseline: pair them with the article's
            # default-variant runs on the seeds the variant directory contains
            base = {k: {s: r for s, r in rs.items() if s in seeds} for k, rs in by.items()}
            merged = dict(base)
            merged.update(collect(vruns, v))
            variants.append((f"{v[0]}, unlock={v[1]}", merged))
        if variants and common:
            variants.insert(0, ("locked, unlock=none (article)",
                                {k: {s: r for s, r in rs.items() if s in common} for k, rs in by.items()}))
            (outdir / "tab_physical_diag.tex").write_text(tex_diag(variants, tasks, len(common)))

    print(f"wrote {outdir}/tab_physical_rules.tex, fig_physical_ratios.pdf, fig_physical_gantt.pdf"
          + (", tab_physical_diag.tex" if a.variant_dirs else "")
          + f" ({len(runs)} runs, tasks={tasks})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
