"""Parameterized random multi-robot STRIPS tasks.

A task is built from a configuration (see space.py) in six steps:
  1. a milestone skeleton: chain / in-tree / out-tree / DAG / cyclic;
  2. one producing label per milestone, or q mutually exclusive routes for a
     trap milestone (two started routes leave no continuation; a route has
     ``delta`` preparation steps between its switch and its finish);
  3. robot-local location requirements and shared resource tokens;
  4. capabilities: coverage k, assignment pattern, cross-robot ratio rho_x;
  5. a witness plan, then harmful deletes, consumption and undo labels that
     keep the witness valid;
  6. auxiliary facts, alternative achievers and distractors up to r * |V| labels.

Facts containing ``@`` are robot-local and grounded per holder.
Every action satisfies add & del = {} and add & pre = {}.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from examples.concurrency_discrimination.model import Action, Case

ROBOT = "@"


class GenerationError(RuntimeError):
    pass


def F(x: str) -> str:
    return f"P({x})"


def ground(fact: str, robot: int) -> str:
    return fact.replace(ROBOT, str(robot))


@dataclass(frozen=True)
class OpenCase(Case):
    """A Case that may be unsolvable (then it carries no witness)."""
    solvable: bool = True

    def __post_init__(self) -> None:
        if self.solvable:
            super().__post_init__()
            return
        if len({a.name for a in self.actions}) != len(self.actions):
            raise ValueError("duplicate action names")
        if any(a.add & a.delete for a in self.actions):
            raise ValueError("invalid action")
        if sorted({a.robot for a in self.actions}) != list(range(self.robots)):
            raise ValueError("noncontiguous robot IDs")


@dataclass
class Label:
    name: str
    kind: str  # milestone, trap, nav, res, undo, alt, distractor
    pre: set
    add: set
    delete: set
    holders: list = field(default_factory=list)
    base: int = 1


@dataclass
class Task:
    case: OpenCase
    durations: dict
    kinds: dict      # action name -> label kind
    labels: dict     # action name -> label name
    holders: dict    # label name -> sorted robot ids
    meta: dict


def resolve_k(k, n: int) -> int:
    if isinstance(k, str):
        k = {"n/4": n / 4, "n/2": n / 2, "n": n}[k]
    return max(1, min(n, int(round(k))))


# --------------------------------------------------------------------------- #
# 1. skeleton
# --------------------------------------------------------------------------- #
def skeleton(rng: random.Random, shape: str, W: int, D: int, s: int, cap: int):
    """Milestone layers and parents; parents always lie in lower layers."""
    layer: list[int] = []
    parents: list[list[int]] = []

    def new(level: int, ps=()) -> int:
        layer.append(level)
        parents.append(list(ps))
        return len(layer) - 1

    if shape == "chain":
        for _ in range(W):
            prev = None
            for level in range(D):
                prev = new(level, [] if prev is None else [prev])
    elif shape == "intree":
        queue = [new(D - 1) for _ in range(W)]
        while queue:
            node = queue.pop(0)
            if layer[node] == 0:
                continue
            fan = rng.randint(1, max(1, s)) if len(layer) < cap else 1
            for _ in range(fan):
                child = new(layer[node] - 1)
                parents[node].append(child)
                queue.append(child)
    elif shape == "outtree":
        w0 = max(1, math.ceil(W / 4))
        prev = [new(0) for _ in range(w0 if D > 1 else W)]
        for level in range(1, D):
            width = max(len(prev), round(w0 + (W - w0) * level / (D - 1)))
            order = prev[:]
            rng.shuffle(order)
            cur = []
            for i in range(width):
                p = order[i] if i < len(order) else rng.choice(prev)
                cur.append(new(level, [p]))
            prev = cur
    elif shape in ("dag", "cyclic"):
        by_level: list[list[int]] = []
        for level in range(D):
            width = W if level == D - 1 else max(1, round(W * rng.uniform(0.5, 1.5)))
            nodes = []
            for _ in range(width):
                if level == 0:
                    nodes.append(new(0))
                    continue
                cand = list(by_level[level - 1])
                if level >= 2 and rng.random() < 0.2:
                    cand += by_level[level - 2]
                fan = min(len(cand), rng.randint(1, max(1, s)))
                nodes.append(new(level, rng.sample(cand, fan)))
            by_level.append(nodes)
        if s > 1:
            used = {p for ps in parents for p in ps}
            for level in range(D - 1):
                for node in by_level[level]:
                    if node not in used:
                        target = rng.choice(by_level[level + 1])
                        parents[target].append(node)
                        used.add(node)
    else:
        raise ValueError(shape)
    return layer, parents


# --------------------------------------------------------------------------- #
# 4. capabilities
# --------------------------------------------------------------------------- #
class Capabilities:
    def __init__(self, rng: random.Random, n: int, k: int, pattern: str):
        self.rng, self.n, self.k, self.pattern = rng, n, k, pattern
        robots = list(range(n))
        rng.shuffle(robots)
        self.weights = {r: 1.0 for r in range(n)}
        if pattern == "zipf":
            self.weights = {r: 1.0 / (i + 1) for i, r in enumerate(robots)}
        self.generalists: list[int] = []
        self.specialists = list(range(n))
        if pattern == "generalist" and n >= 2:
            g = max(1, round(0.2 * n))
            self.generalists = sorted(robots[:g])
            self.specialists = sorted(robots[g:])
        self.blocks: list[list[int]] = []
        if pattern == "specialist":
            for i in range(0, n, k):
                self.blocks.append(robots[i:i + k])
            if len(self.blocks) > 1 and len(self.blocks[-1]) < k:
                last = self.blocks.pop()
                self.blocks[-1] = self.blocks[-1] + last
            self.block_of = {r: b for b, rs in enumerate(self.blocks) for r in rs}

    def _weighted(self, pool: list[int], count: int) -> list[int]:
        pool, out = list(pool), []
        while pool and len(out) < count:
            total = sum(self.weights[r] for r in pool)
            x = self.rng.random() * total
            for r in pool:
                x -= self.weights[r]
                if x <= 0:
                    break
            out.append(r)
            pool.remove(r)
        return out

    def choose(self, prefer=None, avoid=frozenset()) -> tuple[list[int], int]:
        """Holders of one label and the robot that runs it in the witness."""
        rng, k = self.rng, self.k
        if self.pattern == "specialist":
            if prefer is not None:
                block = self.block_of[prefer]
            else:
                free = [b for b, rs in enumerate(self.blocks) if not set(rs) & avoid]
                block = rng.choice(free or list(range(len(self.blocks))))
            holders = sorted(self.blocks[block])
            primary = prefer if prefer is not None else rng.choice(holders)
            return holders, primary
        base = self.specialists or list(range(self.n))
        holders = [] if prefer is None else [prefer]
        pool = [r for r in base if r not in avoid and r not in holders]
        holders += self._weighted(pool, k - len(holders))
        if len(holders) < k:
            rest = [r for r in base if r not in holders]
            holders += self._weighted(rest, k - len(holders))
        if not holders:
            holders = [rng.choice(base)]
        primary = holders[0]
        for g in self.generalists:
            if g not in holders and rng.random() < 0.5:
                holders.append(g)
        return sorted(holders), primary


# --------------------------------------------------------------------------- #
# build
# --------------------------------------------------------------------------- #
def _location_graph(rng: random.Random, eta: int) -> dict[int, list[int]]:
    adj = {x: set() for x in range(eta)}
    for x in range(eta):
        y = (x + 1) % eta
        if y != x:
            adj[x].add(y)
            adj[y].add(x)
    for _ in range(eta // 2):
        x, y = rng.sample(range(eta), 2) if eta >= 2 else (0, 0)
        if x != y:
            adj[x].add(y)
            adj[y].add(x)
    return {x: sorted(v) for x, v in adj.items()}


def _path(adj: dict[int, list[int]], a: int, b: int) -> list[int]:
    prev, frontier = {a: None}, [a]
    while frontier and b not in prev:
        nxt = []
        for x in frontier:
            for y in adj[x]:
                if y not in prev:
                    prev[y] = x
                    nxt.append(y)
        frontier = nxt
    out, cur = [], b
    while cur != a:
        out.append(cur)
        cur = prev[cur]
    return out[::-1]


def relaxed_reachable(actions, start, goal) -> bool:
    reached = set(start)
    remaining = list(actions)
    changed = True
    while changed and not goal <= reached:
        changed = False
        keep = []
        for a in remaining:
            if a.pre <= reached:
                if not a.add <= reached:
                    reached |= a.add
                    changed = True
            else:
                keep.append(a)
        remaining = keep
    return goal <= reached


def build(cfg: dict, seed: int) -> Task:
    rng = random.Random(seed)
    n = int(cfg["n"])
    k = resolve_k(cfg["k"], n)
    shape = cfg["shape"]
    W, D, s, t = int(cfg["W"]), int(cfg["D"]), int(cfg["s"]), int(cfg["t"])
    p_undo, p_irrev = cfg["p_undo"], cfg["p_irrev"]
    if shape == "cyclic":
        p_undo, p_irrev = max(p_undo, 0.5), max(p_irrev, 0.5)
    q = int(cfg["q"])
    delta = int(cfg["delta"])

    layer, parents = skeleton(rng, shape, W, D, s, cap=3 * W * D)
    N = len(layer)
    consumers = [[] for _ in range(N)]
    for i, ps in enumerate(parents):
        for p in ps:
            consumers[p].append(i)
    sinks = [i for i in range(N) if not consumers[i]]
    goal = {F(f"m{i}") for i in sinks}
    start: set[str] = set()
    pre_of: dict[int, set] = {}
    for i in range(N):
        if parents[i]:
            pre_of[i] = {F(f"m{p}") for p in parents[i]}
        else:
            start.add(F(f"raw{i}"))
            pre_of[i] = {F(f"raw{i}")}

    K = min(int(cfg["K"]), N) if q <= n else 0
    traps = set(rng.sample(range(N), K)) if K else set()

    eta, lam = int(cfg["eta"]), cfg["lam"]
    use_loc = eta > 0 and lam > 0
    loc = {i: rng.randrange(eta) for i in range(N)
           if use_loc and i not in traps and rng.random() < lam}
    cap_c = cfg["c"]
    n_res = int(cfg["n_res"]) if cap_c != "inf" else 0
    res = {i: rng.randrange(n_res) for i in range(N)
           if n_res and i not in traps and rng.random() < 0.3}

    caps = Capabilities(rng, n, k, cfg["pattern"])
    labels: dict[str, Label] = {}
    produced_by: dict[int, list[str]] = {}
    primary: dict[str, int] = {}

    def add_label(lab: Label) -> Label:
        if lab.name in labels:
            raise GenerationError(f"duplicate label {lab.name}")
        if lab.add & lab.delete or lab.add & lab.pre:
            raise GenerationError(f"invalid label {lab.name}")
        lab.base = rng.choice((1, 2))
        labels[lab.name] = lab
        return lab

    # affinity: every weakly connected component runs on one holder set (ND/ID)
    comp_holders: dict[int, tuple[list[int], int]] = {}
    comp = list(range(N))

    def find(x: int) -> int:
        while comp[x] != x:
            comp[x] = comp[comp[x]]
            x = comp[x]
        return x
    for i, ps in enumerate(parents):
        for p in ps:
            comp[find(i)] = find(p)

    order_nodes = sorted(range(N), key=lambda i: (layer[i], i))
    witness_robot: dict[int, int] = {}
    last_routes: list = []
    rho_x = cfg["rho_x"]
    for i in order_nodes:
        par_labels = [produced_by[p][-1] for p in parents[i]]
        if cfg.get("affinity"):
            root = find(i)
            if root not in comp_holders:
                comp_holders[root] = caps.choose()
            holders, prim = comp_holders[root]
        elif parents[i] and rng.random() < rho_x:
            avoid = frozenset(r for name in par_labels for r in labels[name].holders)
            holders, prim = caps.choose(avoid=avoid)
        elif parents[i]:
            holders, prim = caps.choose(prefer=witness_robot[rng.choice(parents[i])])
        else:
            holders, prim = caps.choose()
        witness_robot[i] = prim
        if i not in traps:
            pre = set(pre_of[i])
            if i in loc:
                pre.add(F(f"at_r{ROBOT}_l{loc[i]}"))
            if i in res:
                pre.add(F(f"hold_r{ROBOT}_k{res[i]}"))
            add_label(Label(f"m{i}", "milestone", pre, {F(f"m{i}")}, set(), holders))
            primary[f"m{i}"] = prim
            produced_by[i] = [f"m{i}"]
            continue
        used = set(holders)
        routes = []
        # trap coupling: reuse the route holders of the previous trap, so one
        # robot runs the Change of several traps and the next leader Change can
        # be pending on a busy robot (the case the progress test exists for)
        couple = cfg.get("trap_couple", 0)
        reuse = last_routes if couple and last_routes and rng.random() < couple else None
        route_caps = []
        for j in range(q):
            if reuse is not None and j < len(reuse):
                holders, prim = reuse[j]
                used |= set(holders)
            elif j:
                holders, prim = caps.choose(avoid=frozenset(used))
                used |= set(holders)
            route_caps.append((holders, prim))
            switch_off, switch_on = F(f"off{i}_{j}"), F(f"on{i}_{j}")
            start.add(switch_off)
            names = [f"chg{i}_{j}"]
            add_label(Label(names[0], "trap", {switch_off}, {switch_on}, {switch_off}, holders))
            last = switch_on
            for h in range(1, delta + 1):
                fact = F(f"pp{i}_{j}_{h}")
                names.append(f"prep{i}_{j}_{h}")
                add_label(Label(names[-1], "trap", {last}, {fact}, set(), holders))
                last = fact
            others = {F(f"off{i}_{l}") for l in range(q) if l != j}
            names.append(f"fin{i}_{j}")
            add_label(Label(names[-1], "trap", set(pre_of[i]) | {last} | others,
                            {F(f"m{i}")}, set(), holders))
            for name in names:
                primary[name] = prim
            routes.append(names)
        last_routes = route_caps
        produced_by[i] = routes[0]
        witness_robot[i] = primary[routes[0][0]]

    # robot-local labels: navigation and resource tokens
    adj = _location_graph(rng, eta) if loc else {}
    home = {r: rng.randrange(eta) for r in range(n)} if loc else {}
    if loc:
        movers = sorted({r for i in loc for r in labels[f"m{i}"].holders})
        for r in movers:
            start.add(ground(F(f"at_r{ROBOT}_l{home[r]}"), r))
        for x, ys in adj.items():
            for y in ys:
                at_x, at_y = F(f"at_r{ROBOT}_l{x}"), F(f"at_r{ROBOT}_l{y}")
                add_label(Label(f"go{x}_{y}", "nav", {at_x}, {at_y}, {at_x}, movers))
    for kk in sorted(set(res.values())):
        users = sorted({r for i, rk in res.items() if rk == kk for r in labels[f"m{i}"].holders})
        hold = F(f"hold_r{ROBOT}_k{kk}")
        for tok in range(int(cap_c)):
            free, mine = F(f"free{kk}_{tok}"), F(f"tok_r{ROBOT}_k{kk}_{tok}")
            start.add(free)
            add_label(Label(f"grab{kk}_{tok}", "res", {free}, {hold, mine}, {free}, users))
            add_label(Label(f"rel{kk}_{tok}", "res", {mine}, {free}, {mine, hold}, users))

    # 5. witness plan (random topological interleaving)
    pos = dict(home)
    steps: list[tuple[str, int]] = []
    done: set[int] = set()
    ready = [i for i in range(N) if not parents[i]]
    while ready:
        i = ready.pop(rng.randrange(len(ready)))
        done.add(i)
        r = witness_robot[i]
        if i in traps:
            steps += [(name, primary[name]) for name in produced_by[i]]
        else:
            if i in res:
                steps.append((f"grab{res[i]}_0", r))
            if i in loc:
                cur = pos[r]
                for nxt in _path(adj, cur, loc[i]):
                    steps.append((f"go{cur}_{nxt}", r))
                    cur = nxt
                pos[r] = cur
            steps.append((f"m{i}", r))
            if i in res:
                steps.append((f"rel{res[i]}_0", r))
        for c in consumers[i]:
            if c not in done and c not in ready and all(p in done for p in parents[c]):
                ready.append(c)
    if len(done) != N:
        raise GenerationError("skeleton is not acyclic")

    # consumption (irreversible progress) and harmful deletes
    finishers = {produced_by[i][-1]: i for i in range(N)}
    for name, i in finishers.items():
        lab = labels[name]
        for p in parents[i]:
            if consumers[p] == [i] and F(f"m{p}") not in goal and rng.random() < p_irrev:
                lab.delete.add(F(f"m{p}"))
        if not parents[i] and rng.random() < p_irrev:
            lab.delete.add(F(f"raw{i}"))
    grounded_pre = [{ground(f, r) for f in labels[name].pre} for name, r in steps]
    protected = ("P(off", "P(on", "P(pp", "P(free", "P(tok", "P(hold", "P(at_")
    for idx, (name, r) in enumerate(steps):
        lab = labels[name]
        if lab.kind not in ("milestone", "trap") or name not in finishers:
            continue
        if rng.random() >= cfg["p_del"]:
            continue
        earlier = set().union(*grounded_pre[:idx]) if idx else set()
        later = set().union(*grounded_pre[idx + 1:]) if idx + 1 < len(steps) else set()
        cand = sorted(f for f in earlier - later - goal - lab.pre - lab.add - lab.delete
                      if not f.startswith(protected))
        if cand:
            lab.delete.add(rng.choice(cand))
    for name, i in finishers.items():
        lab = labels[name]
        restore = {f for f in lab.delete if ROBOT not in f}
        if restore and rng.random() < p_undo:
            holders, _ = caps.choose()
            add_label(Label(f"u{i}", "undo", {F(f"m{i}")}, restore, {F(f"m{i}")}, holders))

    # 6. auxiliary facts, alternatives, distractors
    templates = set(start) | goal
    for lab in labels.values():
        templates |= lab.pre | lab.add | lab.delete
    v_struct = len(templates)
    aux = [F(f"x{j}") for j in range(round(cfg["phi"] * v_struct))]
    start |= {x for x in aux if rng.random() < 0.5}
    if t > 1 and aux:
        for name in finishers:
            lab = labels[name]
            free = [x for x in aux if x not in lab.pre and x not in lab.delete]
            lab.add |= set(rng.sample(free, min(t - 1, len(free))))
    v_total = v_struct + len(aux)
    label_cap = int(cfg.get("label_cap", 400))
    m_target = round(cfg["r"] * v_total)
    extras = max(0, min(m_target, label_cap) - len(labels))
    n_alt = round(cfg.get("alt_frac", 0.4) * extras)
    milestones = [F(f"m{i}") for i in range(N)]
    raws = [F(f"raw{i}") for i in range(N) if not parents[i]]
    pool = milestones + raws + aux
    # Alternatives keep the depth: an alternative achiever of milestone i needs
    # milestones of layer[i]-1 (raws for layer 0) and every trap parent of i, so
    # it never shortcuts D and never bypasses a trap.  Distractors add auxiliary
    # facts only; without auxiliary facts every extra label is an alternative.
    by_layer: dict[int, list[int]] = {}
    for p in range(N):
        by_layer.setdefault(layer[p], []).append(p)
    alt_targets = [i for i in range(N) if i not in traps]
    for j in range(extras):
        if (j < n_alt or not aux) and alt_targets:
            i = rng.choice(alt_targets)
            if layer[i] == 0:
                below = raws
            else:
                below = [F(f"m{p}") for p in by_layer[layer[i] - 1]]
            pre = set(rng.sample(below, min(len(below), rng.randint(1, max(1, s)))))
            pre |= {F(f"m{p}") for p in parents[i] if p in traps}
            if len(pre) < s and aux:
                pre |= set(rng.sample(aux, min(len(aux), s - len(pre))))
            pre.discard(F(f"m{i}"))
            add = {F(f"m{i}")}
            free = [x for x in aux if x not in pre]
            add |= set(rng.sample(free, min(t - 1, len(free))))
            kind, name = "alt", f"a{j}"
        elif aux:
            pre = set(rng.sample(pool, min(len(pool), rng.randint(1, s))))
            cand = [x for x in aux if x not in pre]
            add = set(rng.sample(cand, min(len(cand), rng.randint(1, t))))
            if not add:
                continue
            kind, name = "distractor", f"d{j}"
        else:
            continue
        delete = set()
        if rng.random() < cfg["p_del"]:
            cand = [x for x in pool if x not in pre and x not in add]
            if cand:
                delete.add(rng.choice(cand))
        holders, _ = caps.choose()
        add_label(Label(name, kind, pre, add, delete, holders))

    solvable = not cfg.get("unsolvable")
    removed = None
    if not solvable:
        cand = list(range(N))
        rng.shuffle(cand)
        cand.sort(key=lambda i: i not in sinks)
        for i in cand:
            fact = F(f"m{i}")
            drop = {name for name, lab in labels.items()
                    if fact in lab.add and lab.kind != "distractor"}
            trial = {}
            for name, lab in labels.items():
                if name in drop:
                    continue
                if fact in lab.add:
                    if lab.add == {fact}:
                        drop.add(name)
                        continue
                    lab = Label(lab.name, lab.kind, lab.pre, lab.add - {fact}, lab.delete,
                                lab.holders, lab.base)
                trial[name] = lab
            acts = _ground(trial, rng)[0]
            if not relaxed_reachable(acts, frozenset(start), frozenset(goal)):
                labels, removed = trial, sorted(drop)
                break
        if removed is None:
            raise GenerationError("no capability removal makes the task unsolvable")

    held = {r for lab in labels.values() if lab.kind not in ("nav", "res") for r in lab.holders}
    spare = [lab for lab in labels.values() if lab.kind in ("alt", "distractor", "undo")]
    fallback = ([labels[f] for f in finishers if f in labels]
                or [lab for lab in labels.values() if lab.kind not in ("nav", "res")]
                or list(labels.values()))
    for r in range(n):
        if r not in held:
            if not (spare or fallback):
                raise GenerationError("no label left to give an idle robot")
            lab = rng.choice(spare or fallback)
            lab.holders = sorted(set(lab.holders) | {r})

    actions, durations, kinds, names = _ground(labels, rng, cfg.get("beta", 1.0), n)
    witness = tuple(f"Step(r{r},{name})" for name, r in steps) if solvable else ()
    try:
        case = OpenCase(f"mr_s{seed}", tuple(actions), frozenset(start), frozenset(goal),
                        witness, frozenset(start), "mr_bench generator", solvable)
    except ValueError as error:
        raise GenerationError(str(error)) from error
    meta = dict(
        milestones=N, sinks=len(sinks), traps=len(traps), trap_feasible=q <= n,
        loc_labels=len(loc), res_labels=len(res), eta_used=eta if loc else 0,
        labels=len(labels), actions=len(actions), v_struct=v_struct, aux=len(aux),
        v_total=v_total, m_target=m_target, capped=m_target > label_cap,
        k=k, witness_len=len(steps), removed=removed, solvable=solvable,
        kinds={kd: sum(1 for lab in labels.values() if lab.kind == kd)
               for kd in ("milestone", "trap", "nav", "res", "undo", "alt", "distractor")},
    )
    holders = {name: sorted(set(lab.holders)) for name, lab in labels.items()}
    return Task(case, durations, kinds, names, holders, meta)


def _ground(labels: dict, rng: random.Random, beta: float = 1.0, n: int = 0):
    speed = {r: math.exp(rng.uniform(0.0, math.log(max(1.0, beta)))) for r in range(n)}
    actions, durations, kinds, names = [], {}, {}, {}
    for name, lab in labels.items():
        for r in sorted(set(lab.holders)):
            a = Action(f"Step(r{r},{name})", r,
                       frozenset(ground(f, r) for f in lab.pre),
                       frozenset(ground(f, r) for f in lab.add),
                       frozenset(ground(f, r) for f in lab.delete))
            actions.append(a)
            if n:
                durations[a.name] = max(1, round(lab.base * speed[r]))
            kinds[a.name] = lab.kind
            names[a.name] = name
    return actions, durations, kinds, names


__all__ = ["build", "Task", "OpenCase", "GenerationError", "relaxed_reachable", "resolve_k"]
