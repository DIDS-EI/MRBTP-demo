"""runtime.py —— 打通老版本的真实执行链路：

    core/btp 规划 → BTML → core.behavior_tree.BehaviorTree(py_trees)
    → BehaviorLibrary 动态节点类 → agent.bind_bt → env.step() → bt.tick()

对应老版本实验脚本的调用链
（``key_room_ball_comp_robustness.py:98-138`` /
 ``02_load_json_evaluate.py:225-299``）：

    MABTP.planning / DMR.planning
    → output_bt_list(behavior_libs) 或 get_btml_and_bt_ls(behavior_lib, comp_btml_ls)
    → bind_bt(bt_list) → agent.bind_bt(bt)
    → while not done: obs, done, _, _, agents_one_step, _ = env.step()

与老版本的唯一结构性差别：老版本为每个动作谓词写一个静态 ``*Action.py`` 并
在 ``bind_agent()`` 里用 ``get_action_model()`` 反推 pre/add/del；这里用
``type()`` 动态生成同名节点类，在 ``bind_agent()`` 时按节点名查
``domains.py`` 已算好的 STRIPS 模型。老版本实验脚本本身也用 ``type()`` 动态
生成 ``OpenRoom_0`` / ``MovePackage_0`` 等类，语义一致。
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from core.behavior_tree import base_nodes as _base_nodes
from core.behavior_tree.behavior_library import BehaviorLibrary
from core.behavior_tree.behavior_tree import BehaviorTree
from core.utils import parse_predicate_logic
from core.utils.composite_action_tools import CompositeActionPlanner

from ..btp_adapter import _ConflictEnv, plan
from ..core import Action
from .env import SymbolicEnv
from .nodes import (FinishTask, IsSelfTask, SelfAcceptTask,
                    SymbolicAction, SymbolicCondition)


# demo 的 CompositeAction.update() 用 subtree.tick(verbose=True)，会为每次
# 子树 tick 生成 status visitor 字符串；500-trial 下开销很大且只是打印用途。
# 换成等价的 verbose=False 子类（tick 语义完全不变）。
class _FastCompositeAction(_base_nodes.CompositeAction):
    def update(self):
        self.subtree.tick(verbose=False)
        return self.subtree.root.status


def _patch_composite_action():
    for key, val in list(_base_nodes.composite_node_map.items()):
        if val is _base_nodes.CompositeAction:
            _base_nodes.composite_node_map[key] = _FastCompositeAction


def _drop_visitors(bt):
    """清空主干与 Composite* 子树的 StatusVisitor（纯打印用途）。"""
    bt.visitors = []
    stack = [bt.root]
    while stack:
        n = stack.pop()
        sub = getattr(n, "subtree", None)
        if sub is not None and hasattr(sub, "visitors"):
            sub.visitors = []
            stack.append(sub.root)
        for child in getattr(n, "children", ()) or ():
            stack.append(child)


_patch_composite_action()


@dataclass
class RuntimeResult:
    success: bool
    ts: int            # env_steps  (Team Steps)
    rs: int            # agents_steps (Total Robot Steps)
    comm: int          # env.communication_times


class PyTreeRuntime:
    """一次「规划 + 真实 py_trees 执行」的可复用装配。"""

    def __init__(self, action_lists, start, goal, *, conflict_fn=None,
                 cost_aware: bool = False, seed: int = 0,
                 atom_is: bool = False, comp_is: bool = False,
                 action_fail_p: Optional[float] = None,
                 max_time: float = 60.0, max_expansions: int = 200_000,
                 btml_list_override=None, plan_result_override=None):
        self.start = frozenset(start)
        self.goal = frozenset(goal)
        self.action_lists = action_lists
        self.cost_aware = cost_aware

        # ---- 1. 收集所有 grounded 动作模型（含 LLM 子树内部的原子动作） ---- #
        models: Dict[str, Action] = {}
        for acts in action_lists:
            for a in acts:
                models[a.name] = a
                for inner in getattr(a, "seq", ()) or ():
                    models[inner.name] = inner
        self.action_models = models

        # ---- 2. 规划（复用 core/btp，论文 Alg.2 语义） ---- #
        # ``btml_list_override`` 供 BT-Expansion baseline 用：老版本 baseline 是
        # 对每个机器人**独立**做单机器人规划，再把各自的 BT bind 到同一 Env。
        if btml_list_override is None:
            pr = plan(goal, start, action_lists, conflict_fn=conflict_fn,
                      cost_aware=cost_aware, max_time=max_time,
                      max_expansions=max_expansions)
            btml_list = pr.btml_list
        else:
            pr = plan_result_override
            btml_list = btml_list_override
        self.plan_result = pr
        if btml_list is None:
            raise RuntimeError("plan() did not produce BTML (btp_adapter too old?)")

        # ---- 3. 动态生成 py_trees 节点类 + BehaviorLibrary ---- #
        libs = self._make_behavior_libs()
        self.behavior_libs = libs

        # ---- 4. LLM 子树的 sub_btml 合并到每棵 BTML（**每机器人独立**） ---- #
        # 老版本 ``MRBTP.get_btml_and_bt_ls`` 也是 per-agent：
        # ``self.btml_ls[agent_id].sub_btml_dict = comp_btml_ls[agent_id].sub_btml_dict``
        sub_btml_per_agent = self._make_sub_btmls(conflict_fn)
        for i, btml in enumerate(btml_list):
            btml.sub_btml_dict.update(sub_btml_per_agent[i])

        # ---- 5. BTML → 真实 py_trees BehaviorTree ---- #
        self.bt_list: List[BehaviorTree] = [
            BehaviorTree(btml=btml, behavior_lib=libs[i])
            for i, btml in enumerate(btml_list)
        ]

        # ---- 6. Env + bind_bt ---- #
        self.env = SymbolicEnv(
            num_agent=len(action_lists), start=start, goal=goal,
            action_models=models, conflict_fn=conflict_fn, seed=seed)
        self.env.set_behavior_libs(libs)
        self.env.bind_bts(self.bt_list)
        self.env.use_atom_subtask_chain = atom_is
        self.env.use_comp_subtask_chain = comp_is
        self.env.with_comp_action = cost_aware
        self.env.action_fail_p = action_fail_p
        self.atom_is = atom_is
        self.comp_is = comp_is
        self.action_fail_p = action_fail_p

        # StatusVisitor 会给每次 tick 的每个叶子节点做字符串拼接；巨大 BT +
        # 500 步会让实验慢一个数量级。它只用于打印，关掉不改变 tick 语义。
        for bt in self.bt_list:
            _drop_visitors(bt)

    # ------------------------------------------------------------------ #
    def _make_behavior_libs(self) -> List[BehaviorLibrary]:
        action_cls: Dict[str, type] = {}
        cond_cls: Dict[str, type] = {}

        for name in self.action_models:
            cls_name, _ = parse_predicate_logic(name)
            action_cls.setdefault(cls_name, type(cls_name, (SymbolicAction,), {}))

        literals = set(self.goal) | set(self.start)
        for a in self.action_models.values():
            literals |= set(a.pre) | set(a.add) | set(a.del_set)
        for lit in literals:
            cls_name, _ = parse_predicate_logic(lit)
            cond_cls.setdefault(cls_name, type(cls_name, (SymbolicCondition,), {}))

        # composite task 运行时节点（老版本 FixCondition / FixAction）
        action_cls["SelfAcceptTask"] = SelfAcceptTask
        action_cls["FinishTask"] = FinishTask
        cond_cls["IsSelfTask"] = IsSelfTask

        lib = BehaviorLibrary()
        lib.load_from_dict({
            "Action": list(action_cls.values()),
            "Condition": list(cond_cls.values()),
        })
        return [lib for _ in self.action_lists]

    # ------------------------------------------------------------------ #
    def _make_sub_btmls(self, conflict_fn) -> List[Dict[str, object]]:
        """为每个机器人、每个 LLM 子树生成 sub-BTML（老版本 CompositeActionPlanner）。

        必须 per-agent：子树内部的动作名带 ``agent-i``，共用一份会让
        agent-1 去 tick agent-0 的动作。
        """
        out: List[Dict[str, object]] = []
        cap = CompositeActionPlanner(action_model=None, composition_action={},
                                     env=_ConflictEnv(conflict_fn))
        for acts in self.action_lists:
            per_agent: Dict[str, object] = {}
            for a in acts:
                if a.cost != 0 or not getattr(a, "seq", ()):
                    continue
                comp_name, _ = parse_predicate_logic(a.name)
                if comp_name in per_agent:
                    continue
                _pa, sub_btml = cap.plan_sub_bt_from_filtered_actions(
                    list(a.seq), comp_name)
                if sub_btml:
                    per_agent[comp_name] = sub_btml
            out.append(per_agent)
        return out

    # ------------------------------------------------------------------ #
    def run(self, *, max_steps: int = 500, seed: int = 0,
            fp: Optional[float] = None,
            atom_is: Optional[bool] = None,
            comp_is: Optional[bool] = None) -> RuntimeResult:
        """老版本主循环：``while not done: env.step()``，统计 TS/RS/Comm。

        ``atom_is`` / ``comp_is`` 只切换 Env 的两个 subtask-chain 开关，不影响
        规划结果与 BT 结构，因此同一个 runtime 可复用于 Table 2 的多种配置
        （老版本实验也是「规划一次、换开关重跑」）。
        """
        env = self.env
        env.reset()
        env.use_atom_subtask_chain = self.atom_is if atom_is is None else atom_is
        env.use_comp_subtask_chain = self.comp_is if comp_is is None else comp_is
        env.action_fail_p = self.action_fail_p if fp is None else fp
        env.rng = random.Random(seed)

        done = False
        env_steps = 0
        agents_steps = 0
        success = False
        while not done and env_steps < max_steps:
            obs, done, _, _, agents_one_step, _ = env.step()
            env_steps += 1
            agents_steps += agents_one_step
            if self.goal <= obs:
                success = True
                break
        return RuntimeResult(success, env_steps, agents_steps,
                             env.communication_times)


def build_runtime(action_lists, start, goal, **kw) -> PyTreeRuntime:
    """便捷入口。"""
    return PyTreeRuntime(action_lists, start, goal, **kw)


def build_baseline_runtime(action_lists, start, goal, **kw) -> PyTreeRuntime:
    """BT-Expansion baseline：每机器人独立规划、无 cross-tree / 无意图共享。

    逐字节对齐老版本 ``exp3_baselines/shuffle_goal_SR_TS_RS.py`` 里
    ``for ai in env.agents: MABTP.planning(goal, [an_agent_action])``。
    """
    from ..core import PlanResult

    btml_list = []
    total_ec = 0
    total_pt = 0.0
    for acts in action_lists:
        pr = plan(goal, start, [acts], conflict_fn=kw.get("conflict_fn"),
                  cost_aware=False, max_time=kw.get("max_time", 60.0),
                  max_expansions=kw.get("max_expansions", 200_000))
        btml_list.append(pr.btml_list[0])
        total_ec += pr.expanded_num
        total_pt += pr.planning_time
    fake = PlanResult(bt_list=[], expanded_num=total_ec,
                      planning_time=total_pt, solved=True, timed_out=False)
    clean = {k: v for k, v in kw.items()
             if k not in ("conflict_fn", "max_time", "max_expansions")}
    return PyTreeRuntime(action_lists, start, goal,
                         btml_list_override=btml_list,
                         plan_result_override=fake,
                         conflict_fn=kw.get("conflict_fn"),
                         max_time=kw.get("max_time", 60.0),
                         max_expansions=kw.get("max_expansions", 200_000),
                         **clean)


def run_trials(runtime: PyTreeRuntime, trials: int, *, fp: float = 0.0,
               max_steps: int = 500, seed: int = 0,
               atom_is: Optional[bool] = None,
               comp_is: Optional[bool] = None) -> List[RuntimeResult]:
    """500-trial 循环；每个 trial 之间完整 reset（含 py_trees 节点状态）。"""
    return [runtime.run(max_steps=max_steps, seed=seed + t, fp=fp,
                        atom_is=atom_is, comp_is=comp_is)
            for t in range(trials)]
