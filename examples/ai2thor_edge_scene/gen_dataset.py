"""gen_dataset.py —— 生成 AI2-THOR 早餐场景意图理解数据集（data/ai2thor_breakfast.json）。

手工编写 instruction + goal（见 specs_ai2thor.py，核心智力产出），异构团队能力由
specs 的 make_team 程序化生成（保证可解 + 异构一致）。

运行：
    python examples/ai2thor_edge_scene/gen_dataset.py
输出：
    data/ai2thor_breakfast.json
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

from schema import (AI2THOR_BREAKFAST, LANGS, SEMANTIC_TYPES, SYNC_MODES,
                    derive_sync_mode, detect_lang, normalize)
from specs_ai2thor import RECORDS, default_init, make_team, needed_caps

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

# 异构档轮换（未显式指定 profile 的记录按此轮换，保证三档均匀覆盖）
PROFILES = ["homo", "half", "hete"]


def _homogeneity(profile: str) -> float:
    return {"homo": 1.0, "half": 0.5, "hete": 0.0}.get(profile, 0.5)


def build_scenario() -> dict:
    instances: List[dict] = []
    for idx, rec in enumerate(RECORDS, start=1):
        goal = normalize(rec["goal"])   # 去空格，与 core/btp 动作模型谓词格式对齐
        # 用 schema 先做一次白名单自检，出错立即暴露
        ok, errs = AI2THOR_BREAKFAST.check_formula(goal)
        if not ok:
            raise SystemExit(f"[ai2thor-{idx:03d}] goal 非法: {goal!r} -> {errs}")
        profile = rec["profile"] or PROFILES[(idx - 1) % 3]
        agents = make_team(profile, rec["size"], needed_caps(goal))
        constraints = rec.get("constraints")
        # sync_mode 是显式标注字段：优先取手工标注，否则按结构派生
        sync_mode = rec.get("sync_mode") or derive_sync_mode(goal, constraints)
        inst = {
            "id": f"at-{idx:03d}",
            "instruction": rec["instruction"],
            "goal": goal,
            "semantic_type": rec["semantic_type"],
            "difficulty": rec["difficulty"],
            "team": {
                "size": rec["size"],
                "profile": profile,
                "homogeneity": _homogeneity(profile),
                "agents": agents,
            },
            "init_state": rec.get("init_state") or default_init(goal),
            "constraints": constraints,
            "sync_mode": sync_mode,
            "lang": rec.get("lang") or detect_lang(rec["instruction"]),
        }
        instances.append(inst)
    return {
        "meta": {
            "name": "ai2thor_breakfast_intent_understanding",
            "scenario": AI2THOR_BREAKFAST.name,
            "version": "0.1.0",
            "goal_semantics": (
                "goal 是最终状态的一阶逻辑合式公式(WFF)，用 & | ~ () 连接 "
                "Pred(arg,...) 谓词原子，不指定执行者。对象/状态命名忠实 AI2-THOR "
                "能力—状态分离（openable/isOpen、toggleable/isToggled、"
                "sliceable/isSliced、breakable/isBroken、canFillWithLiquid/isFilledWithLiquid）。"
                "执行者分配由规划阶段(core/btp + ai2thor_model)决定。"
            ),
            "edge_note": (
                "四类边显式建模于动作模型 ai2thor_model.py：禁止(通电禁开/损坏禁启)、"
                "联动(旋钮->灶眼一次改两对象)、消费(咖啡豆耗尽)、类型兼容(切片面包入"
                "烤面包机/mug 入咖啡机)。semantic_type 直接对应这些边在关键路径上的体现。"
            ),
            "lang_values": list(LANGS),
            "semantic_type_values": list(SEMANTIC_TYPES),
            "sync_mode_values": list(SYNC_MODES),
        },
        "domain": {
            "predicates": {k: list(v) for k, v in AI2THOR_BREAKFAST.predicates.items()},
            "object_categories": {k: sorted(v) for k, v in AI2THOR_BREAKFAST.object_categories.items()},
            "capabilities": list(AI2THOR_BREAKFAST.capabilities),
        },
        "instances": instances,
    }


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    data = build_scenario()
    out = DATA / "ai2thor_breakfast.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"  {out.name}: {len(data['instances'])} instances")


if __name__ == "__main__":
    main()
