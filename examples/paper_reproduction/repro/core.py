"""core.py —— 论文「行为树扩展」实验的**执行侧内核**（纯符号 STRIPS）。

方案 A 之后，本模块**不再实现规划算法**：

* 规划（Algorithm 1 / Algorithm 2 / Eq.6-8 / BT-Expansion baseline）全部由
  :mod:`repro.btp_adapter` 复用 ``core/btp`` 的 ``PlanningAgent`` /
  ``MABTP`` / ``MAOBTP`` / ``CABTP`` / ``CompositeActionPlanner`` 完成；
  本模块通过底部的 ``__getattr__`` 把 ``plan`` 等名字延迟代理过去，
  因此 ``from repro.core import plan, build_subtree_actions`` 仍然可用。
* 动作模型 :class:`Action` 是 ``core.envs...PlanningAction`` 的子类，
  只附加执行器需要的 ``duration``（老版本 ``act_max_step``）、``kind``、
  ``seq``、``sub_goal`` 与效果签名。
* 本模块还保留一份**纯符号对照执行器**（自建
  ``Fallback / Sequence / Condition / Action`` 树 + ``_tick`` + ``simulate``），
  用于 ``selftest.py`` 验证规划等价性；**五个实验脚本现在全部走**
  :mod:`repro.legacy_runtime` 的真实 py_trees tick 链路
  （``BTML → BehaviorTree → bind_bt → env.step() → bt.tick()``），
  那是老版本 MRBTP 实验实际使用的执行方式。

详见 ``repro/README.md`` 与 ``repro/legacy_runtime/README`` 段落。
"""
from __future__ import annotations

import importlib
import random
from dataclasses import dataclass, field
from typing import Callable, Iterable, List, Optional, Sequence, Set, Tuple

from core.envs.gridenv.minigrid.planning_action import PlanningAction

Condition = frozenset
ConflictFn = Optional[Callable[[Condition], bool]]


# --------------------------------------------------------------------------- #
# 1. 动作模型：继承 core/btp 的 PlanningAction，只加执行期元数据
# --------------------------------------------------------------------------- #
class Action(PlanningAction):
    """grounded 动作，或由动作序列折叠出的长程子树（当作原子动作）。

    ``pre / add / del_set / cost / name`` 由 ``core/btp`` 的契约提供，
    ``PlanningAgent`` / ``MAOBTP`` / ``CABTP`` 可直接消费。
    """

    def __init__(self, name: str, pre=frozenset(), add=frozenset(),
                 del_set=frozenset(), cost: float = 1.0, duration: int = 1,
                 kind: str = "atomic", seq=(), sub_goal=frozenset()):
        super().__init__(name=name, pre=pre, add=add, del_set=del_set, cost=cost)
        # CompositeActionPlanner 返回 set、domains.py 传 frozenset；统一成
        # frozenset，保证动作效果集合可哈希（CE / pushed / signature 都要用）。
        self.pre = frozenset(self.pre)
        self.add = frozenset(self.add)
        self.del_set = frozenset(self.del_set)
        self.duration = duration          # act_max_step，逐字节移植自老版本
        self.kind = kind                  # "atomic" | "subtree"
        self.seq = tuple(seq)             # subtree 的原始动作序列
        self.sub_goal = frozenset(sub_goal)
        self._signature = (frozenset(self.add), frozenset(self.del_set))

    @property
    def signature(self) -> Tuple[frozenset, frozenset]:
        """效果签名，用于意图共享里判定「相同效果的动作」→ 冗余。"""
        return self._signature


# --------------------------------------------------------------------------- #
# 2. 自建的纯符号行为树节点（供执行器 tick，不依赖 py_trees）
# --------------------------------------------------------------------------- #
class Cond:
    """Condition 节点：合取条件集合，全部成立返回 SUCCESS。"""

    __slots__ = ("cond",)

    def __init__(self, cond: Iterable[str]):
        self.cond = frozenset(cond)


class Act:
    """Action 节点。"""

    __slots__ = ("action",)

    def __init__(self, action: Action):
        self.action = action


class Seq:
    """Sequence：依次 tick 子节点，首个 F/R 决定状态，全 S 才 S。"""

    __slots__ = ("children",)

    def __init__(self, children: Iterable):
        self.children = list(children)


class Fall:
    """Fallback (Selector)：依次 tick 子节点，首个 S/R 决定状态，全 F 才 F。"""

    __slots__ = ("children",)

    def __init__(self, children: Iterable):
        self.children = list(children)


def _find_cond(root, cond: Condition):
    """在树里找到 cond == 给定集合的 Cond 节点，返回 (node, parent, index)。"""
    stack = [(root, None, -1)]
    while stack:
        node, parent, idx = stack.pop()
        if isinstance(node, Cond) and node.cond == cond:
            return node, parent, idx
        if isinstance(node, (Seq, Fall)):
            for k, ch in enumerate(node.children):
                stack.append((ch, node, k))
    return None


@dataclass
class PlanResult:
    bt_list: List[Fall]              # 每机器人一棵 BT（纯符号等价执行器用）
    expanded_num: int                # EC：扩展条件数
    planning_time: float             # PT：规划墙钟秒数
    solved: bool
    timed_out: bool
    btml_list: Optional[List] = None  # core/btp 的 BTML（真实 py_trees tick 用）


# --------------------------------------------------------------------------- #
# 3. 符号执行器：BT tick + Intention Sharing + FP + 六项指标
# --------------------------------------------------------------------------- #
@dataclass
class ExecResult:
    success: bool
    ts: int           # Team Steps
    rs: int           # Total Robot Steps
    comm: int         # Communication Overhead
    steps_detail: List[int] = field(default_factory=list)


# tick 返回值：SUCCESS / FAILURE / RUN(带动作) / BLOCKED
_SUCCESS = "S"
_FAILURE = "F"
_RUN = "R"
_BLOCKED = "B"


def _tick(node, state: Set[str], bs: Set[str], bf: Set[str],
          sigs: Set[Tuple[frozenset, frozenset]]):
    """解释一棵 BT，返回 (status, action|None)。

    意图共享语义（论文 Intention Sharing 段）：
    * Condition：``l ∈ BS → S``、``l ∈ BF → F``，否则查真实状态；
    * Action：若 ``pre(a)`` 中某个 ``l ∈ BS`` 但 ``l ∉ s`` → **阻塞**（返回 R 但啥也不做）；
    * 若另一机器人已宣告「相同效果」的动作 → 本动作冗余，返回 F 让 Fallback 换分支；
    * 否则 ``pre(a) ⊆ s`` → 执行。
    """
    if isinstance(node, Cond):
        for lit in node.cond:
            if lit in bf:
                return _FAILURE, None
            if lit in bs or lit in state:
                continue
            return _FAILURE, None
        return _SUCCESS, None

    if isinstance(node, Act):
        a = node.action
        # 冗余动作：别的机器人已经打算做同样效果的事
        if a.signature in sigs:
            return _FAILURE, None
        # 阻塞：前置条件属于「别人打算达成、但还没真实达成」的效果
        wait = (set(a.pre) & bs) - state
        if wait:
            return _BLOCKED, None
        if set(a.pre) <= state:
            return _RUN, a
        return _FAILURE, None

    if isinstance(node, Seq):
        for ch in node.children:
            st, act = _tick(ch, state, bs, bf, sigs)
            if st != _SUCCESS:
                return st, act
        return _SUCCESS, None

    if isinstance(node, Fall):
        for ch in node.children:
            st, act = _tick(ch, state, bs, bf, sigs)
            if st == _SUCCESS:
                return _SUCCESS, None
            if st in (_RUN, _BLOCKED):
                return st, act
        return _FAILURE, None

    raise TypeError(f"unknown BT node: {type(node)}")


def simulate(
    bt_list: Sequence[Fall],
    start: Iterable[str],
    goal: Iterable[str],
    *,
    intention: Iterable[str] = (),   # () / ("atomic",) / ("subtree",) / ("atomic","subtree")
    fp: float = 0.0,                 # Action Failure Probability
    rng: Optional[random.Random] = None,
    max_steps: int = 500,
    failure_mode: str = "dead",      # 老版本：动作失败 → 该机器人本 trial 永久退出
) -> ExecResult:
    """按论文口径并行执行多机器人 BT，采集 TS / RS / Comm / SR。

    动作执行占用 ``Action.duration`` 个团队步（逐字节移植老版本 ``act_max_step``），
    完成后一次性提交 STRIPS 转移 ``s' = (s ∪ add) - del``。
    """
    rng = rng or random.Random(0)
    state = set(start)
    goal = frozenset(goal)
    n = len(bt_list)
    enabled = frozenset(intention)

    cur: List[Optional[Action]] = [None] * n
    left: List[int] = [0] * n
    dead: List[bool] = [False] * n
    queue: List[int] = []            # 意图队列（按接受顺序）
    comm = 0
    ts = 0
    rs = 0

    def belief(i: int):
        """Eq.(4)-(5)：机器人 i 之前所有意图的 BS / BF 及效果签名。"""
        j = queue.index(i) if i in queue else len(queue)
        bs: Set[str] = set()
        bf: Set[str] = set()
        sigs: Set[Tuple[frozenset, frozenset]] = set()
        for k in queue[:j]:
            a = cur[k]
            if a is None:
                continue
            bs |= set(a.add) - set(a.del_set)
            bf |= set(a.del_set) - set(a.add)
            sigs.add(a.signature)
        return bs, bf, sigs

    def broadcastable(a: Action) -> bool:
        return a.kind in enabled

    def select(i: int) -> bool:
        """tick 机器人 i 的 BT，选中并启动一个动作。返回是否活跃。"""
        bs, bf, sigs = belief(i)
        st, a = _tick(bt_list[i], state, bs, bf, sigs)
        if st == _RUN and a is not None:
            cur[i] = a
            left[i] = max(1, a.duration)
            if broadcastable(a):
                queue.append(i)
                nonlocal comm
                comm += 1
            return True
        return False

    for _ in range(max_steps):
        ts += 1
        state_changed = False
        for i in range(n):
            if dead[i]:
                continue
            active = False

            # ---- 1) 先结算正在执行的动作 ---- #
            if cur[i] is not None:
                active = True
                left[i] -= 1
                if left[i] <= 0:
                    a = cur[i]
                    if rng.random() < fp:
                        # 动作失败：状态不变。dead=老版本 is_fail 语义（该机器人本 trial 退出）；
                        # retry=BT 反应式重试（下一 tick 重新 tick，受 max_steps 约束）。
                        if failure_mode == "dead":
                            dead[i] = True
                    else:
                        state = (state | set(a.add)) - set(a.del_set)
                        state_changed = True
                    if broadcastable(a) and i in queue:
                        queue.remove(i)
                        comm += 1
                    cur[i] = None

            # ---- 2) 空闲（或刚完成）→ tick BT 选下一个动作 ---- #
            if cur[i] is None and not dead[i]:
                active = select(i) or active

            if active:
                rs += 1

        if goal <= state:
            return ExecResult(True, ts, rs, comm)

        # 反应性：本步有动作完成（状态刚变化 / 意图刚撤销）→ 让之前被阻塞的
        # 机器人用新状态重新 tick 一次（老版本 Agent.step 的 while 重 tick 语义）
        if state_changed:
            for i in range(n):
                if dead[i] or cur[i] is not None:
                    continue
                if select(i):
                    rs += 1
            if goal <= state:
                return ExecResult(True, ts, rs, comm)

        # 全队都无事可做且没有正在执行的动作 → 死锁，提前结束
        if all(c is None or d for c, d in zip(cur, dead)) and not state_changed:
            break

    return ExecResult(goal <= state, ts, rs, comm)


# --------------------------------------------------------------------------- #
# 4. 规划 API 的薄代理：实现全部在 repro/btp_adapter.py（复用 core/btp）
# --------------------------------------------------------------------------- #
_PLANNING_API = frozenset({
    "plan", "plan_baseline", "build_subtree_actions", "one_step_expand",
    "_is_consequence", "_subtree_effects", "_coherent",
})


def __getattr__(name):
    if name in _PLANNING_API:
        return getattr(importlib.import_module(".btp_adapter", __package__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
