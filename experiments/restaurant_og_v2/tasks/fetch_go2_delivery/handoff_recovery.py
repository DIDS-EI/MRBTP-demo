"""Independent BT return-to-work and fresh-version report recovery helpers."""
from copy import deepcopy
import py_trees

from core.envs.mujoco.planning_action import PlanningAction
from .bt_runtime import Skill, RestaurantAction, ContinuePhysicalSkill
from .negative_handoff import Hold, MOVEMENT_KEY
from .live_handoff import report_context

RETURN_NAME = 'ReturnToWork(fetch1)'
RETURN_KEY = 'return_work1'


class ReturnToWork(RestaurantAction):
    def __init__(self, agent):
        super().__init__('fetch1')
        self.name = RETURN_NAME
        self.ins_name = RETURN_NAME
        self.bind_agent(agent)


def install_return_to_work(runtime):
    original = next(s for s in runtime.models.values() if s.key == 'nav1')
    request = deepcopy(original.request)
    request['name'] = RETURN_NAME
    model = PlanningAction(RETURN_NAME,
                           {f'Completed({MOVEMENT_KEY})', 'AtBase(fetch1,retreat)', 'HandEmpty(fetch1)'},
                           {'Docked(fetch1,work)', f'Completed({RETURN_KEY})'},
                           {f'AtBase(fetch1,{p})' for p in ('start', 'initial', 'retreat')})
    runtime.models[RETURN_NAME] = Skill(RETURN_KEY, request, model)
    agent = next(a for a in runtime.agents if a.robot_id == 'fetch1')
    root = py_trees.composites.Selector(name='PhysicalReturnLifecycle', memory=False,
                                       children=[ContinuePhysicalSkill(agent), ReturnToWork(agent), Hold('Hold')])
    agent.bt = py_trees.trees.BehaviourTree(root)
    return agent


def renewed_context(case, now):
    context = report_context('recovery-' + case + '-v2', now)
    if case == 'withdrawal':
        text = '接收方重新发布当前许可：parcel 在 goal 现在允许交接，接收准备现在已经完成。此为撤回之后的新许可。'
    elif case == 'expiry':
        text = '接收方现在重新核实并发布：parcel 在 goal 当前允许交接，接收准备当前已经完成。此为新的状态报告。'
    elif case == 'physical_departure':
        text = '接收方现在重新确认：parcel 在 goal 目前允许交接，接收准备目前已经完成。此报告是本次返位后的新确认。'
    else:
        raise ValueError('Unknown recovery case')
    context['task_updates'][0]['message'] = text
    return context
