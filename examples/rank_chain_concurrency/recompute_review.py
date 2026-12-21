"""Recompute the reviewed tables without modifying archived experimental data."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from .conflict_density import summarize as density_summary
from .perturbation import summarize as perturbation_summary
from .scalability import pooled_summary

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    inputs = {
        "scale": ROOT / "outputs/rank_chain_concurrency/scalability.json",
        "density": ROOT / "outputs/rank_chain_concurrency/conflict_density.json",
        "perturbation": ROOT / "outputs/rank_chain_concurrency/perturbation.json",
        "psi_is": ROOT / "examples/paper_reproduction/results/psi_is_efficiency.csv",
    }
    data = {k: json.loads(p.read_text()) for k, p in inputs.items() if k != "psi_is"}
    with inputs["psi_is"].open() as handle:
        cells = [r for r in csv.DictReader(handle) if r["rule"] == "serial"]
    report = dict(
        sources={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in inputs.values()},
        verification="Retrospective summaries only; no claim of new runtime checks on archived runs.",
        scalability=dict(total_tasks=len(data["scale"]["rows"]),
                         pooled=pooled_summary(data["scale"]["rows"])),
        density=density_summary(data["density"]["rows"]),
        perturbation=perturbation_summary(data["perturbation"]["rows"]),
        psi_is_legacy=dict(expected_attempts=1440, recorded_attempts=sum(int(r["n_assignments"]) for r in cells),
                           expected_cells=72, recorded_cells=len(cells),
                           incomplete_cells=[{k: r[k] for k in ("domain", "n_robots", "p", "n_assignments")}
                                             for r in cells if int(r["n_assignments"]) != 20],
                           limitation="Missing attempts have no archived failure classifications."))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as handle:
        json.dump(report, handle, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
