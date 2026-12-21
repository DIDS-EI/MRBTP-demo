"""btp_adapter.py —— 规划侧适配层：**复用 ``core/btp``**，只补齐论文口径的差异。

方案 A 的核心：不再在 ``repro/`` 里重新实现 Algorithm 1/2 和 Eq.(6)-(8)，
而是把 ``core/btp`` 当作唯一算法来源：

===========================  ==========================================
论文 / 复现需求              复用的 ``core/btp`` 组件
===========================  ==========================================
动作模型                     ``PlanningAction``（``repro.core.Action`` 是其子类）
Algorithm 1 一步展开          ``PlanningAgent.one_step_expand``
                              （cost 模式下累计代价由本层在入堆时累加）
``is_consequence`` 剪枝       ``PlanningAgent.is_consequence``
``has_no_subset`` 剪枝        ``PlanningAgent.has_no_subset``（快照语义适配见下）
MR-BTP / Optimal MR-BTP      ``MABTP`` / ``MAOBTP``（本模块继承并覆盖搜索循环）
Eq.(6)-(8) 子树折叠          ``CompositeActionPlanner.plan_sub_bt_from_filtered_actions``
子树一致性检查               ``CABTP``（由上面的 Planner 内部调用）
EC / PT 统计                 ``MABTP.record_expanded_num`` / ``expanded_time``
===========================  ==========================================

只覆盖了三处「论文口径 vs demo 默认」的差异，且都写在子类里：

1. **终止条件**：论文 Alg.2 line 10 是 ``HasSubSet(s0, Cnew)``（新生成前提里出现
   s0 的子集就立即返回），而 ``MABTP.planning:72`` / ``MAOBTP.bfs_planning:188``
   只对**弹出**的条件判 ``start >= condition``。
2. **去重 + 严格子集剪枝**：``MABTP.planning:68`` 直接把 premise ``+=`` 进队列且无
   去重；这里加 ``pushed`` 去重与 ``CE`` 严格子集剪枝，让 60s 约束下的
   25 任务 × 9 配置实验可控。
3. **快照式 ``has_no_subset``**：``core/btp`` 在一次展开中边遍历边把新 premise
   写进 ``expanded_condition_dict``；复现实验沿用的是「本次展开用进入时的 CE
   快照」。用 ``_SnapshotMixin`` 覆盖该谓词即可，其余全部复用父类。

产出去向有两条：

* ``PlanResult.bt_list`` —— 自建的纯符号
  ``Fallback/Sequence/Condition/Action`` 树，供 ``repro.core.simulate``
  对照执行器 / ``selftest.py`` 使用；
* ``PlanResult.btml_list`` —— ``core/btp`` 的 ``PlanningAgent.create_btml()``
  产出的 ``BTML``，交给 ``repro.legacy_runtime`` 构造真实 py_trees
  ``BehaviorTree`` 并 ``bind_bt``（**五个实验脚本走这条**）。
  cost=0 的 LLM 子树 premise 会打上 ``composition_action_flag``，使
  ``create_anytree()`` 生成 ``IsSelfTask`` / ``SelfAcceptTask`` / ``FinishTask``
  分支，运行时由 ``sub_btml_dict`` 展开成递归 tick 的子树。
"""
from __future__ import annotations

import heapq
import itertools
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from core.btp.base.planning_agent import PlanningAgent
from core.btp.base.planning_condition import PlanningCondition
from core.btp.multi_robot_basic import MABTP
from core.btp.multi_robot_optimal import MAOBTP
from core.btp.rank_chain import check_planner
from core.utils.composite_action_tools import CompositeActionPlanner

from .core import (Action, Act, Cond, Fall, PlanResult, Seq, _find_cond)

Condition = frozenset
ConflictFn = Optional[Callable[[Condition], bool]]


# --------------------------------------------------------------------------- #
# 1. env 适配器：core/btp 的 PlanningAgent 通过 env.check_conflict 做互斥检查
# --------------------------------------------------------------------------- #
class _ConflictEnv:
    """把复现里的 ``conflict_fn`` 适配成 ``core/btp`` 期望的 env 契约。"""

    def __init__(self, conflict_fn: ConflictFn = None):
        self.conflict_fn = conflict_fn

    def check_conflict(self, premise_condition) -> bool:
        if self.conflict_fn is None:
            return False
        return bool(self.conflict_fn(frozenset(premise_condition)))


# --------------------------------------------------------------------------- #
# 2. 快照语义适配：一次展开内 has_no_subset 只看进入时的 CE 快照
# --------------------------------------------------------------------------- #
class _SnapshotMixin:
    _subset_snapshot: frozenset = frozenset()

    def has_no_subset(self, condition) -> bool:
        return not any(e <= condition for e in self._subset_snapshot)


class _PaperPlanningAgent(_SnapshotMixin, PlanningAgent):
    """复用 ``PlanningAgent.one_step_expand``，仅覆盖剪枝谓词为快照语义。

    FIFO 与 cost 两种模式都用它：``CostAwarePlanningAgent`` 只把累计代价塞进
    ``CondCostPair``，且以 ``expanded_condition_dict[ca]`` 作索引——当多个
    不同动作产生同一个前提 ca 时，索引会覆盖、丢失动作名，导致 BT 分支错位。
    ``PlanningAgent`` 返回的每个 ``PlanningCondition`` 都自带 ``action``，
    而累计代价由本适配层在入堆时自行累加（等价于 MAOBTP 的做法）。
    """


# --------------------------------------------------------------------------- #
# 3. 把 core/btp 的展开结果挂到自建的纯符号行为树上
# --------------------------------------------------------------------------- #
def _attach_expansion(tree: Fall, cond: Condition,
                      ca_actions: Sequence[Tuple[Condition, Action]]) -> bool:
    """Algorithm 1 的 in-tree / cross-tree 挂载（与 core/btp 的展开结果同步）。

    ``core/btp`` 负责算出 Cnew，这里只负责把它变成执行器能 tick 的
    ``Fallback(Condition(c), Sequence(Condition(ca), Action(a)) ...)`` 结构。
    """
    if not ca_actions:
        return False
    kids = [Cond(cond)]
    kids.extend(Seq([Cond(ca), Act(a)]) for ca, a in ca_actions)
    tnew = Fall(kids)
    hit = _find_cond(tree, cond)
    if hit is not None and hit[1] is not None:
        _, parent, idx = hit
        parent.children[idx] = tnew
    else:
        tree.children.append(tnew)
    return True


def _expand_compute(agent, cond: Condition,
                    name2act: Dict[str, Action]) -> List[Tuple[Condition, Action, float]]:
    """只做「展开计算」：更新 agent 的 PlanningCondition 图并返回 triples。

    与 ``_expand_agent`` 的差异是它不把结果挂到纯符号行为树，因此同类型
    机器人（相同动作集）可以共享这一步，只做一次回归/剪枝/冲突判定。
    """
    agent._subset_snapshot = frozenset(agent.expanded_condition_dict.keys())
    expanded = agent.one_step_expand(cond)
    triples = []
    for pc in expanded:
        a = name2act[pc.action]
        # composite（LLM 子树）标记：让 core/btp 的 create_anytree() 生成
        # IsSelfTask / SelfAcceptTask / FinishTask 分支，供真实 py_trees 执行时
        # 挂载 sub_btml 子树并参与 subtask chain。
        if a.cost == 0:
            pc.composition_action_flag = True
            pc.sub_goal = cond & frozenset(a.add)
            pc.sub_del = frozenset(a.del_set)
        triples.append((pc.condition_set, a, a.cost))
    return triples


def _expand_agent(agent, i: int, cond: Condition,
                  name2act: Dict[str, Action],
                  roots: List[Fall]) -> List[Tuple[Condition, Action, float]]:
    """调用 ``core/btp`` 的 Algorithm 1，返回 [(ca, action, action_cost), ...]。"""
    triples = _expand_compute(agent, cond, name2act)
    _attach_expansion(roots[i], cond, [(ca, a) for ca, a, _ in triples])
    return triples


# --------------------------------------------------------------------------- #
# 4. 论文版搜索循环（覆盖 MABTP.planning / MAOBTP.bfs_planning）
# --------------------------------------------------------------------------- #
def _paper_search(planner, goal, action_lists, *, conflict_fn: ConflictFn,
                  cost_aware: bool, max_time: float, max_expansions: int,
                  prune_subset: bool = True):
    """Alg.2 的差异部分：Cnew 提前终止 + pushed 去重 + CE 严格子集剪枝。

    展开本身完全委托给 ``core/btp`` 的 PlanningAgent；其余状态（
    ``planned_agent_list`` / ``record_expanded_num`` / ``expanded_time``）
    沿用父类字段，避免重复维护。
    """
    # Passive observer injected by the diagnosis driver. Default path has no
    # observer at all, so no counters, traces or normalization are constructed.
    diagnostics = getattr(planner, "diagnostics", None)
    t0 = time.perf_counter()
    goal = frozenset(goal)
    start = frozenset(planner.start)
    n = len(action_lists)
    env = _ConflictEnv(conflict_fn)
    agents = [_PaperPlanningAgent(al, goal, id=i, verbose=planner.verbose, env=env)
              for i, al in enumerate(action_lists)]
    planner.planned_agent_list = agents
    if diagnostics is not None:
        for agent in agents:
            agent._expansion_observer = diagnostics
    regression_cache = getattr(planner, "regression_cache", None)
    if regression_cache is not None:
        for agent in agents:
            agent._regression_cache = regression_cache
    name2act: List[Dict[str, Action]] = [{a.name: a for a in al} for al in action_lists]
    roots = [Fall([Cond(goal)]) for _ in range(n)]

    if cost_aware:
        counter = itertools.count()
        heap: List[Tuple[float, int, Condition]] = [(0, next(counter), goal)]
        fifo: List[Tuple[int, Condition]] = []
    else:
        heap = []
        fifo = [(0, goal)]
    cursor = 0
    pushed: Set[Condition] = {goal}
    ce: Set[Condition] = set()
    if diagnostics is not None:
        diagnostics.on_frontier_init(live=1, storage=1)

    ec = 0
    solved = False
    timed_out = False
    planner.goal = goal
    planner.expansion_order = {}

    while (bool(heap) if cost_aware else cursor < len(fifo)):
        if cost_aware:
            cost, _, cond = heapq.heappop(heap)
        else:
            _, cond = fifo[cursor]
            cursor += 1
            cost = 0

        if diagnostics is not None:
            diagnostics.on_popped(cond)

        # 论文 line 7：∃ c' ∈ CE, c' ⊂ c（严格子集）→ prune
        if prune_subset and any(c0 < cond for c0 in ce):
            if diagnostics is not None:
                diagnostics.on_global_pruned(cond)
            continue
        # c ⊆ s0 → 找到解
        if cond <= start:
            solved = True
            if diagnostics is not None:
                diagnostics.on_solved_by_start(cond)
            break

        ec += 1
        planner.expansion_order.setdefault(cond, len(planner.expansion_order))
        if diagnostics is not None:
            diagnostics.on_ec(ec)
        for i, agent in enumerate(agents):
            if diagnostics is not None:
                diagnostics.on_agent_expand(i, cond)
            triples = _expand_agent(agent, i, cond, name2act[i], roots)
            for ca, _a, a_cost in triples:
                ce.add(ca)
                if diagnostics is not None:
                    diagnostics.on_enqueue_request(ca)
                # 论文 Alg.2 line 10-11：∃ c' ∈ Cnew, c' ⊆ s0 → 立即返回
                if ca <= start:
                    solved = True
                    if diagnostics is not None:
                        diagnostics.on_solved_by_cnew(ca)
                if ca in pushed:
                    if diagnostics is not None:
                        diagnostics.on_enqueue_duplicate(ca)
                    continue
                pushed.add(ca)
                new_cost = cost + a_cost if cost_aware else 0
                if cost_aware:
                    heapq.heappush(heap, (new_cost, next(counter), ca))
                else:
                    fifo.append((0, ca))
                if diagnostics is not None:
                    live = len(heap) if cost_aware else len(fifo) - cursor
                    storage = len(heap) if cost_aware else len(fifo)
                    diagnostics.on_enqueued(ca, live, storage)

        if solved:
            break
        if ec >= max_expansions or (time.perf_counter() - t0) > max_time:
            timed_out = True
            break

    if diagnostics is not None:
        diagnostics.on_termination(
            "solved" if solved else ("time_limit" if timed_out else "exhausted_unsolved")
        )
        diagnostics.set_tree(roots)

    planner.record_expanded_num = ec
    planner.expanded_time = time.perf_counter() - t0
    check_planner(planner, start=start, solved=solved)
    # core/btp 的 PlanningCondition 图 → BTML/AnyTreeNode，供
    # core.behavior_tree.BehaviorTree 构造真实 py_trees 树（legacy_runtime 用）。
    btml_list = []
    for ag in agents:
        ag.create_btml()          # PlanningAgent.create_btml 只填 self.btml，不返回
        btml_list.append(ag.btml)
    return PlanResult(
        bt_list=roots,
        expanded_num=ec,
        planning_time=planner.expanded_time,
        solved=solved,
        timed_out=timed_out,
        btml_list=btml_list,
    )


class PaperMABTP(MABTP):
    """``MABTP`` + 论文 Alg.2 语义（FIFO，无 composite）。"""

    def planning(self, goal, action_lists) -> PlanResult:
        return _paper_search(
            self, goal, action_lists,
            conflict_fn=getattr(self.env, "conflict_fn", None),
            cost_aware=False,
            max_time=self.max_time_limit,
            max_expansions=self.max_expansions,
            prune_subset=self.prune_subset,
        )


class PaperMAOBTP(MAOBTP):
    """``MAOBTP`` + 论文 Alg.2 语义（cost 优先堆，子树 cost=0 优先）。"""

    def bfs_planning(self, goal, action_lists, single_expand: bool = False) -> PlanResult:
        del single_expand  # 论文不划分「单 agent 展开」，恒由全体机器人展开
        return _paper_search(
            self, goal, action_lists,
            conflict_fn=getattr(self.env, "conflict_fn", None),
            cost_aware=True,
            max_time=self.max_time_limit,
            max_expansions=self.max_expansions,
            prune_subset=self.prune_subset,
        )


# --------------------------------------------------------------------------- #
# 5. 公开 API（签名与重构前完全一致，实验脚本无需改动）
# --------------------------------------------------------------------------- #
def plan(
    goal: Iterable[str],
    start: Iterable[str],
    action_lists: Sequence[Sequence[Action]],
    *,
    conflict_fn: ConflictFn = None,
    cost_aware: bool = False,
    max_time: float = 60.0,
    max_expansions: int = 200_000,
    prune_subset: bool = True,
    diagnostics=None,
    memo_mode: str = "off",
) -> PlanResult:
    """论文 Algorithm 2：走 ``core/btp`` 的 MABTP / MAOBTP 子类。

    ``diagnostics`` 是可选的被动观测器，默认 None 时原有行为逐字不变。
    ``memo_mode='regression_exact'`` 在单次 plan 内、全体 agent 间共享一个
    精确 grounded 回归缓存；每次调用都新建空缓存，不跨任务、不跨进程复用。
    """
    if memo_mode not in ("off", "regression_exact"):
        raise ValueError(f"unknown memo_mode={memo_mode!r}")
    cls = PaperMAOBTP if cost_aware else PaperMABTP
    planner = cls(
        verbose=False,
        start=frozenset(start),
        env=_ConflictEnv(conflict_fn),
        max_time_limit=max_time,
    )
    planner.diagnostics = diagnostics
    planner.regression_cache = {} if memo_mode == "regression_exact" else None
    planner.max_expansions = max_expansions
    planner.prune_subset = prune_subset
    if cost_aware:
        return planner.bfs_planning(frozenset(goal), action_lists)
    return planner.planning(frozenset(goal), action_lists)


# --------------------------------------------------------------------------- #
# 6. R1 最小原型：同类型机器人共享展开结构，具体输出逐机器人独立
# --------------------------------------------------------------------------- #
def _action_set_key(action_list) -> tuple:
    """动作集指纹：只有动作集完全一致的机器人才共享展开。

    覆盖 name/pre/add/del_set/cost，避免把「add/del 相同但 pre 不同」的动作
    误判为可共享（沿用精确回归 key 的同一保守口径）。
    """
    return tuple(sorted(
        (a.name, tuple(sorted(a.pre)), tuple(sorted(a.add)),
         tuple(sorted(a.del_set)), a.cost)
        for a in action_list))


def _paper_search_shared(planner, goal, action_lists, *, conflict_fn,
                         cost_aware, max_time, max_expansions, prune_subset=True):
    """R1 最小原型搜索：与 ``_paper_search`` 搜索顺序/剪枝/入队完全一致。

    唯一差异是去冗余：
    - 动作集相同的机器人共享同一个 ``expanded_condition_dict`` 与
      ``goal_condition``（不可变规划结构复用一次）；
    - 每个条件对每组只做一次 ``one_step_expand``（回归/子集/冲突判定）；
    - 纯符号行为树 ``roots[i]`` 与 BTML 仍逐机器人独立构造（具体输出）。

    因此搜索边界（EC / pushed / ce / fifo）与 ``_paper_search`` 逐位一致，
    只是把 O(n) 的重复展开计算降到 O(组数)。
    """
    diagnostics = getattr(planner, "diagnostics", None)
    t0 = time.perf_counter()
    goal = frozenset(goal)
    start = frozenset(planner.start)
    n = len(action_lists)
    env = _ConflictEnv(conflict_fn)
    agents = [_PaperPlanningAgent(al, goal, id=i, verbose=planner.verbose, env=env)
              for i, al in enumerate(action_lists)]
    planner.planned_agent_list = agents

    # 分组：同动作集的机器人共享规划图。
    group_keys: List[tuple] = []
    representative: Dict[tuple, _PaperPlanningAgent] = {}
    for i, agent in enumerate(agents):
        key = _action_set_key(action_lists[i])
        group_keys.append(key)
        rep = representative.get(key)
        if rep is None:
            representative[key] = agent
        else:
            agent.expanded_condition_dict = rep.expanded_condition_dict
            agent.goal_condition = rep.goal_condition

    if diagnostics is not None:
        for agent in agents:
            agent._expansion_observer = diagnostics
    regression_cache = getattr(planner, "regression_cache", None)
    if regression_cache is not None:
        for agent in agents:
            agent._regression_cache = regression_cache
    name2act: List[Dict[str, Action]] = [{a.name: a for a in al} for al in action_lists]
    roots = [Fall([Cond(goal)]) for _ in range(n)]

    if cost_aware:
        counter = itertools.count()
        heap: List[Tuple[float, int, Condition]] = [(0, next(counter), goal)]
        fifo: List[Tuple[int, Condition]] = []
    else:
        heap = []
        fifo = [(0, goal)]
    cursor = 0
    pushed: Set[Condition] = {goal}
    ce: Set[Condition] = set()
    if diagnostics is not None:
        diagnostics.on_frontier_init(live=1, storage=1)

    ec = 0
    solved = False
    timed_out = False
    planner.goal = goal
    planner.expansion_order = {}

    while (bool(heap) if cost_aware else cursor < len(fifo)):
        if cost_aware:
            cost, _, cond = heapq.heappop(heap)
        else:
            _, cond = fifo[cursor]
            cursor += 1
            cost = 0

        if diagnostics is not None:
            diagnostics.on_popped(cond)

        if prune_subset and any(c0 < cond for c0 in ce):
            if diagnostics is not None:
                diagnostics.on_global_pruned(cond)
            continue
        if cond <= start:
            solved = True
            if diagnostics is not None:
                diagnostics.on_solved_by_start(cond)
            break

        ec += 1
        planner.expansion_order.setdefault(cond, len(planner.expansion_order))
        if diagnostics is not None:
            diagnostics.on_ec(ec)
        computed: Dict[tuple, List[Tuple[Condition, Action, float]]] = {}
        for i, agent in enumerate(agents):
            if diagnostics is not None:
                diagnostics.on_agent_expand(i, cond)
            key = group_keys[i]
            if key in computed:
                triples = computed[key]
            else:
                triples = _expand_compute(agent, cond, name2act[i])
                computed[key] = triples
            _attach_expansion(roots[i], cond, [(ca, a) for ca, a, _ in triples])
            for ca, _a, a_cost in triples:
                ce.add(ca)
                if diagnostics is not None:
                    diagnostics.on_enqueue_request(ca)
                if ca <= start:
                    solved = True
                    if diagnostics is not None:
                        diagnostics.on_solved_by_cnew(ca)
                if ca in pushed:
                    if diagnostics is not None:
                        diagnostics.on_enqueue_duplicate(ca)
                    continue
                pushed.add(ca)
                new_cost = cost + a_cost if cost_aware else 0
                if cost_aware:
                    heapq.heappush(heap, (new_cost, next(counter), ca))
                else:
                    fifo.append((0, ca))
                if diagnostics is not None:
                    live = len(heap) if cost_aware else len(fifo) - cursor
                    storage = len(heap) if cost_aware else len(fifo)
                    diagnostics.on_enqueued(ca, live, storage)

        if solved:
            break
        if ec >= max_expansions or (time.perf_counter() - t0) > max_time:
            timed_out = True
            break

    if diagnostics is not None:
        diagnostics.on_termination(
            "solved" if solved else ("time_limit" if timed_out else "exhausted_unsolved")
        )
        diagnostics.set_tree(roots)

    planner.record_expanded_num = ec
    planner.expanded_time = time.perf_counter() - t0
    check_planner(planner, start=start, solved=solved)
    btml_list = []
    for ag in agents:
        ag.create_btml()
        btml_list.append(ag.btml)
    return PlanResult(
        bt_list=roots,
        expanded_num=ec,
        planning_time=planner.expanded_time,
        solved=solved,
        timed_out=timed_out,
        btml_list=btml_list,
    )


class PaperMABTPShared(MABTP):
    """``PaperMABTP`` 的 R1 共享展开版本（FIFO）。"""

    def planning(self, goal, action_lists) -> PlanResult:
        return _paper_search_shared(
            self, goal, action_lists,
            conflict_fn=getattr(self.env, "conflict_fn", None),
            cost_aware=False,
            max_time=self.max_time_limit,
            max_expansions=self.max_expansions,
            prune_subset=self.prune_subset,
        )


def plan_shared(goal, start, action_lists, *, conflict_fn=None, cost_aware=False,
                max_time=60.0, max_expansions=200_000, prune_subset=True,
                diagnostics=None, memo_mode="off") -> PlanResult:
    """R1 最小原型入口：签名与 ``plan`` 一致，共享同类型机器人的展开结构。

    当前只实现 FIFO（``cost_aware=False``）；cost 模式尚未接共享搜索。
    """
    if memo_mode not in ("off", "regression_exact"):
        raise ValueError(f"unknown memo_mode={memo_mode!r}")
    if cost_aware:
        raise NotImplementedError("plan_shared 目前只支持 FIFO（cost_aware=False）")
    planner = PaperMABTPShared(
        verbose=False,
        start=frozenset(start),
        env=_ConflictEnv(conflict_fn),
        max_time_limit=max_time,
    )
    planner.diagnostics = diagnostics
    planner.regression_cache = {} if memo_mode == "regression_exact" else None
    planner.max_expansions = max_expansions
    planner.prune_subset = prune_subset
    return planner.planning(frozenset(goal), action_lists)


def plan_baseline(goal, start, action_lists, *, conflict_fn=None, **kw) -> PlanResult:
    """BT-Expansion baseline：每个机器人独立反向规划（老版本 exp3 的做法）。"""
    t0 = time.perf_counter()
    roots: List[Fall] = []
    ec = 0
    for acts in action_lists:
        r = plan(goal, start, [acts], conflict_fn=conflict_fn, **kw)
        roots.append(r.bt_list[0])
        ec += r.expanded_num
    return PlanResult(
        bt_list=roots,
        expanded_num=ec,
        planning_time=time.perf_counter() - t0,
        solved=True,
        timed_out=False,
    )


def _is_consequence(cond: Condition, a: Action) -> bool:
    """直接复用 ``core/btp`` 的 ``PlanningAgent.is_consequence``。"""
    return PlanningAgent.is_consequence(None, cond, a)


def one_step_expand(tree, actions, cond, expanded, conflict_fn=None):
    """Algorithm 1 单步（保留旧签名供自检使用），委托 ``PlanningAgent``。"""
    agent = _PaperPlanningAgent(actions, cond, env=_ConflictEnv(conflict_fn))
    agent.expanded_condition_dict = {c: PlanningCondition(c) for c in expanded}
    triples = _expand_agent(agent, 0, cond,
                            {a.name: a for a in actions}, [tree])
    return [(ca, a_cost) for ca, _a, a_cost in triples], bool(triples)


def _subtree_effects(seq: Sequence[Action]):
    """Eq.(6)-(8)：委托 ``core`` 的 ``CompositeActionPlanner`` 折叠公式。"""
    cap = CompositeActionPlanner(action_model=None, composition_action={}, env=None)
    pa, _ = cap.plan_sub_bt_from_filtered_actions(list(seq), "_effects")
    if not pa:
        raise ValueError("action sequence is not coherent (CABTP rejected it)")
    return frozenset(pa.pre), frozenset(pa.add), frozenset(pa.del_set)


def _coherent(seq: Sequence[Action], conflict_fn: ConflictFn) -> bool:
    """子树一致性检查：委托 ``core`` 的 ``CABTP``。"""
    cap = CompositeActionPlanner(
        action_model=None, composition_action={}, env=_ConflictEnv(conflict_fn))
    pa, _ = cap.plan_sub_bt_from_filtered_actions(list(seq), "_check")
    return bool(pa)


def build_subtree_actions(
    action_lists: Sequence[Sequence[Action]],
    sequences: Sequence[Tuple[str, Sequence[str]]],
    *,
    conflict_fn: ConflictFn = None,
) -> Tuple[List[List[Action]], int]:
    """LLM 子树预规划：复用 ``core`` 的 ``CompositeActionPlanner``（Eq.6-8 + CABTP）。

    逐字节对齐老版本 ``02_load_json_evaluate.py:170-217`` 的合并/校验规则，
    差别只是把「自己算 pre/add/del + 自己检查一致性」换成调用核心库。
    """
    import re

    env = _ConflictEnv(conflict_fn)
    cap = CompositeActionPlanner(action_model=None, composition_action={}, env=env)
    out: List[List[Action]] = [[] for _ in action_lists]
    ec = 0
    for i, acts in enumerate(action_lists):
        name2act: Dict[str, Action] = {a.name: a for a in acts}
        agent_name = f"agent-{i}"
        for comp_name, raw_seq in sequences:
            resolved: List[Action] = []
            for step in raw_seq:
                grounded = re.sub(r"agent-\d+", agent_name, step).replace("self", agent_name)
                if grounded not in name2act:
                    resolved = []
                    break
                resolved.append(name2act[grounded])
            if not resolved:
                continue

            # CABTP 一致性检查 + Eq.(6)-(8) 折叠，均由 core/btp 完成
            pa, _ = cap.plan_sub_bt_from_filtered_actions(list(resolved), comp_name)
            if not pa:
                continue

            sa = Action(
                name=f"{comp_name}()",
                pre=pa.pre,
                add=pa.add,
                del_set=pa.del_set,
                cost=0.0,
                duration=sum(a.duration for a in resolved),
                kind="subtree",
                seq=tuple(resolved),
                sub_goal=frozenset(resolved[-1].add),
            )
            out[i].append(sa)
            ec += len(resolved)
    return out, ec
