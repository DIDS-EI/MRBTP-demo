"""validate_data.py —— AI2-THOR 早餐数据集自检（非评测脚本，保证数据本身正确）。

检查每条的：
  1. goal / init_state 的语法与白名单（谓词名、参数类型）
  2. 能力覆盖：goal 所需能力是否被团队（team.agents）覆盖
  3. constraints 一致性：assignee 引用的 agent 是否存在、subgoal 是否是 goal 原子
  4. sync_mode 显式字段合法性
  5. team.size 与实际 agents 数一致

运行：
    python examples/ai2thor_edge_scene/validate_data.py
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from schema import (AI2THOR_BREAKFAST, DIFFICULTIES, LANGS, SEMANTIC_TYPES,
                    SYNC_MODES, atoms, derive_sync_mode, detect_lang, parse)
from specs_ai2thor import needed_caps

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"


def atom_of(s: str):
    """把谓词串解析成 (name, params)；失败返回 None。"""
    try:
        n = parse(s)
        return n.args[0], n.args[1]
    except Exception:
        return None


def check_instance(it: dict) -> list:
    errors: list = []
    ok, errs = AI2THOR_BREAKFAST.check_formula(it["goal"])
    if not ok:
        errors.append(f"goal 非法: {errs}")

    init = it.get("init_state")
    if init:
        ok, errs = AI2THOR_BREAKFAST.check_formula(" & ".join(init))
        if not ok:
            errors.append(f"init_state 非法: {errs}")

    # 能力覆盖
    needed = set(needed_caps(it["goal"]))
    union = set().union(*(set(a["capabilities"]) for a in it["team"]["agents"]))
    missing = needed - union
    if missing:
        errors.append(f"能力缺失: {sorted(missing)}")

    # constraints 一致性
    cons = it.get("constraints") or {}
    agent_ids = {a["id"] for a in it["team"]["agents"]}
    goal_atom_set = set(atoms(it["goal"]))

    for asg in cons.get("assignees", []):
        sub = atom_of(asg.get("subgoal", ""))
        if sub is None or sub not in goal_atom_set:
            errors.append(f"assignee 的 subgoal 不是 goal 原子: {asg.get('subgoal')}")
        if "agent" in asg and asg["agent"] not in agent_ids:
            errors.append(f"assignee 引用不存在的 agent: {asg['agent']}")

    for jt in cons.get("joints", []):
        sub = atom_of(jt.get("subgoal", ""))
        if sub is None or sub not in goal_atom_set:
            errors.append(f"joint 的 subgoal 不是 goal 原子: {jt.get('subgoal')}")
        for a in jt.get("agents", []):
            if a not in agent_ids:
                errors.append(f"joint 引用不存在的 agent: {a}")

    # sync_mode 显式标注校验
    mode = it.get("sync_mode")
    if mode not in SYNC_MODES:
        errors.append(f"sync_mode 非法或缺失: {mode!r}")

    # team.size 与实际机器人数量一致
    if it["team"]["size"] != len(it["team"]["agents"]):
        errors.append(f"team.size={it['team']['size']} 与 agents 数 "
                      f"{len(it['team']['agents'])} 不一致")

    # semantic_type / difficulty 合法性
    if it["semantic_type"] not in SEMANTIC_TYPES:
        errors.append(f"semantic_type 非法: {it['semantic_type']!r}")
    if it["difficulty"] not in DIFFICULTIES:
        errors.append(f"difficulty 非法: {it['difficulty']!r}")

    # lang 显式字段合法性 + 与指令内容一致
    lang = it.get("lang")
    if lang not in LANGS:
        errors.append(f"lang 非法或缺失: {lang!r}")
    elif lang != detect_lang(it["instruction"]):
        errors.append(f"lang={lang} 与指令实际语言不符: {it['instruction'][:30]}")

    return errors


def main() -> None:
    path = DATA / "ai2thor_breakfast.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    insts = data["instances"]

    total = len(insts)
    total_errors = 0
    stype_counter: Counter = Counter()
    diff_counter: Counter = Counter()
    prof_counter: Counter = Counter()
    size_counter: Counter = Counter()
    lang_counter: Counter = Counter()
    grid: Counter = Counter()

    for it in insts:
        errs = check_instance(it)
        if errs:
            total_errors += 1
            print(f"[{it['id']}] " + " | ".join(errs))
        stype_counter[it["semantic_type"]] += 1
        diff_counter[it["difficulty"]] += 1
        prof_counter[it["team"]["profile"]] += 1
        size_counter[it["team"]["size"]] += 1
        lang_counter[it.get("lang")] += 1
        grid[(it["semantic_type"], it["difficulty"])] += 1

    print("\n总计:", total, "条, 错误:", total_errors)
    print("语义类型分布:", dict(stype_counter))
    print("难度分布:", dict(diff_counter))
    print("异构档分布:", dict(prof_counter))
    print("团队规模分布:", dict(sorted(size_counter.items())))
    print("lang 分布:", dict(lang_counter))

    # 语义×难度正交覆盖
    empty = [(s, d) for s in SEMANTIC_TYPES for d in DIFFICULTIES if grid[(s, d)] == 0]
    filled = len(SEMANTIC_TYPES) * len(DIFFICULTIES) - len(empty)
    print(f"语义×难度正交覆盖: {filled}/{len(SEMANTIC_TYPES) * len(DIFFICULTIES)} "
          f"({filled / (len(SEMANTIC_TYPES) * len(DIFFICULTIES)):.1%})")
    if empty:
        print("  未覆盖格子:", empty)
        total_errors += len(empty)

    if total_errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
