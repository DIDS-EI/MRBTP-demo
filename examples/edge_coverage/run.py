"""逐边覆盖测试 CLI：跑所有最小实例，输出可解性结论与机制缺口。"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform

from .solve import run_all

# 当前纯符号主链路无法用 pre/add/del 表达的边（需执行器 / 调度扩展）。
MECHANISM_GAPS = {
    "failure_feedback": {
        "verdict": "needs_executor",
        "summary": "当前符号动作是确定成功的：pre 满足即提交 add/del，返回 RUNNING，没有失败分支；"
                   "非确定执行失败、失败观测、原因解析与反馈重规划不属于 pre/add/del 能编码的范畴。",
        "evidence": [
            "backends/virtualhome/nodes.py: SymbolicAction.update 只做 pre 检查 + 状态提交，无失败路径",
            "core/envs/domains/virtualhome/model.py: VHAction 无 failure / feedback / error 字段",
        ],
    },
    "temporal": {
        "verdict": "needs_scheduler",
        "summary": "duration 仅是上游元数据，符号后端把每个动作压成「一拍完成」；"
                   "没有持续动作、资源占用、同步屏障或按持续时间调度，无法表达「同时/顺序/占用」语义。",
        "evidence": [
            "core/envs/domains/virtualhome/model.py: VH_DURATION 注释「符号后端默认一拍完成」",
            "backends/virtualhome/__init__.py: tick_step 逐 agent 顺序 tick，无同步屏障",
        ],
    },
}


def json_default(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(type(value))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path,
                        help="new JSON output, exclusive creation")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("output exists; choose a new path")
    seed = os.environ.get("PYTHONHASHSEED")
    if seed is None or not seed.isdecimal():
        parser.error("set a fixed integer PYTHONHASHSEED for reproducible planning")

    data = run_all()
    root = Path(__file__).resolve().parents[2]
    sources = sorted(Path(__file__).resolve().parent.glob("*.py"))
    sources += sorted((root / "core" / "btp").rglob("*.py"))
    sources += sorted((root / "core" / "behavior_tree").rglob("*.py"))
    report = dict(
        schema_version=1,
        python=platform.python_version(),
        py_trees=importlib.metadata.version("py_trees"),
        pythonhashseed=seed,
        contract="finite deterministic fully-observed STRIPS, single-step actions, "
                 "real py_trees tick with memory=False control nodes; no intentions, "
                 "faults or exogenous events",
        results=data["results"],
        mechanism_gaps=MECHANISM_GAPS,
        source_sha256={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in sources},
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=json_default)
        handle.write("\n")
    print(json.dumps(dict(status="ok", output=str(args.out),
                         results=[dict(edge=r["edge"], status=r["status"],
                                       rounds=r["rounds"]) for r in data["results"]],
                         mechanism_gaps={k: v["verdict"] for k, v in MECHANISM_GAPS.items()})))


if __name__ == "__main__":
    main()
