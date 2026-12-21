"""nodes.py —— 老版本 ``WareHouseAction`` / ``WareHouseCondition`` / ``Fix*`` 节点语义，
改写为继承 **demo 的 py_trees 基类**（``core.behavior_tree.base_nodes``）。

来源（逐行对齐）：
* ``mabtpg/envs/gridenv/minigrid_computation_env/base/WareHouseAction.py:46-80``
  —— 阻塞、``current_task``、``act_max_step`` 计时、``action_fail_p`` 失败注入、
  ``state = (state | add) - del`` 状态转移；
* ``.../base/WareHouseCondition.py:17-30`` —— belief success/failure 优先于真实状态；
* ``mabtpg/envs/virtualhome/behavior_lib/FixCondition/IsSelfTask.py``、
  ``FixAction/{SelfAcceptTask,FinishTask}.py`` —— composite task 接单/完成。

与老版本的差别：老版本为每个 grounded 动作谓词写一个静态类、在
``bind_agent()`` 里用 ``get_action_model()`` 从类名/参数反推 pre/add/del；
这里改为在 ``bind_agent()`` 时按节点名 ``Cls(args)`` 直接查
``env.action_models``（由 ``domains.py`` 的 STRIPS 模型填好），语义相同且避免
把 34+ 个节点类照抄一遍。老版本实验本身也是用 ``type()`` 动态生成动作类。
"""
from __future__ import annotations

from py_trees.common import Status

from core.behavior_tree.base_nodes import Action, Condition


class SymbolicAction(Action):
    """原子 / 子树动作的运行时节点：纯符号 STRIPS 状态转移。"""

    can_be_expanded = True

    def __init__(self, *args):
        super().__init__(*args)
        self.pre = set()
        self.add = set()
        self.del_set = set()
        self.act_max_step = 1
        self.act_cur_step = 0
        self.is_finish = False

    def bind_agent(self, agent):
        super().bind_agent(agent)
        model = self.env.action_models.get(self.name)
        if model is not None:
            self.pre = set(model.pre)
            self.add = set(model.add)
            self.del_set = set(model.del_set)
            self.act_max_step = max(1, int(model.duration))
        self.is_finish = False
        self.act_cur_step = 0

    def update(self) -> Status:
        # 老版本 check_if_pre_in_predict_condition：pre 中属于"别人打算达成、
        # 但尚未真实达成"的效果 → 阻塞（RUNNING 且不推进）
        if self.check_if_pre_in_predict_condition():
            return Status.RUNNING

        self.agent.current_task = {
            "task_id": self.name,
            "sub_goal": self.add,
            "sub_del": self.del_set,
        }

        if self.agent.last_action is not None and self.agent.last_action.name == self.name:
            self.agent.act_cur_step += 1
            if self.agent.act_cur_step >= self.act_max_step - 1:
                self.is_finish = True
                if self.env.state >= self.pre:
                    if (self.env.action_fail_p is not None
                            and self.env.rng.random() < self.env.action_fail_p):
                        self.agent.is_fail = True
                        return Status.FAILURE
                    self.env.state = (self.env.state | self.add) - self.del_set
        else:
            self.agent.act_cur_step = 0

        self.agent.action = self
        self.agent.last_action = self
        return Status.RUNNING


class SymbolicCondition(Condition):
    """Condition 节点：先查 belief success / failure，再查真实状态。"""

    def update(self) -> Status:
        is_in_predict, is_true = self.check_if_in_predict_condition()
        if is_in_predict:
            if is_true or (self.name in self.env.state):
                return Status.SUCCESS
            return Status.FAILURE
        return Status.SUCCESS if self.name in self.env.state else Status.FAILURE


class IsSelfTask(Condition):
    """composite 分支：判断本机器人是否已接下这个子树任务。"""

    def __init__(self, task_id, action_name, sub_goal, sub_del):
        super().__init__(sub_goal)
        self.task_id = task_id
        self.task_action_name = action_name
        self.sub_goal = sub_goal
        self.sub_del = sub_del
        self.task_dict = {
            "task_id": task_id,
            "sub_goal": frozenset(sub_goal),
            "sub_del": frozenset(sub_del),
        }

    def update(self) -> Status:
        if (self.agent.last_accept_task is not None
                and self.task_id == self.agent.last_accept_task["task_id"]):
            self.agent.current_composite_task = self.task_dict
            return Status.SUCCESS
        return Status.FAILURE


class SelfAcceptTask(Action):
    """composite 分支：接下子树任务并写入 ``current_composite_task``。"""

    def __init__(self, task_id, action_name, sub_goal, sub_del):
        super().__init__(sub_goal)
        self.task_id = task_id
        self.task_action_name = action_name
        self.task_dict = {
            "task_id": task_id,
            "sub_goal": frozenset(sub_goal),
            "sub_del": frozenset(sub_del),
        }

    def update(self) -> Status:
        self.agent.current_composite_task = self.task_dict
        return Status.RUNNING


class FinishTask(Action):
    """composite 分支：子树任务结束，撤销意图。"""

    def update(self) -> Status:
        self.agent.finish_current_task()
        return Status.FAILURE
