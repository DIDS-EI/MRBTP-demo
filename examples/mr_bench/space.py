"""Variables, levels and the sampling designs of the coverage benchmark.

Layers
------
ofat       one variable at a time around the base point, 100 tasks per level
grid       four 5x5 interaction grids, 100 tasks per cell
situation  dependency class x skeleton shape x interaction type, 100 per cell;
           n, W, D, phi, beta are Latin-hypercube sampled inside each cell
global     scrambled Halton points over all variables, one task per point
"""
from __future__ import annotations

import hashlib
import math
import random
from itertools import product

# name: (group, levels, base)
# The base point is calibrated so that CrossTree plans most base tasks within
# the time limit (calibrate.py); the ranges extend well beyond that region.
VARIABLES = {
    "n":       ("scale",       [2, 4, 6, 12, 24], 6),
    "phi":     ("scale",       [0, 0.5, 1, 2, 4], 0.5),
    "r":       ("scale",       [1, 1.5, 2, 4, 8], 1.5),
    "W":       ("structure",   [1, 2, 3, 4, 8], 2),
    "D":       ("structure",   [1, 2, 3, 4, 8, 16], 2),
    "s":       ("structure",   [1, 2, 3, 4], 2),
    "t":       ("structure",   [1, 2, 3], 2),
    "shape":   ("structure",   ["chain", "intree", "outtree", "dag", "cyclic"], "dag"),
    "k":       ("team",        [1, 2, "n/4", "n/2", "n"], 2),
    "pattern": ("team",        ["uniform", "specialist", "generalist", "zipf"], "uniform"),
    "rho_x":   ("team",        [0, 0.25, 0.5, 0.75, 1], 0.5),
    "lam":     ("team",        [0, 0.25, 0.5, 1], 0.25),
    "eta":     ("team",        [0, 3, 6, 12], 3),
    "p_del":   ("interaction", [0, 0.1, 0.3, 0.5, 0.8], 0.3),
    "K":       ("interaction", [0, 1, 2, 4, 8], 1),
    "q":       ("interaction", [2, 3, 4], 2),
    # base 0: with delta >= 1 the no-progress ablation never fails and
    # CrossTree times out more often (pilot3 couple x delta grid)
    "delta":   ("interaction", [0, 1, 3], 0),
    # probability that a trap reuses the route holders of the previous trap;
    # the pilot shows this, not delta, decides whether the progress test is
    # needed (a leader Change pending on a busy robot), see pilot report
    "trap_couple": ("interaction", [0, 0.5, 1], 0.5),
    "n_res":   ("interaction", [0, 1, 2, 4], 1),
    "c":       ("interaction", [1, 2, "inf"], 2),
    "p_undo":  ("interaction", [0, 0.1, 0.3], 0.1),
    "p_irrev": ("interaction", [0, 0.2, 0.5], 0.2),
    "beta":    ("execution",   [1, 2, 4, 10], 4),
    "FP":      ("execution",   [0, 0.1, 0.3, 0.5], 0),
    "mode":    ("execution",   ["permanent", "transient"], "permanent"),
}
BASE = {name: spec[2] for name, spec in VARIABLES.items()}
TASKS_PER_CELL = 100


def seed_of(*parts) -> int:
    digest = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return int(digest[:12], 16)


def config(**overrides) -> dict:
    cfg = dict(BASE)
    cfg.update(overrides)
    return cfg


def jobs_ofat(count: int = TASKS_PER_CELL):
    """(layer, cell, cfg, seed); levels equal to the base reuse the base cell."""
    cells = [("base", config())]
    for name, (_, levels, base) in VARIABLES.items():
        for level in levels:
            if level == base and name != "mode":
                continue
            cfg = config(**{name: level})
            if name == "mode":
                cfg["FP"] = 0.3
            cells.append((f"{name}={level}", cfg))
    return [("ofat", cell, cfg, seed_of("ofat", cell, i))
            for cell, cfg in cells for i in range(count)]


GRIDS = {
    "FPxk": ("FP", [0, 0.1, 0.2, 0.3, 0.5], "k", [1, 2, "n/4", "n/2", "n"], dict(n=12)),
    "couplexdelta": ("trap_couple", [0, 0.25, 0.5, 0.75, 1], "delta", [0, 1, 2, 3], dict(K=4)),
    "nxsize": ("n", [2, 4, 6, 12, 24], "size", [(1, 3), (2, 2), (2, 3), (3, 3), (4, 4)], {}),
    "rhoxbeta": ("rho_x", [0, 0.25, 0.5, 0.75, 1], "beta", [1, 2, 4, 7, 10], {}),
}


def jobs_grid(count: int = TASKS_PER_CELL):
    out = []
    for grid, (a, la, b, lb, fixed) in GRIDS.items():
        for x, y in product(la, lb):
            cfg = config(**fixed)
            cfg[a] = x
            if b == "size":
                cfg["W"], cfg["D"] = y
            else:
                cfg[b] = y
            cell = f"{grid}:{a}={x},{b}={y}"
            out += [("grid", cell, cfg, seed_of("grid", cell, i)) for i in range(count)]
    return out


DEPENDENCY = {
    "ND": dict(affinity=True, rho_x=0, lam=0, k=1, alt_frac=0.0, r=1),
    "ID": dict(affinity=True, rho_x=0, lam=1, eta=6, k=1, alt_frac=0.0, r=1),
    "XD": dict(rho_x=1, lam=0, k=2, alt_frac=0.0, r=2),
    "CD": dict(rho_x=0.5, lam=0, k=2, alt_frac=0.6, r=3),
}
NO_INTERACTION = dict(p_del=0, K=0, n_res=0, p_undo=0, p_irrev=0)
INTERACTION = {
    "none": {},
    "threat": dict(p_del=0.5),
    "mutex": dict(n_res=2, c=1),
    "trap": dict(K=2, q=2, delta=0, trap_couple=1),
    "undo": dict(p_irrev=0.5, p_undo=1.0),
    "irrev": dict(p_irrev=0.5),
    "unsolvable": dict(unsolvable=True),
}
# ND/ID have no cross-robot coupling, so no threats across robots, no shared
# resources and no joint traps.
SINGLE_ROBOT_INTERACTIONS = ("none", "undo", "irrev", "unsolvable")
SHAPES = VARIABLES["shape"][1]


def situation_cells():
    for dep, shape, inter in product(DEPENDENCY, SHAPES, INTERACTION):
        if dep in ("ND", "ID") and inter not in SINGLE_ROBOT_INTERACTIONS:
            continue
        yield dep, shape, inter


def _lhs(rng: random.Random, count: int, dims: int) -> list[list[float]]:
    cols = []
    for _ in range(dims):
        col = [(i + rng.random()) / count for i in range(count)]
        rng.shuffle(col)
        cols.append(col)
    return [[cols[d][i] for d in range(dims)] for i in range(count)]


def _log_int(u: float, lo: int, hi: int) -> int:
    return int(round(math.exp(math.log(lo) + u * (math.log(hi) - math.log(lo)))))


def jobs_situation(count: int = TASKS_PER_CELL):
    out = []
    for dep, shape, inter in situation_cells():
        cell = f"{dep}/{shape}/{inter}"
        rng = random.Random(seed_of("lhs", cell))
        for i, u in enumerate(_lhs(rng, count, 5)):
            cfg = config(shape=shape, **NO_INTERACTION)
            cfg.update(DEPENDENCY[dep])
            cfg.update(INTERACTION[inter])
            cfg.update(n=_log_int(u[0], 2, 12), W=_log_int(u[1], 1, 4),
                       D=_log_int(u[2], 1, 4), phi=round(2 * u[3], 2),
                       beta=round(math.exp(u[4] * math.log(10)), 2))
            # a handoff needs disjoint holder sets (n >= 2k) and a dependency
            # edge (D >= 2); otherwise XD/CD degenerate to ND (pilot3: n=3 or
            # D=1 gave zero handoffs)
            if dep in ("XD", "CD"):
                cfg["n"] = max(cfg["n"], 2 * cfg["k"])
                cfg["D"] = max(cfg["D"], 2)
            out.append(("situation", cell, cfg, seed_of("situation", cell, i)))
    return out


PRIMES = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73,
          79, 83, 89, 97, 101, 103]


def halton(count: int, dims: int, seed: int = 0) -> list[list[float]]:
    """Scrambled Halton sequence (random digit permutation per base)."""
    rng = random.Random(seed)
    perms = []
    for d in range(dims):
        base = PRIMES[d]
        perm = list(range(base))
        rest = perm[1:]
        rng.shuffle(rest)
        perms.append([0] + rest)
    out = []
    for i in range(1, count + 1):
        point = []
        for d in range(dims):
            base, perm, x, f, j = PRIMES[d], perms[d], 0.0, 1.0, i
            while j:
                f /= base
                x += f * perm[j % base]
                j //= base
            point.append(x)
        out.append(point)
    return out


def _pick(u: float, levels: list):
    return levels[min(len(levels) - 1, int(u * len(levels)))]


def global_config(u: list[float]) -> dict:
    """Continuous variables span their full range; categorical ones are uniform."""
    names = list(VARIABLES)
    v = dict(zip(names, u))
    return config(
        n=_log_int(v["n"], 2, 24), phi=round(4 * v["phi"], 2),
        r=round(math.exp(v["r"] * math.log(8)), 2),
        W=_log_int(v["W"], 1, 8), D=_log_int(v["D"], 1, 16),
        s=_pick(v["s"], [1, 2, 3, 4]), t=_pick(v["t"], [1, 2, 3]),
        shape=_pick(v["shape"], SHAPES), k=_pick(v["k"], [1, 2, "n/4", "n/2", "n"]),
        pattern=_pick(v["pattern"], VARIABLES["pattern"][1]), rho_x=round(v["rho_x"], 3),
        lam=round(v["lam"], 3), eta=_pick(v["eta"], [0, 3, 6, 12]),
        p_del=round(0.8 * v["p_del"], 3), K=_pick(v["K"], [0, 1, 2, 4, 8]),
        q=_pick(v["q"], [2, 3, 4]), delta=_pick(v["delta"], [0, 1, 2, 3]),
        trap_couple=round(v["trap_couple"], 3),
        n_res=_pick(v["n_res"], [0, 1, 2, 4]), c=_pick(v["c"], [1, 2, "inf"]),
        p_undo=round(0.3 * v["p_undo"], 3), p_irrev=round(0.5 * v["p_irrev"], 3),
        beta=round(math.exp(v["beta"] * math.log(10)), 2),
        FP=_pick(v["FP"], [0, 0, 0.1, 0.3, 0.5]), mode=_pick(v["mode"], ["permanent", "transient"]),
    )


def jobs_global(count: int = 10000):
    return [("global", f"g{i}", global_config(u), seed_of("global", i))
            for i, u in enumerate(halton(count, len(VARIABLES), seed=7))]


LAYERS = dict(ofat=jobs_ofat, grid=jobs_grid, situation=jobs_situation, global_=jobs_global)


__all__ = ["VARIABLES", "BASE", "LAYERS", "config", "seed_of", "GRIDS", "DEPENDENCY",
           "INTERACTION", "situation_cells", "halton", "global_config"]
