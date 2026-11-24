"""Per-cell summary of a benchmark run (calibration tables).

    .venv/bin/python -m examples.mr_bench.report outputs/mr_bench/pilot_ofat20/ofat.jsonl \
        [--md out.md] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from .evaluate import RULES


def _q(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def _med(xs):
    xs = [x for x in xs if x is not None]
    return median(xs) if xs else None


def _rate(xs):
    xs = [bool(x) for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def summarize(rows: list[dict]) -> dict:
    built = [r for r in rows if "meta" in r]
    solv = [r for r in built if r["meta"]["solvable"]]
    unsolv = [r for r in built if not r["meta"]["solvable"]]
    ct = [r for r in solv if "crosstree" in r]
    ok = [r for r in ct if r["crosstree"]["status"] == "ok"]
    out = dict(
        rows=len(rows), built=len(built),
        gen_fail=sum(r.get("status") in ("gen_fail", "gen_error") for r in rows),
        task_timeout=sum(r.get("status") == "task_timeout" for r in rows),
        errors=sum(str(r.get("status", "")).endswith("error") for r in rows),
        solvable=len(solv), unsolvable=len(unsolv),
        unsolv_correct=_rate(r["crosstree"]["correct"] for r in unsolv if "crosstree" in r),
        unsolv_wrong=sum(not r["crosstree"]["correct"] and r["crosstree"]["status"] != "timeout"
                         for r in unsolv if "crosstree" in r),
        unsolv_undecided=sum(r["crosstree"]["status"] == "timeout"
                             for r in unsolv if "crosstree" in r),
        ct_ok=len(ok) / len(ct) if ct else None,
        ct_timeout=_rate(r["crosstree"]["status"] == "timeout" for r in ct),
        ct_exhausted=_rate(r["crosstree"]["status"] == "exhausted" for r in ct),
        ct_sec_med=_med(r["crosstree"]["seconds"] for r in ct),
        ct_sec_p90=_q([r["crosstree"]["seconds"] for r in ct], 0.9),
        actions_med=_med(r["meta"]["actions"] for r in built),
        witness_med=_med(r["meta"]["witness_len"] for r in built),
        traps_med=_med(r["meta"]["traps"] for r in built),
    )
    d = [r["desc"] for r in built if "desc" in r]
    out.update(
        h_exact=_rate(x["h_exact"] for x in d if x["witness_len"]),
        h_med=_med(x["h_star"] for x in d),
        h_p10=_q([x["h_star"] for x in d], 0.1), h_p90=_q([x["h_star"] for x in d], 0.9),
        h_over_w=_med(x["h_star"] / x["witness_len"] for x in d
                      if x["h_star"] is not None and x["witness_len"]),
        t_inf_med=_med(x["t_inf"] for x in d),
        pi_med=_med(x["pi"] for x in d),
        log10_states_med=_med(math.log10(max(1, x["states"])) for x in d),
        threats_med=_med(x["threats"] for x in d),
        handoffs_med=_med(x["handoffs"] for x in d),
        n_cover_med=_med(x["n_cover"] for x in d),
        k_min_med=_med(x["k_min"] for x in d),
        omega_med=_med(x["omega"] for x in d),
        dead_end_med=_med(x["dead_end"] for x in d),
    )
    ex = [r["exec"] for r in ok if "exec" in r]
    for rule in RULES:
        out[f"succ_{rule}"] = _rate(e[rule]["success"] for e in ex if rule in e)
    ratio = []
    for e in ex:
        s, p = e["serial"].get("makespan"), e["pred_progress"].get("makespan")
        if s and p:
            ratio.append(p / s)
    out["speedup_med"] = (1 / _med(ratio)) if ratio else None
    out["progress_needed"] = sum(
        e["pred_progress"]["success"] and not e["pred_noprogress"]["success"] for e in ex)
    out["progress_hurts"] = sum(
        e["pred_noprogress"]["success"] and not e["pred_progress"]["success"] for e in ex)
    out["psi_inv_viol"] = sum(bool(e["pred_progress"].get("invariant_violations")) for e in ex)
    out["bte_succ"] = _rate(r["bte"].get("success") for r in solv if "bte" in r)
    rob = [r["robust"] for r in solv if "robust" in r]
    for m in ("psi", "bte", "fixed", "reassign", "replan", "psi_recoverable_or_success"):
        out[f"rob_{m}"] = sum(x.get(m, 0) for x in rob) / len(rob) if rob else None
    return out


COLUMNS = [
    ("cell", "cell"), ("built", "built"), ("gen_fail", "genF"), ("task_timeout", "wallTO"),
    ("ct_ok", "CT ok"), ("ct_timeout", "CT TO"), ("ct_sec_p90", "CT p90 s"),
    ("actions_med", "|A|"), ("witness_med", "wit"), ("h_med", "h*"), ("h_over_w", "h*/wit"),
    ("h_exact", "h exact"), ("pi_med", "pi"), ("threats_med", "thr"), ("handoffs_med", "X"),
    ("k_min_med", "kmin"), ("omega_med", "omega"), ("dead_end_med", "dead"),
    ("succ_pred_progress", "Psi"), ("succ_pred_noprogress", "noPrg"), ("succ_gate_rank", "gate"),
    ("succ_bt_gate", "BTg"), ("succ_bt_gate_is", "BTis"), ("bte_succ", "BTE"),
    ("speedup_med", "spd"), ("progress_needed", "prgN"),
]


def _fmt(v):
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def load(paths) -> tuple[dict[str, list], list[str]]:
    cells: dict[str, list] = defaultdict(list)
    order: list[str] = []
    for path in paths:
        for line in Path(path).read_text().splitlines():
            row = json.loads(line)
            if row["cell"] not in cells:
                order.append(row["cell"])
            cells[row["cell"]].append(row)
    return cells, order


def pivot(summary: dict, metric: str) -> str:
    """One matrix per grid ('grid:a=x,b=y' cells): rows a, columns b."""
    grids: dict[str, dict] = defaultdict(dict)
    for cell, s in summary.items():
        if ":" not in cell:
            continue
        grid, rest = cell.split(":", 1)
        (a, x), (b, y) = (kv.split("=", 1) for kv in rest.split(",", 1))
        grids[grid][(x, y)] = s.get(metric)
        grids[grid]["_names"] = (a, b)
    out = []
    for grid, m in grids.items():
        a, b = m.pop("_names")
        xs = list(dict.fromkeys(k[0] for k in m))
        ys = list(dict.fromkeys(k[1] for k in m))
        out.append(f"\n**{grid}** — {metric}（行 {a}，列 {b}）\n")
        out.append(f"| {a} \\ {b} | " + " | ".join(ys) + " |")
        out.append("|" + "---|" * (len(ys) + 1))
        for x in xs:
            out.append(f"| {x} | " + " | ".join(_fmt(m.get((x, y))) for y in ys) + " |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--md")
    ap.add_argument("--json")
    ap.add_argument("--extra", nargs="*", default=[], help="extra summary keys to print")
    ap.add_argument("--pivot", nargs="*", default=[], help="metrics shown as grid matrices")
    args = ap.parse_args(argv)
    cells, order = load(args.paths)
    summary = {c: summarize(cells[c]) for c in order}
    if args.pivot:
        text = "\n".join(pivot(summary, m) for m in args.pivot)
        print(text)
        if args.md:
            Path(args.md).write_text(text + "\n")
        return 0
    cols = COLUMNS + [(k, k) for k in args.extra]
    lines = ["| " + " | ".join(h for _, h in cols) + " |",
             "|" + "---|" * len(cols)]
    for c in order:
        s = dict(summary[c], cell=c)
        lines.append("| " + " | ".join(_fmt(s.get(k)) for k, _ in cols) + " |")
    text = "\n".join(lines)
    print(text)
    if args.md:
        Path(args.md).write_text(text + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
