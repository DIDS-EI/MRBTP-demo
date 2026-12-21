"""agent.py —— 老版本 computation-env Agent 的符号执行移植。

逐行对齐：
* ``mabtpg/envs/numerical_env/agent.py:13-44,60-63,104-181``
  —— 初始化、``bind_bt``、意图队列 ``finish_current_task`` / ``update_current_task``
  （Eq.(4)-(5) 的 belief success/failure 递推 + ``communication_times`` 计数）；
* ``mabtpg/envs/virtualhome/agent.py:16-83``（与
  ``minigrid_computation_env/agent.py:18-93`` 同构）
  —— ``step()`` 的 ``while dong_accept_task`` 重 tick、composite task 完成判定、
  ``use_atom_subtask_chain`` / ``use_comp_subtask_chain`` 两个意图共享开关。

老版本 ``step()`` 的 while 循环在 composite task 一直存在时可能不收敛，这里加了
``max_ticks`` 保护（正常任务 1~2 次 tick 即退出，不影响语义）。
"""
from __future__ import annotations

import copy

from py_trees.common import Status


class CompAgent:
    def __init__(self, env, id: int, behavior_lib=None):
        self.env = env
        self.id = id
        self.behavior_lib = behavior_lib
        self.bt = None
        self.bt_success = None

        self.last_accept_task = None
        self.current_task = None
        self.current_composite_task = None
        self.predict_condition = {"success": set(), "fail": set()}

        self.action = None
        self.last_action = None
        self.act_cur_step = 0
        self.is_fail = False
        self.dong_accept_task = False
        self.verbose = False

    @property
    def agent_id(self):
        return f"agent-{self.id}"

    def bind_bt(self, bt):
        self.bt = bt
        bt.bind_agent(self)

    def reset(self):
        self.last_accept_task = None
        self.current_task = None
        self.current_composite_task = None
        self.predict_condition = {"success": set(), "fail": set()}
        self.action = None
        self.last_action = None
        self.act_cur_step = 0
        self.is_fail = False
        self.bt_success = None
        self.dong_accept_task = False

    # ------------------------------------------------------------------ #
    # step：老版本 ``virtualhome/agent.py:16-83``
    # ------------------------------------------------------------------ #
    def step(self, action=None, max_ticks: int = 12):
        self.action = None
        self.dong_accept_task = False
        tick_time = 0

        if action is not None:
            self.action = action
            return self.action

        if self.bt is None:
            return None

        while self.dong_accept_task or tick_time == 0:
            tick_time += 1
            self.dong_accept_task = False
            self.current_task = None
            self.current_composite_task = None

            # 真实 py_trees tick（verbose=False 只为省掉 status visitor 的字符串开销）
            self.bt.tick(verbose=False)
            self.bt_success = self.bt.root.status == Status.SUCCESS

            if self.current_composite_task is not None:
                self.current_task = self.current_composite_task
                # 子树的最后一个原子动作完成 = 子树任务完成
                if (self.current_task["sub_goal"] <= self.env.state
                        and (self.current_task["sub_del"] & self.env.state) == set()):
                    self.current_task = None
            elif self.last_action is not None and self.last_action.is_finish:
                self.current_task = None
                self.last_action.is_finish = False
                self.last_action = None

            # 更新假设空间（意图共享）
            if self.current_task != self.last_accept_task:
                if self.current_composite_task is None:
                    if self.env.use_atom_subtask_chain:
                        self.finish_current_task()
                        self.update_current_task()
                    else:
                        self.last_accept_task = copy.deepcopy(self.current_task)
                else:
                    if self.env.use_comp_subtask_chain:
                        self.finish_current_task()
                        self.update_current_task()
                    else:
                        self.last_accept_task = copy.deepcopy(self.current_task)

                if self.current_task is not None:
                    self.dong_accept_task = True

            if self.current_composite_task is None or tick_time >= max_ticks:
                break

        return self.action

    # ------------------------------------------------------------------ #
    # 意图队列：老版本 ``numerical_env/agent.py:104-181``
    # ------------------------------------------------------------------ #
    def finish_current_task(self):
        if self.last_accept_task is None:
            return
        queue = self.env.blackboard["task_agents_queue"]
        try:
            queue.pop(queue.index(self))
        except ValueError:
            for agent in self.env.agents:
                if agent not in queue:
                    agent.predict_condition = self.env.blackboard["predict_condition"]
            return

        last_predict_condition = {"success": set(), "fail": set()}
        last_sub_goal: set = set()
        last_sub_del: set = set()
        for i, agent in enumerate(queue):
            if i == 0:
                agent.predict_condition = {"success": set(), "fail": set()}
            else:
                agent.predict_condition["success"] = (
                    last_predict_condition["success"] | last_sub_goal) - last_sub_del
                agent.predict_condition["fail"] = (
                    last_predict_condition["fail"] | last_sub_del) - last_sub_goal
            last_predict_condition = agent.predict_condition
            if agent.current_task is not None:
                last_sub_goal = agent.current_task["sub_goal"]
                last_sub_del = agent.current_task["sub_del"]
            else:
                last_sub_goal = set()
                last_sub_del = set()

        self.env.blackboard["predict_condition"]["success"] = (
            last_predict_condition["success"] | last_sub_goal) - last_sub_del
        self.env.blackboard["predict_condition"]["fail"] = (
            last_predict_condition["fail"] | last_sub_del) - last_sub_goal
        for agent in self.env.agents:
            if agent not in queue:
                agent.predict_condition = self.env.blackboard["predict_condition"]

        self.env.communication_times += 1

    def update_current_task(self):
        if self.current_task is not None:
            self.env.blackboard["task_agents_queue"].append(self)
            self.predict_condition = copy.deepcopy(
                self.env.blackboard["predict_condition"])
            pc = self.env.blackboard["predict_condition"]
            pc["success"] = (pc["success"] | self.current_task["sub_goal"]) \
                - self.current_task["sub_del"]
            pc["fail"] = (pc["fail"] | self.current_task["sub_del"]) \
                - self.current_task["sub_goal"]
            for agent in self.env.agents:
                if agent is not self and agent not in self.env.blackboard["task_agents_queue"]:
                    agent.predict_condition = copy.deepcopy(pc)
            self.env.communication_times += 1

        self.last_accept_task = copy.deepcopy(self.current_task)
