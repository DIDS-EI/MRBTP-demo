"""AI2-THOR 语义厨房场景 CLI：跑场景并标注动作序列覆盖的边。"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform

from examples.edge_coverage.solve import run_case
from .model import all_scenes

# 动作 -> 体现的关系边（用于证明四类边都在关键路径）
def tag_action(name: str) -> dict[str, str]:
    cls = name.split("(", 1)[0]
    tags: dict[str, str] = {}
    if cls == "Open":
        tags["prohibition"] = "Open 需 IsSwitchedOff，通电（IsToggled）时禁止直接打开"
    if cls == "ToggleOff":
        tags["prohibition"] = "先断电以满足 Open 的互补前提"
    if cls == "ToggleOn":
        tags["prohibition"] = "ToggleOn 需 IsIntact，损坏后禁止启动"
    if cls == "TurnKnobOn":
        tags["coupling"] = "一个动作同时改旋钮 + 灶眼两个对象"
    if cls == "BrewCoffee":
        tags["consumption"] = "消耗不可恢复的咖啡豆（del Available）"
        tags["compatibility"] = "只收 mug（Compatible 前提）"
    if cls == "PutObject":
        tags["compatibility"] = "烤面包机只收已切片面包（IsSliced + Compatible 前提）"
    if cls == "SliceObject":
        tags["compatibility"] = "产生 IsSliced，作为 PutObject 的类型兼容前提"
    return tags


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
        parser.error("set a fixed integer PYTHONHASHSEED")

    scenes = []
    covered_edges: set[str] = set()
    for case in all_scenes():
        result = run_case(case)
        tagged = [dict(action=a, edges=tag_action(a)) for a in result["actions"]]
        for item in tagged:
            covered_edges.update(item["edges"])
        scenes.append(dict(name=case.name, status=result["status"],
                           rounds=result["rounds"], actions=tagged,
                           note=case.note, start=result["start"], goal=result["goal"]))

    root = Path(__file__).resolve().parents[2]
    sources = sorted(Path(__file__).resolve().parent.glob("*.py"))
    sources += sorted((root / "examples" / "edge_coverage").glob("*.py"))
    sources += sorted((root / "core" / "btp").rglob("*.py"))
    sources += sorted((root / "core" / "behavior_tree").rglob("*.py"))
    report = dict(
        schema_version=1,
        python=platform.python_version(),
        py_trees=importlib.metadata.version("py_trees"),
        pythonhashseed=seed,
        contract="AI2-THOR-semantic symbolic scene, discrete STRIPS, single-step actions, "
                 "real py_trees tick; no Unity rendering, no continuous quantities",
        scenes=scenes,
        edge_coverage=sorted(covered_edges),
        required_edges=["prohibition", "coupling", "consumption", "compatibility"],
        source_sha256={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in sources},
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=json_default)
        handle.write("\n")
    print(json.dumps(dict(status="ok", output=str(args.out),
                         scenes=[dict(name=s["name"], status=s["status"], rounds=s["rounds"])
                                 for s in scenes],
                         edge_coverage=report["edge_coverage"])))


if __name__ == "__main__":
    main()
