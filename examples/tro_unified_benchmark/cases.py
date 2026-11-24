"""Predeclared factorial tasks for a common execution/failure contract."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from itertools import product
from typing import Any

from examples.concurrency_discrimination.model import Action, Case, action, facts


@dataclass(frozen=True)
class Trial:
    case: Case
    durations: dict[str, int]
    disabled: tuple[int, ...]
    fault_tick: int | None
    factors: dict[str, Any]

    def manifest(self) -> dict[str, Any]:
        return asdict(self)


def build(robots: int, depth: int, overlap: int, coupling: str,
          duration: int, fault: str, width: int = 2) -> Trial:
    if overlap > robots or coupling not in ("free", "token") or fault not in ("none", "single", "critical"):
        raise ValueError("invalid factors")
    acts: list[Action] = []
    start = facts(*(f"available{r}" for r in range(robots)), *(f"seed{c}" for c in range(width)))
    if coupling == "token":
        start |= facts("free")
    witness = []
    for chain in range(width):
        for stage in range(depth):
            primary = (chain * depth + stage) % robots
            holders = [(primary + k) % robots for k in range(overlap)]
            previous = facts(f"seed{chain}" if stage == 0 else f"c{chain}s{stage-1}")
            effect = facts(f"c{chain}s{stage}")
            for robot in holders:
                label = f"C{chain}S{stage}"
                pre = previous | facts(f"available{robot}")
                add, delete = effect, frozenset()
                if coupling == "token":
                    pre |= facts("free")
                    add |= facts(f"spent_{chain}_{stage}_{robot}")
                    delete = facts("free")
                work = action(robot, label, pre, add, delete)
                acts.append(work)
                if robot == primary:
                    witness.append(work.name)
                if coupling == "token":
                    release = action(robot, f"Release{chain}_{stage}",
                                     facts(f"spent_{chain}_{stage}_{robot}", f"available{robot}"),
                                     facts("free"), facts(f"spent_{chain}_{stage}_{robot}"))
                    acts.append(release)
                    if robot == primary:
                        witness.append(release.name)
    represented = {a.robot for a in acts}
    for robot in range(robots):
        if robot not in represented:
            acts.append(action(robot, "Standby", facts(f"available{robot}"), facts(f"idle{robot}")))
    goal = facts(*(f"c{c}s{depth-1}" for c in range(width)))
    if coupling == "token":
        goal |= facts("free")
    disabled = () if fault == "none" else (0,) if fault == "single" else tuple(range(overlap))
    factors = dict(robots=robots, depth=depth, width=width, overlap=overlap,
                   coupling=coupling, duration=duration, fault=fault)
    name = f"n{robots}_l{depth}_w{width}_k{overlap}_{coupling}_d{duration}_{fault}"
    case = Case(name, tuple(acts), start, goal, tuple(witness), start,
                "predeclared factorial grounded STRIPS; cyclic stage capability assignment")
    return Trial(case, {a.name: duration for a in acts}, disabled,
                 None if fault == "none" else 1, factors)


def matrix() -> tuple[Trial, ...]:
    return tuple(build(*values) for values in product(
        (2, 4, 6), (2, 3), (1, 2), ("free", "token"), (1, 3), ("none", "single", "critical")))
