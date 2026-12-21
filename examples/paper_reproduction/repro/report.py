"""report.py —— 复现结果落盘：CSV / Markdown / Figure 4 PNG。"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List, Sequence

RESULTS = Path(__file__).resolve().parents[1] / "results"

# 结果产物按「实验针对的内容」分目录存放（目录索引见 results/README.md）。
# 所有写入与跨文件读取都必须经由 result_path()，避免产物重新散落在根目录。
CATEGORY_PREFIXES = (
    ("figure4", ("fig4a", "fig4b", "figure4")),
    ("tables", ("table1", "table2", "table3", "table4")),
    ("robustness", ("robustness_", "exp_robust_grid", "exp_robust_structures",
                    "robust_structures")),
    ("efficiency", ("efficiency_", "exp_efficiency_structures")),
    ("illustrations", ("fig_alpha", "fig_task")),
)


def category(name: str) -> str:
    """返回文件名所属的主题子目录；汇总/索引等根目录文件返回空串。"""
    for sub, prefixes in CATEGORY_PREFIXES:
        if any(name.startswith(p) for p in prefixes):
            return sub
    return ""


def result_path(name: str) -> Path:
    """按主题把文件名解析成完整路径，并自动建好父目录。"""
    sub = category(name)
    path = (RESULTS / sub / name) if sub else (RESULTS / name)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ensure_results():
    RESULTS.mkdir(parents=True, exist_ok=True)
    return RESULTS


def write_csv(name: str, rows: Sequence[Dict], fieldnames: Sequence[str]):
    path = result_path(name)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(fieldnames))
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def write_md(name: str, title: str, headers: Sequence[str],
             rows: Sequence[Sequence], notes: Sequence[str] = ()):
    path = result_path(name)
    lines = [f"# {title}", ""]
    for n in notes:
        lines += [f"> {n}", ">"]
    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join("---" for _ in headers) + " |")
    for r in rows:
        lines.append("| " + " | ".join(str(c) for c in r) + " |")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def plot_figure4(fig4a, fig4b, repro_a, repro_b, out_name="figure4.png",
                 trials: int = 500):
    """复现论文 Figure 4 的 2×2 子图布局。

    (a) 上排：SR vs Homogeneity α，4 / 8 robots，三条 FP 曲线
    (b) 下排：Team Steps vs Homogeneity α，4 / 8 robots，两条 IS 曲线
    实线 = 论文归档 500-trial 原始结果（论文原图数据）；
    虚线 = 本次 clean-room 重跑结果。
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FormatStrFormatter

    from .domains import normalized_alpha

    fig, axes = plt.subplots(2, 2, figsize=(13, 9))
    fps = ["FP=0.1", "FP=0.3", "FP=0.5"]
    colors = ["#1f77b4", "#ff7f0e", "#2ca02c"]
    markers = ["o", "s", "^"]

    for col, block in enumerate(fig4a[:2]):
        ax = axes[0][col]
        n = 4 if col == 0 else 8
        xs = [normalized_alpha(float(r["homogeneity_probability"]), n) for r in block]
        for j, fp_key in enumerate(fps):
            ys = [float(r[fp_key]) for r in block]
            ax.plot(xs, ys, "-", color=colors[j], marker=markers[j],
                    label=f"{fp_key} · paper", linewidth=2, markersize=5)
            pts = repro_a.get((n, fp_key), [])
            if pts:
                ax.plot([p[0] for p in pts], [p[1] for p in pts], "--",
                        color=colors[j], marker=markers[j], markersize=4,
                        alpha=0.75, label=f"{fp_key} · repro")
        ax.set_title(f"(a) Robustness · {n} robots", fontsize=10)
        ax.set_xlabel("Homogeneity α")
        ax.set_ylabel("Success Rate (%)")
        ax.set_ylim(0, 105)
        ax.grid(alpha=0.3)
        tick = [0, 1 / 3, 2 / 3, 1] if n == 4 else [0, 2 / 7, 4 / 7, 6 / 7, 1]
        ax.set_xticks([round(t, 2) for t in tick])
        ax.xaxis.set_major_formatter(FormatStrFormatter("%.2f"))
        if col == 1:
            ax.legend(fontsize=6.5, ncol=2, loc="lower right")

    for col, block in enumerate(fig4b[:2]):
        ax = axes[1][col]
        n = 4 if col == 0 else 8
        xs = [normalized_alpha(float(r["homogeneity_probability"]), n) for r in block]
        for key, label, color in [
            ("use_subtask_chain=False", "IS disabled · paper", "#d62728"),
            ("use_subtask_chain=True", "IS enabled · paper", "#1f77b4"),
        ]:
            ys = [float(r[key]) for r in block]
            ax.plot(xs, ys, "-", color=color, marker="o", label=label,
                    linewidth=2, markersize=5)
        for key, label, color in [("disabled", "IS disabled · repro", "#d62728"),
                                  ("enabled", "IS enabled · repro", "#1f77b4")]:
            pts = repro_b.get((n, key), [])
            if pts:
                ax.plot([p[0] for p in pts], [p[1] for p in pts], "--",
                        color=color, marker="s", markersize=4, alpha=0.75,
                        label=label)
        ax.set_title(f"(b) Execution efficiency · {n} robots", fontsize=10)
        ax.set_xlabel("Homogeneity α")
        ax.set_ylabel("Team Steps")
        ax.grid(alpha=0.3)
        tick = [0, 1 / 3, 2 / 3, 1] if n == 4 else [0, 2 / 7, 4 / 7, 6 / 7, 1]
        ax.set_xticks([round(t, 2) for t in tick])
        ax.xaxis.set_major_formatter(FormatStrFormatter("%.2f"))
        if col == 1:
            ax.legend(fontsize=7, loc="upper left")

    fig.suptitle("Figure 4 · Success rate and team steps vs homogeneity "
                 f"({trials} trials per data point; solid = paper archive, dashed = repro)",
                 fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    path = result_path(out_name)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path
