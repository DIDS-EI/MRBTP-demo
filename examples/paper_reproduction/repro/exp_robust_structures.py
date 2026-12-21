"""exp_robust_structures.py —— 论文新增实验：任务依赖结构 × 队伍规模的鲁棒性。

============================== 与 Figure 4(a) 的关系 ==============================
本实验**完全复用** ``repro/`` 的忠实链路，不引入新的执行器或失败语义：

  - 规划：``repro.btp_adapter.plan`` → ``core/btp`` 的论文 Alg.2 口径；
  - 执行：``repro/legacy_runtime`` 的真实 ``BTML → py_trees BehaviorTree →
    bind_bt → env.step() → bt.tick()``，``SymbolicAction.update()`` 的
    ``is_fail``（动作完成时以概率 FP 令该机器人本 trial 永久退出）；
  - 统计：每个格子规划一次、三条 FP 曲线各 ``--trials`` 次 rollout，
    ``max_steps=50``、``max_time=20``、``atom_is=False``，与
    ``exp_fig4.py::_cell`` / ``::_worker_a`` 逐字节一致；
  - 横轴：论文归一化同质性 ``α=(p·n−1)/(n−1)``，p 档位沿用
    ``exp_fig4.P_LIST``（4R: 4 档、8R: 8 档），12R 扩展为 p=i/12。
  - 性能：老循环里失败 trial 会一直 tick 到 ``max_steps=50``；本脚本的
    ``run_trial`` 直接复用同一个 ``SymbolicEnv.step()``，只在外层加「状态连续
    8 步不变即卡死」的早停。``--verify`` 会与 ``PyTreeRuntime.run`` 逐 trial
    对照（12 组配置 PASS）；不修改 ``legacy_runtime``，成功判定完全一致。

**锚点校验**：Domain B（room/package）就是 Figure 4(a) 的原 warehouse 域
（4 rooms、镜像目标、8 个动作类、duration 2/3）。因此 4/8 robots 的 SR 应当
与 ``results/figure4/fig4a_repro.csv`` 的 500-trial clean-room 重跑值逐点相等；脚本会把
最大绝对差写进 ``robust_structures_repro.md``，非 0 即视为链路被改坏。

============================== 三个依赖结构 ==============================
沿用 ``exp_robustness_v1_all.py`` 的三档「依赖深度 × 依赖宽度」，但改为在忠实
链路上重跑；结构复杂度沿 A→B→C 递增（依赖更深、动作类更多）：

  flat            depth 1 / width 5  ——  5 个互不依赖的一步动作（5 类）
  room/package    depth 2 / width 4  ——  4 组「开门 → 搬运」（8 类，原 warehouse 域）
  pipeline        depth 5 / width 3  ——  3 条各 5 步的串行工序链（15 类）

 Domain | depth | width | 动作类数 | 结构
 -------|-------|-------|---------|--------------------------
 A      | 1     | 5     | 5       | 5 条独立一步链
 B      | 2     | 4     | 8       | 4 组镜像的 2 步链（论文原域）
 C      | 5     | 3     | 15      | 3 条 5 步串行链

所有新增动作 ``duration=2``（与 ``OpenRoom`` 一致；Room/package 的
``MovePackage`` 按老版本为 3，这是原域自带、与 Figure 4(a) 对齐所必需的）。

**口径说明**：统一的 ``is_fail`` 语义（机器人在动作完成时以概率 FP 永久退出）
使得 SR 由「每类动作是否有存活的持有者」主导；因此结构效应来自依赖链更长
**且**关键动作类更多，论文中应表述为「任务结构复杂度」而非孤立的依赖深度。

============================== 输出 ==============================
``results/robustness/robust_structures_repro.{csv,md}``、``results/robustness/exp_robust_structures.{pdf,png}``。

运行：
    cd /path/to/mrbtp-demo
    ./.venv/bin/python examples/paper_reproduction/repro/exp_robust_structures.py --trials 500
    ./.venv/bin/python examples/paper_reproduction/repro/exp_robust_structures.py --quick
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

_HERE = Path(__file__).resolve()
sys.path.insert(0, str(_HERE.parents[3]))   # 仓库根（顶层 core 包 / core.btp）
sys.path.insert(0, str(_HERE.parents[1]))   # paper_reproduction（repro 包）

from repro.core import Action                                       # noqa: E402
from repro.domains import (assign_actions, build_warehouse,          # noqa: E402
                           normalized_alpha)
from repro.legacy_runtime import build_runtime                       # noqa: E402
from repro.report import result_path, write_csv, write_md                       # noqa: E402

# mathtext 的 bold fallback 警告与输出无关，静音
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

FPS = [0.1, 0.3, 0.5]
MAX_STEPS = 50          # 老版本 key_room_ball_comp_robustness.py:128
MAX_TIME = 20           # exp_fig4._cell 的规划时限
P_LIST = {
    4: [0.25, 0.5, 0.75, 1.0],
    8: [i / 8 for i in range(1, 9)],
    12: [i / 12 for i in range(1, 13)],
}
ROBOT_GROUPS = (4, 8, 12)
DOMAINS = [
    ("flat", 1, 5),
    ("room_package", 2, 4),
    ("pipeline", 5, 3),
]
DOMAIN_LABELS = {
    "flat": "Structure A  ·  flat",
    "room_package": "Structure B  ·  room / package",
    "pipeline": "Structure C  ·  pipeline",
}


# ============================ 域构造 ============================ #

def build_flat(num_cls: int = 5):
    """depth 1 / width 5：5 个互不依赖的一步动作，纯并行、零依赖。"""
    pool, start, goal = [], set(), set()
    for i in range(num_cls):
        start.add(f"IsClose(room-{i})")
        goal.add(f"IsOpen(room-{i})")
        pool.append(Action(
            name=f"OpenRoom_{i}(agent)",
            pre=frozenset({f"IsClose(room-{i})"}),
            add=frozenset({f"IsOpen(room-{i})"}),
            del_set=frozenset({f"IsClose(room-{i})"}),
            duration=2,
        ))
    return pool, frozenset(start), frozenset(goal)


def build_pipeline(num_chains: int = 3, num_stages: int = 5):
    """depth 5 / width 3：3 条各 5 步的串行工序链（15 个动作类）。"""
    pool, start, goal = [], set(), set()
    for k in range(num_chains):
        start.add(f"AtStage(item-{k},s0)")
        goal.add(f"AtStage(item-{k},s{num_stages})")
        for s in range(num_stages):
            pool.append(Action(
                name=f"Process_{k}_{s}(agent)",
                pre=frozenset({f"AtStage(item-{k},s{s})"}),
                add=frozenset({f"AtStage(item-{k},s{s + 1})"}),
                del_set=frozenset({f"AtStage(item-{k},s{s})"}),
                duration=2,
            ))
    return pool, frozenset(start), frozenset(goal)


BUILDERS = {"flat": build_flat, "pipeline": build_pipeline}


def make_cell(domain: str, n: int, p: float, seed: int):
    """一个格子：与 ``exp_fig4._cell`` 逐字节一致的动作分配随机流 + 真实规划。"""
    rng = random.Random(seed * 10000 + n * 100 + int(p * 1000))
    if domain == "room_package":
        # 原 warehouse 域：锚点，必须与 Figure 4(a) 使用同一个构造函数
        action_lists, start, goal = build_warehouse(
            num_agent=n, alpha=p, shuffle_goal=False, rng=rng)
    else:
        pool, start, goal = BUILDERS[domain]()
        action_lists = assign_actions(pool, n, p, rng)
    return build_runtime(action_lists, start, goal,
                         cost_aware=False, atom_is=False, max_time=MAX_TIME)


# 动作 duration 最大为 3；连续这么多步 env.state 都不变，说明没有任何动作会
# 再完成（完成必然改 state，或令 agent 永久退出），后续 tick 是纯浪费。
STALL_LIMIT = 8


def run_trial(rt, *, seed: int, fp: float, max_steps: int = MAX_STEPS) -> bool:
    """``PyTreeRuntime.run`` 的逐 trial 等价实现，仅加「卡死早停」。

    执行链路完全不变：同一个 ``SymbolicEnv.step()`` → 真实 py_trees ``bt.tick()``、
    同一个 ``is_fail`` 失败注入、同一个 ``env.rng`` 随机流、同一个 goal 判定。
    老循环里失败 trial 会一路 tick 到 ``max_steps=50``；在确定性符号执行下，
    若状态连续 ``STALL_LIMIT`` 步不变，后续状态也不可能再变化，因此提前退出
    不会改变成功判定。``--verify`` 会把本函数与 ``rt.run()`` 逐 trial 对照。
    """
    env = rt.env
    env.reset()
    env.use_atom_subtask_chain = False
    env.use_comp_subtask_chain = False
    env.action_fail_p = fp
    env.rng = random.Random(seed)

    done = False
    steps = 0
    last = frozenset(env.state)
    stall = 0
    while not done and steps < max_steps:
        obs, done, _, _, _one_step, _ = env.step()
        steps += 1
        if rt.goal <= obs:
            return True
        cur = frozenset(env.state)
        if cur == last:
            stall += 1
            if stall >= STALL_LIMIT:
                return False
        else:
            last = cur
            stall = 0
    return False


def verify_equivalence(seeds: int = 12) -> bool:
    """逐 trial 对照 ``run_trial`` 与 ``rt.run``，并报告加速比；不等价则退出。"""
    cases = [
        ("flat", 12, P_LIST[12][0]), ("flat", 4, 0.25),
        ("room_package", 12, P_LIST[12][0]), ("room_package", 8, 0.5),
        ("pipeline", 12, P_LIST[12][0]), ("pipeline", 4, 0.25),
    ]
    ok = True
    for domain, n, p in cases:
        rt = make_cell(domain, n, p, 0)
        for fp in (0.1, 0.5):
            t0 = time.perf_counter()
            ref = [bool(rt.run(max_steps=MAX_STEPS, seed=k, fp=fp,
                               atom_is=False, comp_is=False).success)
                   for k in range(seeds)]
            t_ref = time.perf_counter() - t0
            t0 = time.perf_counter()
            got = [run_trial(rt, seed=k, fp=fp) for k in range(seeds)]
            t_got = time.perf_counter() - t0
            same = ref == got
            ok &= same
            print(f"{'OK ' if same else 'BAD'} {domain:<13} n={n:>2} "
                  f"p={p:.3f} FP={fp}: {sum(ref)}/{seeds} vs {sum(got)}/{seeds} "
                  f"success, {t_ref:.2f}s -> {t_got:.2f}s "
                  f"({t_ref / max(t_got, 1e-6):.1f}x)", flush=True)
    return ok


def _worker(job):
    """子进程：一个 (domain, n, p) 格子，规划一次 + 三条 FP 各 trials 次真实 tick。"""
    domain, n, p, seed, trials = job
    rt = make_cell(domain, n, p, seed)
    out = []
    for fp in FPS:
        oks = [int(run_trial(rt, seed=seed * 100000 + t, fp=fp))
               for t in range(trials)]
        out.append((domain, n, p, fp, 100.0 * mean(oks)))
    return out


def run_experiment(trials: int, seed: int, domains, workers: int):
    jobs = [(d, n, p, seed, trials)
            for d in domains for n in ROBOT_GROUPS for p in P_LIST[n]]
    # 失败 trial 会跑满 50 步，耗时：flat > room/package > pipeline，且 n 越大、
    # α 越小越慢。把慢格子先提交，避免 ProcessPoolExecutor 收尾时被个别慢 job 拖住。
    cost = {"flat": 3, "room_package": 2, "pipeline": 1}
    jobs.sort(key=lambda j: (-cost[j[0]], -j[1], j[2]))
    workers = min(workers, len(jobs), os.cpu_count() or 1)
    print(f"共 {len(jobs)} 格，{workers} 个进程", file=sys.stderr, flush=True)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for out in ex.map(_worker, jobs):
            for domain, n, p, fp, sr in out:
                rows.append({
                    "domain": domain,
                    "depth": dict((d, k) for d, k, _ in DOMAINS)[domain],
                    "width": dict((d, w) for d, _, w in DOMAINS)[domain],
                    "n_robots": n,
                    "homogeneity_probability": round(p, 4),
                    "alpha": round(normalized_alpha(p, n), 3),
                    "FP": fp,
                    "SR_percent": round(sr, 2),
                    "n_trials": trials,
                })
                print(f"{domain:<13} n={n:>2} p={p:.3f} FP={fp}: SR={sr:.1f}%",
                      file=sys.stderr, flush=True)
    return rows


# ============================ 锚点校验 ============================ #

def anchor_check(rows, trials: int):
    """Domain B 的 4/8 robots 必须与 Figure 4(a) 的 500-trial 重跑值逐点相等。

    Returns: (status, max_abs_diff, n_compared)
    """
    path = result_path("fig4a_repro.csv")
    if trials != 500:
        return "skipped (--trials != 500)", None, 0
    if not path.exists():
        return "no reference: fig4a_repro.csv missing", None, 0
    ref = {}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if int(r["n_trials"]) != 500:
                continue
            key = (int(r["n_robots"]),
                   round(float(r["homogeneity_probability"]), 3),
                   float(r["FP"]))
            ref[key] = float(r["SR_percent"])
    diffs = []
    for r in rows:
        if r["domain"] != "room_package" or r["n_robots"] not in (4, 8):
            continue
        key = (r["n_robots"],
               round(float(r["homogeneity_probability"]), 3),
               float(r["FP"]))
        if key in ref:
            diffs.append(abs(r["SR_percent"] - ref[key]))
    if not diffs:
        return "no comparable cells", None, 0
    worst = max(diffs)
    status = "PASS (bit-exact)" if worst == 0.0 else f"FAIL (max |Δ|={worst:.2f} pp)"
    return status, worst, len(diffs)


# ============================ 汇总 ============================ #

def delta_sr(rows, fp: float):
    """ΔSR = SR(α=1) − SR(α=0)：冗余备份带来的净收益（百分点）。"""
    out = {}
    for domain, _d, _w in DOMAINS:
        for n in ROBOT_GROUPS:
            pts = {r["alpha"]: r["SR_percent"] for r in rows
                   if r["domain"] == domain and r["n_robots"] == n
                   and r["FP"] == fp}
            if 0.0 in pts and 1.0 in pts:
                out[(domain, n)] = round(pts[1.0] - pts[0.0], 2)
    return out


def alpha_star(rows, domain: str, n: int, fp: float, target: float = 50.0):
    """达到 target% SR 所需的最小 α（相邻点线性插值）；None = 全区间都达不到。

    相比 ΔSR，该指标不受「深链在高 FP 下 SR 上限本身很低」的地板效应影响，
    直接刻画「这个任务结构需要多少冗余才够用」。
    """
    pts = sorted((r["alpha"], r["SR_percent"]) for r in rows
                 if r["domain"] == domain and r["n_robots"] == n
                 and r["FP"] == fp)
    if not pts:
        return None
    if pts[0][1] >= target:
        return 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if y0 < target <= y1 and y1 > y0:
            return x0 + (target - y0) * (x1 - x0) / (y1 - y0)
    return None


def write_report(rows, trials, anchor):
    status, worst, n_cmp = anchor
    notes = [
        f"每格规划一次 + 三条 FP 曲线各 {trials} 次真实 py_trees tick rollout；"
        "失败语义为老版本 is_fail（机器人在本 trial 永久退出）；max_steps=50。",
        "执行循环加了「状态连续 8 步不变即卡死」早停，已用 --verify 与 "
        "PyTreeRuntime.run 逐 trial 对照一致（不改变成功判定，仅省去无效 tick）。",
        "三个域结构复杂度递增：flat (depth 1 / width 5, 5 动作类)、"
        "room/package (depth 2 / width 4, 8 类，即 Figure 4(a) 原域)、"
        "pipeline (depth 5 / width 3, 15 类)。",
        f"锚点校验（Domain B, 4/8 robots vs fig4a_repro.csv）：**{status}**，"
        f"比对 {n_cmp} 格" + (f"，最大绝对差 {worst:.2f} pp" if worst is not None else ""),
        "ΔSR = SR(α=1) − SR(α=0)，单位百分点；α 为论文归一化同质性。",
    ]
    lines = ["# 新增实验 · 任务依赖结构 × 队伍规模的鲁棒性（忠实链路 / 真实 py_trees tick）", ""]
    lines += [f"> {n}" for n in notes] + [""]

    for fp in FPS:
        d = delta_sr(rows, fp)
        lines += [f"## ΔSR · FP = {fp}", "",
                  "| Domain (depth / width) | 4 Robots | 8 Robots | 12 Robots |",
                  "| --- | --- | --- | --- |"]
        for domain, depth, width in DOMAINS:
            vals = [f"{d.get((domain, n), float('nan')):+.1f}" for n in ROBOT_GROUPS]
            lines.append(f"| {DOMAIN_LABELS[domain]} ({depth} / {width}) | "
                         + " | ".join(vals) + " |")
        lines.append("")

    lines += ["## α\\* · 达到 50% SR 所需的最小同质性（越小越容易靠少量冗余达标）", "",
              "| Domain (depth / width) | Robots | FP=0.1 | FP=0.3 | FP=0.5 |",
              "| --- | --- | --- | --- | --- |"]
    for domain, depth, width in DOMAINS:
        for n in ROBOT_GROUPS:
            vals = []
            for fp in FPS:
                a = alpha_star(rows, domain, n, fp)
                vals.append(">1" if a is None else f"{a:.2f}")
            lines.append(f"| {DOMAIN_LABELS[domain]} ({depth} / {width}) | {n} | "
                         + " | ".join(vals) + " |")
    lines.append("")

    lines += ["## 端点 SR (%)", "",
              "| Domain | Robots | FP | SR(α=0) | SR(α=1) |",
              "| --- | --- | --- | --- | --- |"]
    for domain, _d, _w in DOMAINS:
        for n in ROBOT_GROUPS:
            for fp in FPS:
                pts = {r["alpha"]: r["SR_percent"] for r in rows
                       if r["domain"] == domain and r["n_robots"] == n
                       and r["FP"] == fp}
                if 0.0 in pts and 1.0 in pts:
                    lines.append(f"| {domain} | {n} | {fp} | {pts[0.0]:.1f} | "
                                 f"{pts[1.0]:.1f} |")
    lines.append("")
    out = result_path("robust_structures_repro.md")
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


# ============================ 绘图 ============================ #

def plot_grid(rows, trials: int):
    """3 域 × 3 队伍规模的 SR vs α 网格，版式对齐论文 exp-robust-combined.pdf。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "DejaVu Serif"],
        "font.weight": "bold",
        "axes.labelweight": "bold",
        "axes.titleweight": "bold",
        "axes.linewidth": 1.2,
        "axes.edgecolor": "#333333",
        "axes.grid": True,
        "grid.color": "#d9d9d9",
        "grid.linewidth": 0.8,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    })
    colors = {0.1: "#1f77b4", 0.3: "#ff7f0e", 0.5: "#2ca02c"}
    markers = {0.1: "o", 0.3: "s", 0.5: "^"}

    fig, axes = plt.subplots(3, 3, figsize=(15.6, 11.4))
    for i, (domain, depth, width) in enumerate(DOMAINS):
        for j, n in enumerate(ROBOT_GROUPS):
            ax = axes[i][j]
            for fp in FPS:
                pts = sorted((r["alpha"], r["SR_percent"]) for r in rows
                             if r["domain"] == domain and r["n_robots"] == n
                             and r["FP"] == fp)
                if not pts:
                    continue
                ax.plot([x for x, _ in pts], [y for _, y in pts],
                        color=colors[fp], marker=markers[fp], markersize=7,
                        linewidth=2.2, markeredgewidth=0, zorder=3)
            ax.set_xlim(-0.03, 1.03)
            ax.set_ylim(-3, 103)
            ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
            ax.set_xticklabels(["0", "0.25", "0.5", "0.75", "1"])
            ax.set_yticks([0, 20, 40, 60, 80, 100])
            ax.tick_params(axis="both", labelsize=18)
            ax.set_axisbelow(True)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
            ax.set_title(f"{n} Robots", fontsize=20, pad=4)
            if j == 0:
                ax.set_ylabel("Success Rate (%)", fontsize=19, labelpad=5)
            if i == 2:
                ax.set_xlabel(r"Homogeneity $\alpha$", fontsize=19, labelpad=4)

    handles = [Line2D([0], [0], color=colors[fp], marker=markers[fp],
                      markersize=7, linewidth=2.2, markeredgewidth=0,
                      label=f"FP = {fp}") for fp in FPS]
    leg = fig.legend(handles=handles, loc="upper center",
                     bbox_to_anchor=(0.5, 0.995), ncol=3, frameon=True,
                     fancybox=False, edgecolor="#999999", framealpha=1.0,
                     fontsize=20, handlelength=2.4, columnspacing=2.6,
                     borderpad=0.5)
    leg.get_frame().set_linewidth(1.1)

    fig.subplots_adjust(left=0.072, right=0.988, top=0.815, bottom=0.075,
                        hspace=0.70, wspace=0.25)
    for i, (domain, depth, width) in enumerate(DOMAINS):
        row = axes[i]
        x_center = (row[0].get_position().x0 + row[-1].get_position().x1) / 2
        y_top = row[0].get_position().y1
        fig.text(x_center, y_top + 0.052,
                 f"{DOMAIN_LABELS[domain]}      (depth {depth} / width {width})",
                 fontsize=19, fontweight="bold", va="bottom", ha="center")

    pdf = result_path("exp_robust_structures.pdf")
    png = result_path("exp_robust_structures.png")
    fig.savefig(pdf)
    fig.savefig(png, dpi=200)
    plt.close(fig)
    return pdf, png


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=500, help="每格 trial 数（论文 500）")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--quick", action="store_true", help="冒烟：每格 50 trials")
    ap.add_argument("--domains", type=str, default="",
                    help="只跑指定域，逗号分隔（调试用）")
    ap.add_argument("--no-plot", action="store_true")
    ap.add_argument("--workers", type=int, default=16, help="并行进程数")
    ap.add_argument("--verify", action="store_true",
                    help="逐 trial 校验卡死早停与 PyTreeRuntime.run 等价后退出")
    args = ap.parse_args()

    if args.verify:
        good = verify_equivalence()
        print("VERIFY:", "PASS" if good else "FAIL", flush=True)
        return 0 if good else 1

    trials = 50 if args.quick else args.trials
    domains = ([s.strip() for s in args.domains.split(",") if s.strip()]
               if args.domains else [d for d, _, _ in DOMAINS])
    unknown = [d for d in domains if d not in BUILDERS and d != "room_package"]
    if unknown:
        sys.exit(f"未知域: {unknown}")

    rows = run_experiment(trials, args.seed, domains, args.workers)
    write_csv("robust_structures_repro.csv", rows,
              ["domain", "depth", "width", "n_robots",
               "homogeneity_probability", "alpha", "FP",
               "SR_percent", "n_trials"])

    anchor = anchor_check(rows, trials)
    print(f"\n锚点校验: {anchor[0]}", file=sys.stderr, flush=True)
    md = write_report(rows, trials, anchor)
    if not args.no_plot and len(domains) == len(DOMAINS):
        pdf, png = plot_grid(rows, trials)
        print(f"图: {pdf} / {png}", file=sys.stderr, flush=True)
    print(f"数据: {result_path('robust_structures_repro.csv')} / {md}",
          file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
