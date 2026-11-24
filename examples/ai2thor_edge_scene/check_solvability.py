"""check_solvability.py —— 用 core/btp 对 AI2-THOR 早餐数据集做**可规划性验证**。

对每条数据：把团队异构能力转成动作模型（ai2thor_model.build_action_lists），用
core/btp 的 ``plan()``（反向链多机器人规划）验证 ground-truth goal 可达。

* goal 是 WFF，先 ``normalize``（去空格对齐动作模型）再 DNF 拆子目标；
  析取目标「任一子目标可解」即可（``|`` 是备选方案）。
* 否定文字经 ai2thor_model.NEGATION_MAP 归一化（互斥→正文字；无互斥→闭合世界默认成立移除）。

运行：
    python examples/ai2thor_edge_scene/check_solvability.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_REPRO = _ROOT / "examples" / "paper_reproduction"
for _p in (_ROOT, _REPRO):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from repro.core import plan  # noqa: E402

from schema import normalize, to_dnf  # noqa: E402
from ai2thor_model import (  # noqa: E402
    NEGATION_MAP, build_action_lists, build_start,
)

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"


def normalize_literal(lit: str):
    """否定文字归一化：~Pred(x) → 互斥正文字；无互斥 → None（闭合世界默认成立）。"""
    if not lit.startswith("~"):
        return lit
    body = lit[1:]
    name = body.split("(")[0]
    if name in NEGATION_MAP:
        return NEGATION_MAP[name] + body[len(name):]
    return None


def main() -> None:
    data = json.loads((DATA / "ai2thor_breakfast.json").read_text(encoding="utf-8"))
    total = len(data["instances"])
    unsolved = 0
    for it in data["instances"]:
        goal = normalize(it["goal"])
        subgoals = to_dnf(goal)
        init = frozenset(normalize(p) for p in (it["init_state"] or []))
        solved = False
        for sg in subgoals:
            sg_norm = set()
            for lit in sg:
                nlit = normalize_literal(lit)
                if nlit is not None:
                    sg_norm.add(nlit)
            if not sg_norm:          # 子目标全是否定且默认成立
                solved = True
                break
            acts = build_action_lists(it["team"], frozenset(sg_norm))
            start = build_start(it["team"], init)
            pr = plan(frozenset(sg_norm), start, acts, conflict_fn=None,
                      cost_aware=False, max_time=30.0, max_expansions=200_000)
            if pr.solved:
                solved = True
                break
        if not solved:
            unsolved += 1
            print(f"[{it['id']}] 不可解: {goal}")
    print(f"总计 {total} 条, {unsolved} 条不可解")
    if unsolved:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
