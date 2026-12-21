"""env.py —— 老版本 ``MiniCompEnv`` / ``VHCompEnv`` 的**符号执行**移植。

来源：
* ``mabtpg/envs/gridenv/minigrid_computation_env/mini_comp_env.py:9-93``
  —— ``state``（谓词字符串集合）、``step()`` 六元组返回、``action_fail_p`` /
  ``is_fail`` 跳过、``communication_times``、``use_*_subtask_chain`` 开关；
* ``mabtpg/envs/base/env.py:46-71`` —— ``blackboard`` 结构
  （``predict_condition`` / ``task_agents_queue`` / ``action_pre``）；
* ``mabtpg/envs/virtualhome/envs/vh_computation_env.py:10-24``
  —— ``VHCompEnv(MiniCompEnv)`` 无独立 ``step()``，只换 agents 与冲突检测。

不移植 gymnasium / Unity / MiniGrid 渲染；这两个场景都是纯符号状态，所以
一个 ``SymbolicEnv`` 同时覆盖 warehouse 与 VirtualHome（差异只在
``check_conflict`` 委托给谁）。
"""
from __future__ import annotations

import random
from typing import Dict, Iterable, Optional

from .agent import CompAgent


class SymbolicEnv:
    def __init__(self, num_agent: int, start: Iterable[str], goal: Iterable[str],
                 *, action_models: Optional[Dict[str, object]] = None,
                 conflict_fn=None, seed: int = 0):
        self.num_agent = num_agent
        self.start = frozenset(start)
        self.goal = frozenset(goal)
        self.state = set(self.start)

        self.action_models: Dict[str, object] = dict(action_models or {})
        self.conflict_fn = conflict_fn

        self.blackboard = {
            "predict_condition": {"success": set(), "fail": set()},
            "task_agents_queue": [],
            "action_pre": {name: frozenset(getattr(m, "pre", ()))
                           for name, m in self.action_models.items()},
        }

        self.use_atom_subtask_chain = False      # Atomic Intention Sharing
        self.use_comp_subtask_chain = False      # Subtree Intention Sharing
        self.with_comp_action = False
        self.action_fail_p = None                # Action Failure Probability
        self.communication_times = 0
        self.step_count = 0
        self.rng = random.Random(seed)

        self.verbose = False
        self.print_ticks = False
        self.render_mode = None

        self.agents: list[CompAgent] = [
            CompAgent(self, i) for i in range(num_agent)
        ]

    def check_conflict(self, premise_condition) -> bool:
        if self.conflict_fn is None:
            return False
        return bool(self.conflict_fn(frozenset(premise_condition)))

    def set_behavior_libs(self, libs):
        for agent, lib in zip(self.agents, libs):
            agent.behavior_lib = lib

    def bind_bts(self, bt_list):
        for agent, bt in zip(self.agents, bt_list):
            agent.bind_bt(bt)

    # ------------------------------------------------------------------ #
    # 老版本 MiniCompEnv.step()：逐机器人 tick BT，统计机器人步数
    # ------------------------------------------------------------------ #
    def step(self):
        self.step_count += 1
        done = True
        agents_step = 0
        for agent in self.agents:
            if agent.is_fail:
                continue
            action = agent.step()
            if action is not None:
                agents_step += 1
            if not agent.bt_success:
                done = False
        return self.state, done, None, {}, agents_step, False

    # ------------------------------------------------------------------ #
    # 老版本 reset() 只清 is_fail / communication_times；500 trials 复用同一棵
    # py_trees（节点带 is_finish / act_cur_step 状态）时必须完整重置，否则
    # trial 之间会串状态。这里做完整 reset。
    # ------------------------------------------------------------------ #
    def reset(self, *, state=None):
        from py_trees.common import Status

        self.state = set(self.start if state is None else state)
        self.communication_times = 0
        self.step_count = 0
        self.blackboard["predict_condition"] = {"success": set(), "fail": set()}
        self.blackboard["task_agents_queue"] = []
        for agent in self.agents:
            agent.reset()
            if agent.bt is not None:
                self._reset_tree(agent.bt.root)

    def _reset_tree(self, root):
        """一次遍历同时复位主干与 CompositeAction/Condition 内部的子树节点。"""
        from py_trees.common import Status

        stack = [root]
        while stack:
            n = stack.pop()
            if hasattr(n, "is_finish"):
                n.is_finish = False
            if hasattr(n, "act_cur_step"):
                n.act_cur_step = 0
            if hasattr(n, "status"):
                n.status = Status.INVALID
            sub = getattr(n, "subtree", None)
            if sub is not None and hasattr(sub, "root"):
                stack.append(sub.root)
            for child in getattr(n, "children", ()) or ():
                stack.append(child)
