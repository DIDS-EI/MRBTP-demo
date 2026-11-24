"""evaluate_llm.py —— AI2-THOR 早餐场景（四类边）的真实 LLM（Hy4）端到端评测。

对齐 ``multi_robot_intent/evaluate_llm.py`` 的 GA / IA / E2E 口径：

  GA   语法正确率：LLM 输出能被 ``schema.parse`` 解析，且谓词/对象落在场景白名单。
  IA   意图正确率：LLM 输出的 goal 与 ground-truth goal 语义等价（DNF 归一化后比较）。
       报告两档：exact（严格 DNF 等价）与 norm（互斥谓词互补归一化后等价，
       如 ~IsToggled(x) ≡ IsSwitchedOff(x)，复用 ``ai2thor_model.NEGATION_MAP``）。
  E2E  端到端可执行率：语法合法的 LLM goal 用 ``core.btp.MAOBTP`` 规划 +
       ``PyTreeRuntime``(py_trees) 逐拍 tick，以 ``goal ⊆ 最终 state`` 作为「跑通」硬判据。

语义类型忠实四类边：prohibition（通电禁开）/ coupling（旋钮-灶眼联动）/
consumption（咖啡豆耗尽）/ compatibility（切片面包入烤面包机）/ compound（复合目标）/
negation（否定约束）。

输入是 ``data/ai2thor_breakfast.json``（``gen_dataset.py`` 产物）；LLM 后端是腾讯混元
Hy4（OpenAI 兼容 Chat Completions 网关 ``tokenlink.woa.com``）。

用法：
    export TOKENLINK_API_KEY=<your-key>               # 密钥不入库，从环境变量读取
    python evaluate_llm.py --limit 20                 # 抽 20 条快速验证
    python evaluate_llm.py --no-e2e                   # 只测 GA/IA，跳过端到端规划
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional, Tuple

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = HERE / "eval_results"

# sys.path：本目录（schema/ai2thor_model）、examples（multi_robot_intent.schema）、
# 仓库根（core）、paper_reproduction（repro）。
_ROOT = HERE.parents[1]
_REPO = HERE.parents[2]
_REPRO = _REPO / "examples" / "paper_reproduction"
for _p in (HERE, _ROOT, _REPO, _REPRO):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from schema import AI2THOR_BREAKFAST, normalize, parse, to_dnf  # noqa: E402
from ai2thor_model import NEGATION_MAP  # noqa: E402

# --------------------------------------------------------------------------- #
# LLM 后端配置（与 multi_robot_intent 同一套 Hy4 网关）
# --------------------------------------------------------------------------- #
API_URL = "https://tokenlink.woa.com/openapi/v1/chat/completions"
API_KEY = os.environ.get("TOKENLINK_API_KEY", "").strip()
MODEL = "hy4"
TIMEOUT = 180          # 推理模型单次响应上限（秒）
MAX_RETRY = 4          # 总尝试次数（含首次）


# --------------------------------------------------------------------------- #
# LLM 调用
# --------------------------------------------------------------------------- #
def call_llm(messages: List[dict], temperature: Optional[float] = None) -> str:
    if not API_KEY:
        raise RuntimeError("请先设置环境变量 TOKENLINK_API_KEY（密钥不写入仓库）")
    payload = {"model": MODEL, "messages": messages, "stream": False}
    if temperature is not None:
        payload["temperature"] = temperature
    body = json.dumps(payload).encode("utf-8")
    last_err: Optional[Exception] = None
    for attempt in range(MAX_RETRY):
        req = urllib.request.Request(
            API_URL, data=body, method="POST",
            headers={
                "Authorization": f"Bearer {API_KEY}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001 - 网络/网关抖动，指数退避重试
            last_err = exc
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"LLM 调用失败: {last_err}")


# --------------------------------------------------------------------------- #
# Prompt 构造
# --------------------------------------------------------------------------- #
def _predicates_block() -> str:
    dom = AI2THOR_BREAKFAST
    lines = []
    for pname, types in dom.predicates.items():
        lines.append(f"    {pname}({', '.join(types)})")
    return "\n".join(lines)


def _objects_block() -> str:
    dom = AI2THOR_BREAKFAST
    lines = []
    for cat, objs in dom.object_categories.items():
        lines.append(f"    <{cat}>: {', '.join(sorted(objs))}")
    return "\n".join(lines)


def _team_block(team: dict) -> str:
    lines = []
    for a in team["agents"]:
        caps = ", ".join(a["capabilities"])
        lines.append(f"    {a['id']}: {caps}")
    return "\n".join(lines)


# 谓词语义说明（AI2-THOR 能力-状态分离，帮助模型区分易混谓词、避免误用内部谓词）
_PREDICATE_SEMANTICS = {
    "IsOpen": "an openable device is OPEN (microwave/toaster/cabinet)",
    "IsClose": "an openable device is CLOSED",
    "IsToggled": "a toggleable device is switched ON (microwave/toaster/coffee_machine/stove_knob/stove_burner)",
    "IsSwitchedOff": "a toggleable device is switched OFF",
    "IsSliced": "bread is SLICED",
    "IsUncut": "bread is UNCUT",
    "IsIntact": "a breakable object is INTACT (not broken)",
    "IsBroken": "a breakable object is BROKEN",
    "IsFilledWithLiquid": "a mug is FILLED with liquid (coffee brewed)",
    "IsEmpty": "a mug is EMPTY",
    "IsIn": "an item is placed INSIDE a device (bread in toaster)",
    "IsCooked": "an item is COOKED (bread toasted)",
    "Compatible": "INTERNAL state: type-compatibility of item<->device — NOT a goal",
    "Available": "INTERNAL state: a consumable resource is available — NOT a goal",
}


def _semantics_block() -> str:
    dom = AI2THOR_BREAKFAST
    lines = []
    for pname, types in dom.predicates.items():
        hint = _PREDICATE_SEMANTICS.get(pname, "")
        suffix = f"  -- {hint}" if hint else ""
        lines.append(f"    {pname}({', '.join(types)}){suffix}")
    return "\n".join(lines)


# few-shot 覆盖六类语义（prohibition/compatibility/consumption/coupling/negation/compound）
_FEW_SHOT = [
    ("打开微波炉。", "IsOpen(microwave)"),
    ("把面包烤一下。", "IsCooked(bread)"),
    ("帮我冲一杯咖啡。", "IsFilledWithLiquid(mug)"),
    ("打开灶台。", "IsToggled(stove_burner)"),
    ("烤面包，但不要打开灶台。", "IsCooked(bread)&~IsToggled(stove_burner)"),
    ("打开微波炉，并烤面包。", "IsOpen(microwave)&IsCooked(bread)"),
]

_SYSTEM = (
    "You translate a natural-language instruction for a multi-robot team into a "
    "first-order logic goal (WFF) describing the team's final state.\n"
    "Rules:\n"
    "1. The goal uses only these connectors: & (and), | (or), ~ (not), () (grouping).\n"
    "2. Predicates are written as Pred(arg1,arg2) with arguments separated by commas "
    "(no spaces).\n"
    "3. The goal must NOT name any robot or executor; it only describes the final state.\n"
    "4. Use only the predicates and objects listed below.\n"
    "5. Output ONE line containing ONLY the formula. No explanation, no markdown, "
    "no code fence."
)


def build_prompt(it: dict) -> List[dict]:
    few = "\n".join(f"Instruction: {i}\nGoal: {g}" for i, g in _FEW_SHOT)
    user = (
        f"[Scenario] ai2thor_breakfast (a kitchen breakfast task)\n\n"
        f"[Predicates with semantics]\n{_semantics_block()}\n\n"
        f"[Objects]\n{_objects_block()}\n\n"
        f"[Team capabilities]\n{_team_block(it['team'])}\n\n"
        f"[Few-shot examples]\n{few}\n\n"
        f"[Instruction to translate]\n{it['instruction']}"
    )
    return [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": user},
    ]


# --------------------------------------------------------------------------- #
# 判定逻辑
# --------------------------------------------------------------------------- #
def _extract_formula(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
    if text.lower().startswith(("text\n", "python\n", "goal\n")):
        text = text.split("\n", 1)[1]
    for prefix in ("Goal:", "目标:", "goal:"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    text = " ".join(text.split())
    return text


def check_ga(formula: str) -> Tuple[bool, str]:
    """GA：可解析 + 谓词/对象白名单。返回 (ok, errmsg)。"""
    try:
        parse(formula)
    except Exception as exc:  # noqa: BLE001 - LogicSyntaxError 等
        return False, f"语法错误: {exc}"
    ok, errs = AI2THOR_BREAKFAST.check_formula(formula)
    if not ok:
        return False, "白名单错误: " + "; ".join(errs)
    return True, ""


def normalize_literal(lit: str):
    """否定文字归一化：~Pred(x) → 互斥正文字；无互斥 → None（闭合世界默认成立）。"""
    if not lit.startswith("~"):
        return lit
    body = lit[1:]
    name = body.split("(")[0]
    if name in NEGATION_MAP:
        return NEGATION_MAP[name] + body[len(name):]
    return None


def subgoals_of(goal: str) -> List[frozenset]:
    """WFF goal → 归一化合取子目标列表（析取展开，否定文字已归一化）。"""
    out: List[frozenset] = []
    for sg in to_dnf(normalize(goal)):
        s = set()
        for lit in sg:
            n = normalize_literal(lit)
            if n is not None:
                s.add(n)
        out.append(frozenset(s))
    return out


def _dnf_normalized(goal: str) -> frozenset:
    terms = set()
    for sg in to_dnf(normalize(goal)):
        s = set()
        for lit in sg:
            n = normalize_literal(lit)
            if n is not None:
                s.add(n)
        terms.add(frozenset(s))
    return frozenset(terms)


def _dnf_exact(goal: str) -> frozenset:
    terms = set()
    for sg in to_dnf(normalize(goal)):
        terms.add(frozenset(sg))
    return frozenset(terms)


def judge_ia(gt_goal: str, pred_goal: str) -> Tuple[bool, bool]:
    """返回 (ia_exact, ia_norm)。"""
    try:
        exact = _dnf_exact(pred_goal) == _dnf_exact(gt_goal)
    except Exception:  # noqa: BLE001
        exact = False
    try:
        norm = _dnf_normalized(pred_goal) == _dnf_normalized(gt_goal)
    except Exception:  # noqa: BLE001
        norm = False
    return exact, norm


# --------------------------------------------------------------------------- #
# 端到端：core.btp.MAOBTP 规划 + PyTreeRuntime(py_trees) tick
# --------------------------------------------------------------------------- #
MAX_TIME = 40.0        # 单次规划墙钟上限（秒）
MAX_STEPS = 500        # 单次执行 env.step() 上限


def run_e2e(it: dict, pred_goal: str) -> dict:
    from core.btp import MAOBTP  # 重量级依赖，延迟导入
    from repro.btp_adapter import _ConflictEnv
    from repro.core import PlanResult
    from repro.legacy_runtime.runtime import PyTreeRuntime
    from ai2thor_model import build_action_lists, build_start

    it_pred = dict(it)
    it_pred["goal"] = normalize(pred_goal)
    init = frozenset(normalize(p) for p in (it_pred["init_state"] or []))
    last = {}
    for sg in subgoals_of(it_pred["goal"]):
        if not sg:                       # 子目标全是否定且默认成立 → vacuous
            return {"e2e": True, "detail": {"note": "vacuous"}}
        acts = build_action_lists(it_pred["team"], sg)
        start = build_start(it_pred["team"], init)
        env = _ConflictEnv(None)
        planner = MAOBTP(verbose=False, start=start, env=env, max_time_limit=MAX_TIME)
        t0 = time.perf_counter()
        planner.bfs_planning(sg, action_lists=acts)
        pt = time.perf_counter() - t0
        btml_list = planner.get_btml_list()
        if any(b is None or b.anytree_root is None for b in btml_list):
            last = {"ec": planner.record_expanded_num, "pt": round(pt, 3),
                    "err": "empty BTML"}
            continue
        fake = PlanResult(bt_list=[], expanded_num=planner.record_expanded_num,
                          planning_time=pt, solved=True, timed_out=False)
        rt = PyTreeRuntime(acts, start, sg, conflict_fn=None,
                           btml_list_override=btml_list, plan_result_override=fake)
        res = rt.run(max_steps=MAX_STEPS)
        rec = {"ec": planner.record_expanded_num, "pt": round(pt, 3),
               "success": res.success, "ts": res.ts}
        if res.success:
            return {"e2e": True, "detail": rec}
        last = rec
    return {"e2e": False, "detail": last}


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def load_instances() -> List[dict]:
    data = json.loads((DATA / "ai2thor_breakfast.json").read_text(encoding="utf-8"))
    return data["instances"]


def _evaluate_one(args, it: dict) -> dict:
    """对单条样本做 LLM 调用 + GA/IA 判定（并发安全，无副作用）。"""
    rec = {
        "id": it["id"], "scenario": "ai2thor_breakfast",
        "semantic_type": it["semantic_type"], "difficulty": it["difficulty"],
        "lang": it["lang"],
        "instruction": it["instruction"],
        "gt_goal": it["goal"],
    }
    try:
        raw = call_llm(build_prompt(it), temperature=args.temperature)
    except Exception as exc:  # noqa: BLE001
        rec.update({"ga": False, "ga_err": f"API失败: {exc}",
                    "raw": None, "pred_goal": None})
        return rec
    pred = _extract_formula(raw)
    rec["raw"] = raw
    rec["pred_goal"] = pred
    ga_ok, ga_err = check_ga(pred)
    rec["ga"] = ga_ok
    rec["ga_err"] = ga_err
    if ga_ok:
        exact, norm = judge_ia(it["goal"], pred)
        rec["ia_exact"] = exact
        rec["ia_norm"] = norm
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只测前 N 条（0=全量）")
    ap.add_argument("--no-e2e", action="store_true")
    ap.add_argument("--temperature", type=float, default=None)
    ap.add_argument("--workers", type=int, default=4, help="LLM 并发线程数")
    ap.add_argument("--retry-failed", metavar="JSON",
                    help="读取上次结果 JSON，仅重跑其中 GA 失败的样本")
    args = ap.parse_args()

    insts = load_instances()
    prev_by_id = {}
    if args.retry_failed:
        prev = json.loads(Path(args.retry_failed).read_text(encoding="utf-8"))
        prev_by_id = {r["id"]: r for r in prev["results"]}
        failed_ids = {r["id"] for r in prev["results"] if not r["ga"]}
        insts = [it for it in insts if it["id"] in failed_ids]
        print(f"重跑失败样本 {len(insts)} 条（来自 {args.retry_failed}）")
    elif args.limit > 0:
        insts = insts[: args.limit]

    OUT.mkdir(parents=True, exist_ok=True)
    print(f"共 {len(insts)} 条待评测（并发 {args.workers}）")

    # 第一阶段：并发做 LLM 调用 + GA/IA 判定（I/O 密集，可并发）
    results: List[dict] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(_evaluate_one, args, it): it for it in insts}
        for fut in as_completed(futs):
            results.append(fut.result())
    order = {it["id"]: i for i, it in enumerate(insts)}
    results.sort(key=lambda r: order[r["id"]])

    if args.retry_failed:
        merged = {r["id"]: r for r in prev["results"]}
        for r in results:
            merged[r["id"]] = r
        results = [merged[iid] for iid in prev_by_id]
        insts_by_id = {it["id"]: it for it in load_instances()}
    else:
        insts_by_id = {it["id"]: it for it in insts}

    # 第二阶段：端到端（CPU 密集，串行；只对语法合法样本）
    n_e2e = n_e2e_eligible = 0
    if not args.no_e2e:
        for rec in results:
            if not rec["ga"]:
                continue
            n_e2e_eligible += 1
            it = insts_by_id[rec["id"]]
            e2e = run_e2e(it, rec["pred_goal"])
            rec.update(e2e)
            n_e2e += int(e2e["e2e"])

    # 汇总
    n = len(results)
    n_ga = sum(1 for r in results if r["ga"])
    n_ia_exact = sum(1 for r in results if r.get("ia_exact"))
    n_ia_norm = sum(1 for r in results if r.get("ia_norm"))
    summary = {
        "n": n,
        "GA": n_ga,
        "GA_rate": n_ga / n if n else 0,
        "IA_exact": n_ia_exact,
        "IA_exact_rate": n_ia_exact / n if n else 0,
        "IA_norm": n_ia_norm,
        "IA_norm_rate": n_ia_norm / n if n else 0,
    }
    if not args.no_e2e:
        summary.update({
            "E2E_eligible": n_e2e_eligible,
            "E2E_passed": n_e2e,
            "E2E_rate": n_e2e / n_e2e_eligible if n_e2e_eligible else 0,
        })

    ts = time.strftime("%Y%m%d-%H%M%S")
    out_json = OUT / f"eval_llm_{ts}.json"
    out_json.write_text(
        json.dumps({"summary": summary, "results": results},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("\n========== 汇总 ==========")
    print(f"样本数: {n}")
    print(f"GA 语法正确率: {summary['GA_rate']:.1%} ({n_ga}/{n})")
    print(f"IA 意图正确率(exact): {summary['IA_exact_rate']:.1%} ({n_ia_exact}/{n})")
    print(f"IA 意图正确率(norm):  {summary['IA_norm_rate']:.1%} ({n_ia_norm}/{n})")
    if not args.no_e2e:
        print(f"E2E 端到端可执行率: {summary['E2E_rate']:.1%} "
              f"({n_e2e}/{n_e2e_eligible} 语法合法样本中)")
    print(f"结果已写入: {out_json}")

    fails = [r for r in results if not r["ga"]]
    if fails:
        print("\n--- GA 失败样本 ---")
        for r in fails:
            print(f"  [{r['id']}] {r['ga_err'][:70]}")
    ia_fails = [r for r in results if r["ga"] and not r.get("ia_exact")]
    if ia_fails:
        print("\n--- IA 失败样本（exact） ---")
        for r in ia_fails:
            print(f"  [{r['id']}] GT={r['gt_goal'][:45]} | PRED={r['pred_goal'][:45]}")


if __name__ == "__main__":
    main()
