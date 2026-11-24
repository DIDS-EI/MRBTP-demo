"""Grounded STRIPS -> real Fast Downward process -> independently replayed plan."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from time import perf_counter

from examples.concurrency_discrimination.model import Case, State

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FD = ROOT / "third_party/fast-downward-24.06"


@dataclass(frozen=True)
class SearchResult:
    status: str
    plan: tuple[str, ...]
    seconds: float
    returncode: int | None
    expanded: int | None
    directory: str


def export_pddl(case: Case, state: State, directory: Path) -> dict[str, str]:
    literals = set(state | case.goal)
    for a in case.actions:
        literals.update(a.pre | a.add | a.delete)
    codes = {literal: f"p{i}" for i, literal in enumerate(sorted(literals))}
    names = {f"a{i}": a.name for i, a in enumerate(case.actions)}

    def conjunction(items) -> str:
        return "(and " + " ".join(f"({codes[x]})" for x in sorted(items)) + ")"

    lines = ["(define (domain team)", "(:requirements :strips)",
             "(:predicates " + " ".join(f"({x})" for x in codes.values()) + ")"]
    for i, a in enumerate(case.actions):
        effects = [f"({codes[x]})" for x in sorted(a.add)]
        effects += [f"(not ({codes[x]}))" for x in sorted(a.delete)]
        lines.append(f"(:action a{i} :parameters () :precondition {conjunction(a.pre)} "
                     f":effect (and {' '.join(effects)}))")
    lines.append(")")
    problem = ("(define (problem task) (:domain team)\n(:init "
               + " ".join(f"({codes[x]})" for x in sorted(state))
               + f")\n(:goal {conjunction(case.goal)}))\n")
    for file, text in (("domain.pddl", "\n".join(lines) + "\n"), ("problem.pddl", problem)):
        with (directory / file).open("x", encoding="utf-8") as handle:
            handle.write(text)
    with (directory / "mapping.json").open("x", encoding="utf-8") as handle:
        json.dump(dict(facts=codes, actions=names), handle, indent=2)
    return names


def validate_plan(case: Case, state: State, plan: tuple[str, ...]) -> None:
    models = {a.name: a for a in case.actions}
    for name in plan:
        if name not in models:
            raise ValueError("planner returned unknown action")
        state = models[name].apply(state)
    if not case.goal <= state:
        raise ValueError("planner output does not reach real goal")


def classify(code: int) -> str:
    if code == 0:
        return "solved"
    if code in (10, 11):
        return "unreachable"
    if code in (1, 2, 3, 12, 20, 21, 22, 23, 24):
        return "resource_or_incomplete_unknown"
    return "error"


class FastDownward:
    def __init__(self, path: Path = DEFAULT_FD, timeout: float = 30):
        self.path = path.resolve()
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.timeout = timeout
        binary = self.path / "builds/release_no_lp/bin/downward"
        if not binary.is_file():
            raise FileNotFoundError("Fast Downward release_no_lp is not built; see README")
        import hashlib
        self.commit = subprocess.check_output(["git", "-C", str(self.path), "rev-parse", "HEAD"], text=True).strip()
        self.dirty = subprocess.check_output(["git", "-C", str(self.path), "status", "--porcelain"], text=True).strip()
        self.version = "release-24.06" if self.commit == "0d5a6db49c2c06de85dc55bae82b4fd0c29917d7" and not self.dirty else "custom_unverified"
        self.binary_sha256 = hashlib.sha256(binary.read_bytes()).hexdigest()

    def solve(self, case: Case, state: State, directory: Path) -> SearchResult:
        directory = directory.resolve()
        directory.mkdir(parents=True, exist_ok=False)
        started = perf_counter()
        names = export_pddl(case, state, directory)
        command = [sys.executable, str(self.path / "fast-downward.py"),
                   "--build", "release_no_lp", "--plan-file", "plan.txt",
                   "domain.pddl", "problem.pddl", "--search", "astar(lmcut())"]
        if case.goal <= state:
            result = SearchResult("solved", (), perf_counter() - started, None, 0, str(directory))
            with (directory / "result.json").open("x") as handle:
                json.dump(asdict(result), handle, indent=2)
            with (directory / "solver.log").open("x") as log:
                log.write("Exact initial-goal check: empty plan; no external process invoked.\n")
            with (directory / "command.json").open("x") as handle:
                json.dump(dict(executed=False, reason="initial_goal_already_true", proposed_command=command), handle)
            return result
        with (directory / "command.json").open("x") as handle:
            json.dump(command, handle)
        with (directory / "solver.log").open("x") as log:
            process = subprocess.Popen(command, cwd=directory, stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            try:
                code = process.wait(timeout=self.timeout)
                status = classify(code)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                code, status = None, "timeout_unknown"
        text = (directory / "solver.log").read_text()
        if code == 12 and "Completely explored state space -- no solution!" in text:
            status = "unreachable"
        plan = ()
        if status == "solved":
            plan_path = directory / "plan.txt"
            if not plan_path.is_file():
                raise ValueError("success exit without plan file")
            plan_lines = [s.strip() for s in plan_path.read_text().splitlines()
                          if s.strip() and not s.lstrip().startswith(";")]
            plan = tuple(names[s.removeprefix("(").removesuffix(")").strip()] for s in plan_lines)
            validate_plan(case, state, plan)
        import re
        matches = re.findall(r"Expanded (\d+) state", (directory / "solver.log").read_text())
        result = SearchResult(status, plan, perf_counter() - started, code,
                              int(matches[-1]) if matches else None, str(directory))
        with (directory / "result.json").open("x") as handle:
            json.dump(asdict(result), handle, indent=2)
        return result
