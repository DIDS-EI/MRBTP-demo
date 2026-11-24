"""Export independently verified traces for three existing mechanism cases."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

from .intention import fault_case, semantic_cases
from .mechanism_audit import audit

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error("choose a new output directory")
    if not os.environ.get("PYTHONHASHSEED", "").isdecimal():
        parser.error("set an integer PYTHONHASHSEED")
    cases = {}
    for name, actions, start, goal, _ in semantic_cases():
        if name not in ("dedup_homogeneous", "parallel_unlock"):
            continue
        cases[name] = {switch: audit(actions, start, goal, share=switch == "on")
                       for switch in ("off", "on")}
    actions, start, goal, _ = fault_case()
    cases["fault_takeover"] = {
        "surviving_backup": audit(actions, start, goal, share=True, fp=0.5, seed=1),
        "all_openers_failed": audit(actions, start, goal, share=True, fp=1.0, seed=0),
    }
    files = set((ROOT / "core").rglob("*.py"))
    files.update((ROOT / "examples/paper_reproduction/repro").rglob("*.py"))
    files.update((ROOT / "examples/tro_baseline_pilot").glob("*.py"))
    files.update((ROOT / "examples/concurrency_discrimination").glob("*.py"))
    report = dict(schema_version=1, hashseed=os.environ["PYTHONHASHSEED"],
                  python=sys.version, py_trees=importlib.metadata.version("py_trees"),
                  observation="sys.setprofile call/return snapshots; runtime unmodified",
                  sources={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted(files)}, cases=cases)
    args.out_dir.mkdir(parents=True)
    with (args.out_dir / "summary.json").open("x") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps({name: {k: v["metrics"] for k, v in variants.items()}
                      for name, variants in cases.items()}, indent=2))


if __name__ == "__main__":
    main()
