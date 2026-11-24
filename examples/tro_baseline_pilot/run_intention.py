"""Run the paper atomic-intention-sharing off/on comparison (fourth group).

This is a separately scoped CLI: the paper runtime's asynchronous per-robot
tick loop (with multi-step durations) is *not* the same execution model as the
three synchronous-batch groups in ``run.py``, so the two results are recorded
side by side but never ranked together.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
from typing import Any

from .intention import run_all, run_fault_takeover


def json_default(value: object) -> Any:
    if isinstance(value, (set, frozenset)):
        if not all(isinstance(item, str) for item in value):
            raise TypeError("only string fact sets are supported")
        return sorted(item for item in value if isinstance(item, str))
    raise TypeError(type(value))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--max-steps", type=int, default=100)
    parser.add_argument("--max-time", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    if args.out_dir.exists():
        parser.error("output directory exists; choose a new directory")
    if not os.environ.get("PYTHONHASHSEED", "").isdecimal():
        parser.error("set a fixed integer PYTHONHASHSEED")
    if args.max_steps <= 0 or args.max_time <= 0:
        parser.error("max-steps and max-time must be positive")
    seed = args.seed if args.seed is not None else int(os.environ["PYTHONHASHSEED"])
    args.out_dir.mkdir(parents=True)

    root = Path(__file__).resolve().parents[2]
    repro = root / "examples/paper_reproduction/repro"
    sources = [
        *(root / "examples/tro_baseline_pilot").glob("*.py"),
        *(root / "examples/concurrency_discrimination").glob("*.py"),
        *(root / "core").rglob("*.py"),
        repro / "core.py", repro / "btp_adapter.py", repro / "domains.py",
        *(repro / "legacy_runtime").glob("*.py"),
    ]
    rows = run_all(seed=seed, max_steps=args.max_steps, max_time=args.max_time)
    report: dict[str, Any] = dict(
        schema_version=1,
        scope="paper atomic-intention-sharing mechanism check (repro legacy_runtime, "
              "async per-robot tick + durations); NOT the synchronous-batch groups in run.py",
        python=platform.python_version(),
        py_trees=importlib.metadata.version("py_trees"),
        hashseed=os.environ["PYTHONHASHSEED"],
        seed=seed,
        head=subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"],
                                     text=True).strip(),
        sources={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in sorted(sources) if p.is_file()},
        cases=rows,
        fault_takeover=dict(
            fp0_5_seed1=run_fault_takeover(fp=0.5, seed=1),
            fp1_0_seed0=run_fault_takeover(fp=1.0, seed=0),
        ),
    )
    with (args.out_dir / "summary.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, default=json_default)
    print(json.dumps(dict(status="ok", cases=[dict(name=r["name"],
                       off=r["off"], on=r["on"], solved=r["solved"]) for r in rows]), indent=2))


if __name__ == "__main__":
    main()
